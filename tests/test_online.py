import json
import os
import shutil
import subprocess
import sys
import zipfile

import pytest

from conftest import wait
from icehouse import api, config, download, engines, launch, online

PATCH = "<Patch><!-- test --></Patch>"


@pytest.fixture(autouse=True)
def _nothing_else_runs(monkeypatch):
    monkeypatch.setattr(online, "WAIT_S", .2)
    monkeypatch.setattr(online, "reach", lambda root: True)            # no test asks a real server
    monkeypatch.setattr(launch.Game, "other", lambda self: False)      # a real game on this PC must not matter


def put_engine(root, fake_exe):
    folder = os.path.join(root, "engines", online.FOLDER)
    os.makedirs(folder)
    shutil.copy(fake_exe, os.path.join(folder, online.EXE))
    os.makedirs(os.path.join(root, "online"), exist_ok=True)
    config.write_json(os.path.join(root, "online", "server.json"), {"server": "192.0.2.7"})
    with open(os.path.join(root, "online", "nhl24-online.xml"), "w") as f:
        f.write(PATCH)
    config.write_json(os.path.join(root, "online", "config.default.json"), {"GPU": {"vblank_frequency": 60}})
    return folder


def test_not_installed(ready, root):
    assert ready.state()["online"]["installed"] is False
    assert "not installed" in ready.play_online()["error"]


def test_name_rules(ready, root, fake_exe):
    put_engine(root, fake_exe)
    for bad in ("", "ab", "a b", "x" * 17, "näme"):
        assert "error" in ready.online_name(bad)
    assert ready.online_name("B5nny") == {}
    assert ready.state()["online"]["name"] == "B5nny"


def test_play_online_writes_its_own_files_and_keeps_the_chosen_engine(ready, root, fake_exe):
    folder = put_engine(root, fake_exe)
    assert "name first" in ready.play_online()["error"]
    ready.online_name("B5nny")
    chosen = ready.state()["engine"]["id"]
    assert ready.play_online() == {}
    user = os.path.join(folder, "user")
    cfg = json.load(open(os.path.join(user, "icehouse_online.json")))
    assert cfg["username"] == "B5nny" and cfg["server"] == "192.0.2.7" and cfg["session_token"] == "" and cfg["enabled"] is True
    assert open(os.path.join(user, "patches", "nhl24.xml"), encoding="utf-8").read() == PATCH
    c = config.read_json(os.path.join(user, "config.json"))
    assert c["General"]["extra_dmem_in_mbytes"] == 3500 and c["Network"]["connected_to_network"] and c["Network"]["shad_net_enabled"]
    assert ready.state()["engine"]["id"] == chosen                       # the player's engine did not change
    assert any(e["kind"] == "icehouse" and e["exe"].endswith(online.EXE) for e in ready.state()["engines"])


def test_other_settings_survive(root, fake_exe):
    folder = put_engine(root, fake_exe)
    os.makedirs(os.path.join(folder, "user"))
    config.write_json(os.path.join(folder, "user", "config.json"), {"GPU": {"fsr_enabled": False}, "Network": {"x": 1}})
    config.update(root, online_name="Abc")
    online.prepare(root)
    c = config.read_json(os.path.join(folder, "user", "config.json"))
    assert c["GPU"]["fsr_enabled"] is False and c["Network"]["x"] == 1 and c["Network"]["p2p_port"] == 3658


def test_an_earlier_set_up_is_taken_over(ready, root, fake_exe):
    folder = put_engine(root, fake_exe)
    os.makedirs(os.path.join(folder, "user"))
    config.write_json(os.path.join(folder, "user", "icehouse_online.json"), {"username": "Earlier", "account_id": 7, "server": "1.2.3.4"})
    config.write_json(os.path.join(root, "online", "server.json"), {"server": "10.0.0.5", "p2p_port": 3659})
    assert ready.state()["online"] == {"installed": True, "name": "Earlier", "server": "10.0.0.5", "edited": False, "up": None,
                                       "off": False, "one": False, "now": None}
    assert ready.play_online() == {}
    mine = config.read_json(os.path.join(folder, "user", "icehouse_online.json"))
    assert (mine["username"], mine["account_id"], mine["server"]) == ("Earlier", 7, "10.0.0.5")
    c = config.read_json(os.path.join(folder, "user", "config.json"))
    assert c["Network"]["p2p_port"] == 3659 and c["GPU"]["vblank_frequency"] == 60
    wait(lambda: ready.state()["last_run"])
    assert "icehouse-online" in ready.state()["last_run"]["engine"]
    ran = open(os.path.join(folder, "ran.txt")).read().split("\n")
    assert ran[:4] == ["--game", os.path.join(root, "game", "eboot.bin"), "--patch", os.path.join(folder, "user", "patches", "nhl24.xml")]


def test_without_the_patch_file_it_says_so(ready, root, fake_exe):
    put_engine(root, fake_exe)
    os.remove(os.path.join(root, "online", "nhl24-online.xml"))
    ready.online_name("B5nny")
    assert "patch file" in ready.play_online()["error"]


@pytest.fixture
def kit(tmp_path, monkeypatch):
    """The packed kit, made by packaging/zip_online.py."""
    folder, out = tmp_path / "kit", str(tmp_path / "icehouse-online.zip")
    folder.mkdir()
    config.write_json(str(folder / "server.json"), {"server": "192.0.2.9"})
    (folder / "nhl24-online.xml").write_text(PATCH)
    (folder / "secret").write_text("x")
    script = os.path.join(os.path.dirname(os.path.dirname(__file__)), "packaging", "zip_online.py")
    subprocess.run([sys.executable, script, str(folder), out], check=True, capture_output=True)
    assert sorted(zipfile.ZipFile(out).namelist()) == ["nhl24-online.xml", "server.json"]
    monkeypatch.setattr(online, "packed", lambda: out)
    return out


def test_our_engine_goes_in_a_second_time_and_is_updated(ready, root, kit, engine_zip, fake_exe, tmp_path, monkeypatch):
    monkeypatch.setattr(download, "packed_engine", lambda: (str(engine_zip), "0.9.5.3"))
    ready.online_name("B5nny")
    assert ready.state()["online"]["server"] == "192.0.2.9"                    # no online folder beside the launcher
    assert ready.state()["online"]["installed"] and not os.path.exists(online.exe(root))
    main = config.read_json(os.path.join(engines.main_folder(root), "user", "config.json"))
    assert ready.play_online() == {}
    folder = os.path.dirname(online.exe(root))
    assert open(os.path.join(folder, "user", "patches", "nhl24.xml")).read() == PATCH
    assert not os.path.exists(os.path.join(folder, "nhl24.exe")) and not os.path.exists(folder + ".new")
    assert config.read_json(os.path.join(engines.main_folder(root), "user", "config.json")) == main     # normal play stays as it was
    wait(lambda: ready.state()["last_run"])
    size, two = os.path.getsize(online.exe(root)), str(tmp_path / "two.zip")
    with zipfile.ZipFile(two, "w") as z:
        z.writestr("x/nhl24.exe", fake_exe.read_bytes() + b"2")
        z.writestr("x/user/config.json", "{}")
    before = open(os.path.join(folder, "user", "config.json")).read()
    online.install(root, (two, "0.9.5.4"))
    assert os.path.getsize(online.exe(root)) == size + 1
    assert open(os.path.join(folder, "user", "config.json")).read() == before
    assert config.read_json(os.path.join(folder, "user", "icehouse_online.json"))["username"] == "B5nny"


def test_an_engine_of_the_players_is_never_replaced(root, fake_exe, engine_zip):
    put_engine(root, fake_exe)
    with open(online.exe(root), "ab") as f:
        f.write(b"mine")
    online.install(root, (str(engine_zip), "0.9.5.3"))
    assert os.path.getsize(online.exe(root)) == os.path.getsize(fake_exe) + 4


def test_a_launcher_without_the_kit_has_no_online_play(ready, root, engine_zip, monkeypatch):
    monkeypatch.setattr(download, "packed_engine", lambda: (str(engine_zip), "0.9.5.3"))
    assert ready.state()["online"]["installed"] is False


def test_a_mod_package_is_asked_about(ready, root, fake_exe, monkeypatch):
    put_engine(root, fake_exe)
    ready.online_name("B5nny")
    monkeypatch.setattr(api.mods, "inside", lambda root: {"name": "Center Ice", "version": "1", "whole": True, "files": []})
    assert "mod package" in ready.play_online()["ask"]


def test_roster_edits_are_asked_about(ready, root, fake_exe, monkeypatch):
    put_engine(root, fake_exe)
    ready.online_name("B5nny")
    said = {"undo": {"enabled": True}}
    monkeypatch.setattr(ready._tools, "alive", lambda: True)
    monkeypatch.setattr(ready._tools, "slice", lambda name: said if name == "save" else None)
    assert ready.state()["online"]["edited"] is True
    monkeypatch.setattr(ready._tools, "alive", lambda: False)                  # the tools are closed: still known
    assert "roster edits" in ready.play_online()["ask"]
    monkeypatch.setattr(ready._tools, "alive", lambda: True)
    said["undo"]["enabled"] = False
    assert ready.state()["online"]["edited"] is False
    monkeypatch.setattr(ready._tools, "alive", lambda: False)
    assert ready.play_online() == {}


def test_without_a_server_it_says_so(ready, root, fake_exe):
    put_engine(root, fake_exe)
    os.remove(os.path.join(root, "online", "server.json"))
    ready.online_name("B5nny")
    assert "no server" in ready.play_online()["error"]


def test_a_report_holds_no_sign_in():
    from icehouse import report
    text = report.scrub('value: "nhl24_at_abc.DEF-1", nhl24_rt_x9 nhl24_code_z Bearer abcdefghij Authorization: "Basic QUJDREVGRw==" '
                        'SessionId: "ice0123456789" SessionId: 71c8abcdef00 name Tester_1', {})
    for gone in ("abc.DEF", "x9", "code_z", "abcdefghij", "QUJDREVGRw", "ice0123456789", "71c8abcdef00"):
        assert gone not in text
    assert "name Tester_1" in text


def test_a_launcher_with_online_play_is_updated_too(ready, kit, monkeypatch):
    from icehouse import update
    monkeypatch.setattr(update, "packed", lambda: True)
    ready._own = {"version": "9.9.9"}
    assert ready._own_update() == "9.9.9"


REACH = online.reach


def test_the_server_is_asked_before_the_game_starts(ready, root, fake_exe, monkeypatch):
    import socket
    put_engine(root, fake_exe)
    ready.online_name("B5nny")
    monkeypatch.setattr(online, "reach", REACH)
    with socket.create_server(("127.0.0.1", 0)) as a, socket.create_server(("127.0.0.1", 0)) as b:
        here = {"server": "127.0.0.1", "blaze_port": a.getsockname()[1], "web_port": b.getsockname()[1]}
        config.write_json(os.path.join(root, "online", "server.json"), here)
        assert ready.online_look() == {} and ready.state()["online"]["up"] is True
    ready.online_look()
    assert ready.state()["online"]["up"] is False
    assert "does not answer" in ready.play_online()["ask"] and not ready.state()["running"]
    os.remove(os.path.join(root, "online", "server.json"))
    assert online.reach(root) is None


def test_the_engine_of_the_first_test_launcher_is_updated(root, fake_exe, engine_zip):
    put_engine(root, fake_exe)
    with open(online.exe(root), "ab") as f:
        f.write(b"older")
    config.update(root, online_engine=download.sha256(online.exe(root)))
    online.install(root, (str(engine_zip), "0.9.5.3"))
    assert os.path.getsize(online.exe(root)) == os.path.getsize(fake_exe)
    assert config.load(root)["online_version"] == "0.9.5.3"


@pytest.fixture
def main(ready, root, kit):
    """The player's own engine is new enough to play online itself, and has settings of the player's."""
    config.update(root, engine_version="0.9.5.3", online_name="B5nny")
    user = os.path.join(engines.main_folder(root), "user")
    config.write_json(os.path.join(user, "config.json"), {"GPU": {"vblank_frequency": 120}, "Network": {"p2p_port": 1}, "Odd": {"keep": 1}})
    return user


def ran(user):
    return open(os.path.join(os.path.dirname(user), "ran.txt")).read().split("\n")


def test_play_signs_in_by_itself_with_the_players_own_engine(ready, root, main):
    before = config.read_json(os.path.join(main, "config.json"))
    own = open(os.path.join(main, "patches", "nhl24.xml")).read()
    assert ready.state()["online"]["one"] is True
    assert ready.play() == {}
    cfg = config.read_json(os.path.join(main, "icehouse_online.json"))
    assert (cfg["enabled"], cfg["server"], cfg["username"], cfg["connect_on_demand"]) == (True, "192.0.2.9", "B5nny", False)
    wait(lambda: ready.state()["last_run"] and not config.load(root).get("online_before"))
    patch = os.path.join(main, "nhl24-online.xml")
    assert ran(main)[2:4] == ["--patch", patch] and open(patch).read() == PATCH
    assert config.read_json(os.path.join(main, "config.json")) == {**before, "General": {}}                # the player's settings are back
    assert open(os.path.join(main, "patches", "nhl24.xml")).read() == own
    assert not os.path.exists(online.exe(root))                                                 # no second engine


def test_the_settings_for_one_online_game(ready, root, main):
    path = os.path.join(main, "config.json")
    online.session(root, engines.chosen(root))
    during = config.read_json(path)
    assert during["Network"]["p2p_port"] == 3658 and during["General"]["extra_dmem_in_mbytes"] == 3500
    assert during["GPU"]["vblank_frequency"] == 120
    online.session(root, engines.chosen(root))                                  # the launcher was closed during the game: still the first values
    during["Network"]["p2p_port"] = 5
    config.write_json(path, during)                                             # changed by the player since
    online.back(root)
    assert config.read_json(path)["Network"] == {"p2p_port": 5}


@pytest.mark.parametrize("what", ["down", "off", "nameless", "edited", "mod"])
def test_play_starts_offline_without_asking(ready, root, main, monkeypatch, what):
    config.write_json(os.path.join(main, "icehouse_online.json"), {"enabled": True, "username": "", "server": "192.0.2.9"})
    if what == "down":
        monkeypatch.setattr(online, "reach", lambda root: False)
    elif what == "off":
        assert ready.set_pref("online_off", True) == {}
    elif what == "nameless":
        config.update(root, online_name=None)
    elif what == "edited":
        config.update(root, roster_edited=True)
    else:
        monkeypatch.setattr(api.mods, "inside", lambda root: {"name": "Center Ice", "version": "1", "whole": True, "files": []})
    assert ready.play() == {}
    assert ready._signed["on"] is False and bool(ready._signed["why"]) == (what in ("down", "edited", "mod"))
    assert config.read_json(os.path.join(main, "icehouse_online.json"))["enabled"] is False
    wait(lambda: ready.state()["last_run"])
    assert ran(main)[3].endswith(os.path.join("patches", "nhl24.xml"))


def test_an_older_or_another_engine_keeps_play_online(ready, root, main, tmp_path, fake_exe):
    config.update(root, engine_version="0.9.5.2")
    assert ready.state()["online"]["one"] is False
    config.update(root, engine_version="0.9.5.3")
    other = tmp_path / "other"
    (other / "user").mkdir(parents=True)
    shutil.copy(fake_exe, other / "nhl24_new.exe")
    engines.add(root, str(other))
    assert ready.state()["online"]["one"] is False and ready.play() == {}
    assert not os.path.exists(other / "user" / "icehouse_online.json")


def test_the_test_switch_signs_in_while_the_server_is_off(ready, root, main, monkeypatch):
    monkeypatch.setattr(online, "reach", lambda root: False)
    config.update(root, online_always=True)
    assert ready.play() == {} and ready._signed["on"] is True
    assert config.read_json(os.path.join(main, "icehouse_online.json"))["enabled"] is True


def test_a_testers_launcher_is_not_offered_the_released_one(ready, root, monkeypatch):
    from icehouse import update
    monkeypatch.setattr(update, "packed", lambda: True)
    ready._own = {"version": "9.9.9"}
    os.makedirs(os.path.join(root, "online"))
    config.write_json(os.path.join(root, "online", "server.json"), {"server": "192.0.2.7", "test": True})
    assert ready._own_update() is None and ready.state()["own_update"] is None
    config.write_json(os.path.join(root, "online", "server.json"), {"server": "192.0.2.7"})
    assert ready._own_update() == "9.9.9"
