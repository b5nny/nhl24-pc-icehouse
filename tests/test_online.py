import hashlib
import json
import os
import shutil
import subprocess
import sys
import time
import zipfile

import pytest

from conftest import wait
from icehouse import api, config, crosscrease, download, engines, launch, online

PATCH = "<Patch><!-- test --></Patch>"


@pytest.fixture(autouse=True)
def _nothing_else_runs(monkeypatch):
    monkeypatch.setattr(online, "WAIT_S", .2)
    monkeypatch.setattr(online, "reach", lambda root: True)            # no test asks a real server
    monkeypatch.setattr(online, "news", lambda root: None)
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
    assert ready.state()["online"] == {"installed": True, "name": "Earlier", "server": "10.0.0.5", "edited": False, "pro": False, "up": None, "news": None,
                                       "off": False, "mod": None, "one": False, "now": None, "account": False, "accounts": False, "live": None, "roster": None, "hide_name": False, "counts": None, "safety_asked": False}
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


REACH, NEWS = online.reach, online.news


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
def says(root, monkeypatch):
    """A server that answers what the test puts in says["body"]."""
    import http.server
    import threading
    said = {"code": 200, "body": b"", "asked": []}

    class Answer(http.server.BaseHTTPRequestHandler):
        def do_GET(self):
            said["asked"].append((self.path, self.headers.get("User-Agent")))
            self.send_response(said["code"])
            self.end_headers()
            self.wfile.write(said["body"])

        def do_POST(self):
            said["told"] = (self.path, json.loads(self.rfile.read(int(self.headers["Content-Length"]))))
            self.do_GET()

        def log_message(self, *args):
            pass

    with http.server.HTTPServer(("127.0.0.1", 0), Answer) as server:
        threading.Thread(target=server.serve_forever, args=(.02,), daemon=True).start()
        os.makedirs(os.path.join(root, "online"), exist_ok=True)
        config.write_json(os.path.join(root, "online", "server.json"), {"server": "127.0.0.1", "web_port": server.server_port})
        monkeypatch.setattr(online, "WAIT_S", 2)
        yield said
        server.shutdown()


def test_what_the_server_says(root, says):
    def ask(data, code=200):
        says.update(code=code, body=data if isinstance(data, bytes) else json.dumps(data).encode())
        return NEWS(root)
    assert ask({"icehouse_online": 1, "open": True, "message": ""}) == {"open": True, "text": ""}
    assert ask({"icehouse_online": 1, "open": False, "message": " Tonight\n at 8 \u202e<b> "}) == {"open": False, "text": "Tonight at 8 <b>"}
    assert len(ask({"icehouse_online": 1, "open": False, "message": "x" * 900})["text"]) == 200
    assert ask({"icehouse_online": 1, "open": False, "message": 5}) == {"open": False, "text": ""}
    assert says["asked"][0] == ("/icehouse/online", None)                       # nothing about the player is sent
    for other in (b"", b"<html>", b"[1]", b"\xff", {"open": False}, {"icehouse_online": 2, "open": False}, {"icehouse_online": 1, "open": "no"},
                  {"icehouse_online": 1, "open": False, "message": "x" * 5000}):
        assert ask(other) is None                                               # an older server: as before
    assert ask({"icehouse_online": 1, "open": False}, 404) is None
    config.write_json(os.path.join(root, "online", "server.json"), {"server": ""})
    assert NEWS(root) is None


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


@pytest.mark.parametrize("own", [True, False])
def test_roster_edits_do_not_matter_when_the_server_gives_the_roster(ready, root, main, monkeypatch, own):
    config.update(root, roster_edited=True)
    monkeypatch.setattr(online, "reach", lambda root: True)
    monkeypatch.setattr(online, "news", lambda root: {"open": True, "text": "", **({"own_rosters": True} if own else {})})
    assert ready.play() == {}
    assert ready._signed == {"on": own, "why": None if own else "your game has roster edits"}
    wait(lambda: ready.state()["last_run"])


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


def test_play_offline_leaves_the_server_alone(ready, root, main, monkeypatch):
    config.write_json(os.path.join(main, "icehouse_online.json"), {"enabled": True, "username": "", "server": "192.0.2.9"})
    asked = []
    for name in ("reach", "news", "tell", "live"):
        monkeypatch.setattr(online, name, lambda *a, name=name, **k: asked.append(name))
    monkeypatch.setattr(ready._pings, "look", lambda *a: asked.append("pings"))
    assert ready.play(False, False, True) == {} and ready._signed == {"on": False, "why": None}
    wait(lambda: ready.state()["last_run"] and not ready.state()["running"])
    assert asked == [] and config.read_json(os.path.join(main, "icehouse_online.json"))["enabled"] is False
    assert ran(main)[3].endswith(os.path.join("patches", "nhl24.xml")) and not config.load(root)["online_off"]           # only this time


def test_the_game_shows_the_saved_name_offline_too(ready, root, main):
    path, other = os.path.join(main, "users.json"), {"user_id": 1001, "player_index": 2, "user_name": "shadPS4-2"}

    def play(name):
        config.update(root, online_name=name)
        assert ready.play(False, False, True) == {}
        wait(lambda: not ready.state()["running"])
        return config.read_json(path)
    os.path.exists(path) and os.remove(path)
    new = play("Harbor")                                                               # the engine's first start: as it makes the file itself
    assert [(u["user_id"], u["player_index"], u["user_color"], u["user_name"]) for u in new["Users"]["user"]] == [
        (1000, 1, 1, "Harbor"), (1001, 2, 2, "shadPS4-2"), (1002, 3, 3, "shadPS4-3"), (1003, 4, 4, "shadPS4-4")]
    save = os.path.join(main, "home", "1000", "savedata", "x")
    os.makedirs(save)
    config.write_json(path, {"Users": {"commit_hash": "x", "user": [{"user_id": 1000, "user_color": 3, "user_name": "shadPS4"}, other]}, "more": 1})
    assert play("Harbor") == {"Users": {"commit_hash": "x", "user": [{"user_id": 1000, "user_color": 3, "user_name": "Harbor"}, other]}, "more": 1}
    assert play("Harbor2")["Users"]["user"][0]["user_name"] == "Harbor2" and os.listdir(os.path.dirname(os.path.dirname(save))) == ["savedata"]
    data = config.read_json(path)
    data["Users"]["user"][0]["user_name"] = "Mine"                                      # named in the engine itself
    config.write_json(path, data)
    assert play("Harbor") == data
    for odd in ({}, {"Users": []}, {"Users": {"user": [5]}}, {"Users": {"user": None}}):
        config.write_json(path, odd)
        assert play("Harbor") == odd


def test_play_follows_the_switch_of_the_server(ready, root, main, monkeypatch):
    said = {"open": False, "text": "Next test tonight at 8"}
    monkeypatch.setattr(online, "news", lambda root: said)
    assert ready.online_look() == {} and ready.state()["online"]["news"] == said
    assert ready.play() == {}
    assert ready._signed == {"on": False, "why": "online play is closed for now: Next test tonight at 8"}
    assert not online._read(main, "icehouse_online.json").get("enabled")
    wait(lambda: ready.state()["last_run"] and not ready.state()["running"])
    said = {"open": True, "text": ""}
    assert ready.play() == {} and ready._signed == {"on": True, "why": None}
    wait(lambda: not ready.state()["running"])
    monkeypatch.setattr(online, "reach", lambda root: False)
    ready.online_look()
    assert ready.state()["online"]["news"] is None                              # an old message does not stay


MOD = {"name": "Center Ice mod", "version": "2026.12.22"}
SHOTS = ('<Patch><Metadata Name="Shots" isEnabled="true" AppVer="01.60"><PatchList><Line Type="byte" Address="0x20" Value="01"/>'
         '</PatchList></Metadata></Patch>')


@pytest.fixture
def modded(root, main, monkeypatch, tmp_path):
    """The Center Ice mod is in the game, with gameplay values, and the server allows it."""
    values = tmp_path / "mod.xml"
    values.write_text(SHOTS)
    monkeypatch.setattr(api.mods, "inside", lambda root: {**MOD, "whole": True, "files": []})
    monkeypatch.setattr(api.gameplay, "of", lambda root: str(values))
    monkeypatch.setattr(online, "news", lambda root: {"open": True, "text": "", "mods": [MOD]})
    told = []
    monkeypatch.setattr(online, "tell", lambda root, mod: told.append(mod))
    return told


def test_play_signs_in_with_a_mod_that_the_server_allows(ready, root, main, modded):
    assert ready.play() == {} and ready._signed == {"on": True, "why": None}
    assert modded == [{**MOD, "gameplay": hashlib.sha256(SHOTS.encode()).hexdigest()}]
    assert ready.state()["online"]["mod"] is None
    wait(lambda: ready.state()["last_run"] and not ready.state()["running"])
    patch = ran(main)[3]
    assert patch == os.path.join(main, "nhl24-with-mod.xml") and "Shots" in open(patch).read()
    assert open(os.path.join(main, "nhl24-online.xml")).read() == PATCH
    assert ready.set_pref("gameplay", False) == {} and ready.play(True) == {}                            # without the gameplay values
    assert modded[1] == {**MOD, "gameplay": ""}
    wait(lambda: not ready.state()["running"])
    assert ran(main)[3] == os.path.join(main, "nhl24-online.xml")


@pytest.mark.parametrize("allowed, why", [(None, "has a mod package in it"), ([], "has a mod package in it"),
                                          ([{**MOD, "version": "2027.1.5"}], "online play uses Center Ice mod 2027.1.5")])
def test_a_mod_that_the_server_does_not_allow_stays_offline(ready, root, main, modded, monkeypatch, allowed, why):
    monkeypatch.setattr(online, "news", lambda root: {"open": True, "text": "", **({} if allowed is None else {"mods": allowed})})
    config.update(root, online_always=True)
    if allowed is not None:
        said = ready.play()                                                                          # first it is asked about, and nothing starts
        assert said["mod"]["anyway"] == "Play offline" and not ready.state()["running"] and modded == []
    assert ready.play(True) == {} and ready._signed["on"] is False and why in ready._signed["why"]
    assert [m["version"] for m in modded] == ([] if allowed is None else ["2026.12.22"]) and why in ready.state()["online"]["mod"]
    assert not online._read(main, "icehouse_online.json").get("enabled")


def test_without_a_mod_the_server_hears_that_too(ready, root, main, modded, monkeypatch):
    monkeypatch.setattr(api.mods, "inside", lambda root: None)
    said = ready.play()
    assert said["mod"]["title"] == "You're playing without Center Ice" and said["mod"]["anyway"] == "Play anyway" and modded == []
    assert ready.play(True) == {} and ready._signed["on"] is True and modded == [None]
    wait(lambda: not ready.state()["running"])
    assert ran(main)[3] == os.path.join(main, "nhl24-online.xml")
    monkeypatch.setattr(online, "tell", lambda root, mod: "try again later")
    assert ready.play(True) == {} and ready._signed == {"on": False, "why": "try again later"}
    wait(lambda: not ready.state()["running"])
    monkeypatch.setattr(online, "news", lambda root: {"open": True, "text": ""})                     # an older server is not told
    assert ready.play() == {} and ready._signed["on"] is True


def test_no_warning_when_it_does_not_matter(ready, root, main, modded, monkeypatch):
    monkeypatch.setattr(api.mods, "inside", lambda root: None)
    play = lambda **more: (ready.play(**more), wait(lambda: not ready.state()["running"]))[0]
    assert play(offline=True) == {}                                                                  # Play offline
    config.update(root, online_off=True)
    assert play() == {}                                                                              # Always start offline
    config.update(root, online_off=False)
    monkeypatch.setattr(online, "news", lambda root: {"open": False, "text": "", "mods": [MOD]})
    assert play() == {} and "closed" in ready._signed["why"]
    monkeypatch.setattr(online, "news", lambda root: {"open": True, "text": "", "mods": []})
    assert play() == {} and ready._signed["on"] is True                                              # a server without mods
    monkeypatch.setattr(online, "reach", lambda root: False)
    assert play() == {} and "does not answer" in ready._signed["why"]


def test_the_server_is_asked_once_for_each_start(ready, root, main, modded, monkeypatch):
    asked = []
    monkeypatch.setattr(online, "reach", lambda root: asked.append(1) or True)
    assert ready.play() == {} and len(asked) == 1


def test_the_warning_switches_the_gameplay_changes_on(ready, root, main, modded, monkeypatch):
    monkeypatch.setattr(api.gameplay, "brings", lambda root: True)
    config.update(root, gameplay=False)
    said = ready.play()
    assert said["mod"]["kind"] == "off" and said["mod"]["fix"] == "Switch them on and play" and modded == []
    assert ready.mod_fix() == {"start": True} and config.load(root)["gameplay"] is True
    assert ready.play() == {} and modded[0]["gameplay"]


def test_the_warning_finds_the_right_package(ready, root, main, modded, monkeypatch, tmp_path):
    """Exactly the version that the server uses, not the newest one; on this PC before a download."""
    file = tmp_path / "ice.cimspkg"
    file.write_text("x")
    here = {**MOD, "file": str(file), "zip": False, "size": 1}
    far = {**MOD, "size": 1383410699}
    did = []
    monkeypatch.setattr(ready, "_put_in", lambda new, root: did.append(("put", new)))
    monkeypatch.setattr(ready, "_get_mod", lambda package: did.append(("get", package)))
    monkeypatch.setattr(ready, "_mod_ready", lambda: None)
    monkeypatch.setattr(api.mods, "rosters_in", lambda root: False)
    monkeypatch.setattr(ready, "_scan", lambda *a: None)
    monkeypatch.setattr(api.mods, "inside", lambda root: {**MOD, "version": "2026.9.30", "whole": True, "files": []})
    newest = {**here, "version": "2027.1.5"}
    ready._packages, ready._online = (time.monotonic(), None, [newest, here]), far
    said = ready.play()["mod"]
    assert said["kind"] == "older" and said["fix"] == "Put Center Ice 2026.12.22 in" and "on this PC" in said["text"]
    assert ready.mod_fix() == {"tab": "mods", "goes_in": True} and did == [("put", here)]
    os.remove(file)
    said = ready.play()["mod"]
    assert said["fix"] == "Download Center Ice 2026.12.22" and "1.3 GB" in said["text"]
    assert ready.mod_fix()["goes_in"] and did[1:] == [("get", far)] and config.load(root)["mod_get"] == MOD["version"]
    monkeypatch.setattr(ready, "_mod_no", lambda package: package and "It is for the other edition.")      # the European game: no download offered
    said = ready.play()["mod"]
    assert said["fix"] == "Open the Mods tab" and said["text"].endswith("other edition.") and ready.mod_fix()["goes_in"] is False
    monkeypatch.setattr(ready, "_mod_no", lambda package: None)
    ready._online = {**far, "version": "2027.1.5"}                                                   # neither has it: nothing wrong goes in
    assert ready.play()["mod"]["fix"] == "Open the Mods tab" and ready.mod_fix() == {"tab": "mods", "goes_in": False} and len(did) == 2
    assert ready.mod_fix() == {"tab": "mods", "goes_in": False} and modded == []


def test_play_online_with_a_mod(ready, root, fake_exe, modded, monkeypatch):
    folder = put_engine(root, fake_exe)
    assert ready.play_online() == {} and modded[0]["gameplay"]
    wait(lambda: ready.state()["last_run"] and not ready.state()["running"])
    assert ran(os.path.join(folder, "user"))[3].endswith("nhl24-with-mod.xml")
    monkeypatch.setattr(online, "news", lambda root: None)
    assert "does not take it" in ready.play_online()["ask"] and len(modded) == 1


def test_the_server_is_told_about_the_mod(root, says):
    config.update(root, online_name="B5nny")
    says["body"] = b'{"icehouse_game": 1, "ok": true}'
    assert online.tell(root, {**MOD, "gameplay": ""}) is None
    assert says["told"] == ("/icehouse/game", {"icehouse_game": 1, "name": "B5nny", "mod": {**MOD, "gameplay": ""}})
    says["body"] = b'{"icehouse_game": 1, "ok": false, "message": "Not\\n today"}'
    assert online.tell(root, None) == "Not today" and says["told"][1]["mod"] is None
    for other in (b"", b"[1]", b'{"server": "x"}', b'{"icehouse_game": 1, "ok": "yes"}'):
        says["body"] = other
        assert "did not take" in online.tell(root, None)
    says["body"] = json.dumps({"icehouse_online": 1, "open": True, "mods": [{**MOD, "x": 1}, 5, {"name": 3}]}).encode()
    assert NEWS(root)["mods"] == [MOD, {"name": "", "version": ""}]


def test_play_online_says_that_it_is_closed(ready, root, fake_exe, monkeypatch):
    put_engine(root, fake_exe)
    ready.online_name("B5nny")
    monkeypatch.setattr(online, "news", lambda root: {"open": False, "text": "Back on Friday"})
    assert 'closed for now' in ready.play_online()["ask"] and "Back on Friday" in ready.play_online()["ask"]
    assert not ready.state()["running"]


def test_an_offline_start_keeps_the_mods_gameplay(ready, root, main, monkeypatch):
    mine = os.path.join(main, "patches", "with-mod.xml")
    config.write_text(mine, PATCH)
    monkeypatch.setattr(ready, "_mod_patches", lambda engine, prefs: mine)
    monkeypatch.setattr(online, "reach", lambda root: False)
    assert ready.play() == {}
    wait(lambda: ready.state()["last_run"])
    assert ran(main)[3] == mine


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


def pack(folder, monkeypatch, **files):
    """As if this launcher were an exe with these files of the KIT in it."""
    folder.mkdir()
    with zipfile.ZipFile(folder / online.PACKED, "w") as z:
        for name, text in files.items():
            z.writestr({"server": "server.json", "patch": "nhl24-online.xml", "first": "config.default.json"}[name], text)
    monkeypatch.setattr(sys, "_MEIPASS", str(folder), raising=False)


def test_the_next_launcher_goes_on_with_the_testers_server(root, tmp_path, monkeypatch):
    test = json.dumps({"server": "192.0.2.7", "test": True})
    pack(tmp_path / "tester", monkeypatch, server=test, patch=PATCH)
    online.keep(root)
    kept = os.path.join(root, "online", online.KEPT)
    assert sorted(os.listdir(kept)) == ["nhl24-online.xml", "server.json"]
    for n, files in enumerate(({}, {"server": json.dumps({"server": ""}), "patch": "newer"})):       # a release without a server
        pack(tmp_path / f"release{n}", monkeypatch, **files)
        online.keep(root)
        assert online.status(root)["server"] == "192.0.2.7" and online.private(root)
        assert online._kit(root, "nhl24-online.xml") == files.get("patch", PATCH)
    monkeypatch.delattr(sys, "_MEIPASS")
    assert online.status(root)["server"] == "192.0.2.7"
    pack(tmp_path / "open", monkeypatch, server=json.dumps({"server": "192.0.2.8"}))                 # the server is open to everyone
    online.keep(root)
    assert online.status(root)["server"] == "192.0.2.8" and not online.private(root)
    assert open(os.path.join(kept, "server.json")).read() == test
    config.write_json(os.path.join(root, "online", "server.json"), {"server": "192.0.2.9"})
    assert online.status(root)["server"] == "192.0.2.9"


def test_only_a_testers_launcher_keeps_its_server(root, tmp_path, monkeypatch):
    online.keep(root)
    for n, text in enumerate((json.dumps({"server": "192.0.2.7"}), json.dumps({"server": "", "test": True}), "no", "[]")):
        pack(tmp_path / str(n), monkeypatch, server=text)
        online.keep(root)
    assert not os.path.exists(os.path.join(root, "online"))


def test_a_tester_is_only_offered_a_release_that_goes_on_with_the_server(ready, root, tmp_path, server, monkeypatch):
    from icehouse import update
    from test_updates import own_release
    own_release(server, {"NHL-24-Icehouse.exe": b"MZ"})
    source = server / "online-9.0.0.py"
    monkeypatch.setenv("ICEHOUSE_OWN_SOURCE", os.environ["ICEHOUSE_OWN_RELEASES"].rsplit("/", 1)[0] + "/online-{}.py")
    monkeypatch.setattr(update, "packed", lambda: True)
    pack(tmp_path / "tester", monkeypatch, server=json.dumps({"server": "192.0.2.7", "test": True}))
    assert ready.check_engine() == {} and ready.state()["own_update"] is None                        # no source at that tag
    source.write_text("SERVER = {}\n")
    assert ready.check_engine() == {} and ready.state()["own_update"] is None                        # an older source
    source.write_bytes(open(online.__file__, "rb").read())
    assert ready.check_engine() == {} and ready.state()["own_update"] == "9.0.0"                     # one like this
    source.unlink()
    pack(tmp_path / "public", monkeypatch)
    assert ready.check_engine() == {} and ready.state()["own_update"] == "9.0.0"                     # everybody else: as before


def test_play_signs_in_with_ps4_pro_mode(ready, root, main, monkeypatch):
    path = os.path.join(main, "config.json")
    config.write_engine(path, "pro", True)
    config.write_engine(path, "memory", 3500)
    monkeypatch.setattr(ready, "_pro_kept", lambda: {"size": "00"})
    monkeypatch.setattr(ready, "_pro_on", lambda path: None)
    assert ready.play() == {} and ready._signed == {"on": True, "why": None}
    assert config.read_engine(path)["pro"] is True
    wait(lambda: ready.state()["last_run"] and not config.load(root).get("online_before"))
    assert config.read_engine(path)["pro"] is True and config.read_engine(path)["memory"] == 3500               # it stays on


def test_ps4_pro_mode_is_asked_about(ready, root, fake_exe, monkeypatch):
    put_engine(root, fake_exe)
    ready.online_name("B5nny")
    monkeypatch.setattr(ready, "_pro_kept", lambda: {"size": "00"})
    assert "PS4 Pro mode" in ready.play_online()["ask"]


def test_a_sign_in_stays_with_its_server(root, tmp_path):
    user, path = str(tmp_path), os.path.join(str(tmp_path), "icehouse_online.json")
    config.write_json(path, {"server": "192.0.2.7", "account_id": 7, "session_token": "a", "refresh_token": "b", "other": 1})
    online._sign_in(user, {"name": "Earlier", "server": "192.0.2.7"}, online.SERVER)
    assert config.read_json(path)["session_token"] == "a"
    online._sign_in(user, {"name": "Earlier", "server": "192.0.2.8"}, online.SERVER)
    now = config.read_json(path)
    assert (now["session_token"], now["account_id"], now["other"]) == ("", 0, 1) and "refresh_token" not in now


def test_play_again_while_the_last_run_is_still_written_down(ready, root, main, monkeypatch):
    """Windows can take seconds to say whether the graphics driver had an error. The next game keeps its online settings and its log."""
    slow = [1.5]
    monkeypatch.setattr(launch, "_driver_events", lambda since: (time.sleep(slow.pop()) or "") if slow else "")
    assert ready.play() == {} and ready._signed["on"]
    wait(lambda: not ready._game.mine())
    with open(os.path.join(os.path.dirname(ready.state()["engine"]["exe"]), "how.txt"), "w") as f:
        f.write("2500 0")
    assert ready.play() == {} and ready._signed["on"]
    path = os.path.join(main, "config.json")
    at_start = config.read_json(path)
    time.sleep(1.7)
    assert ready._game.mine() and config.read_json(path) == at_start
    assert at_start["Network"]["connected_to_network"] is True and len(ready.state()["runs"]) == 1
    wait(lambda: len(ready.state()["runs"]) == 2 and not config.load(root).get("online_before"))


def test_live_matches(root, monkeypatch):
    says = {"icehouse_matches": 1, "matches": [
        {"home": "Har-bor", "away": "Shore", "home_team": "TOR", "away_team": "MTL", "mode": "Versus", "seconds": 61, "home_score": 2, "away_score": 1, "period": "2nd", "clock": "12:31", "address": "192.0.2.1"},
        {"home": "x" * 99, "away": 5, "seconds": -1, "home_score": 2}, "no", {"home_score": True, "away_score": 1, "seconds": 600}]}
    monkeypatch.setattr(online, "_asked", lambda *a, **k: says)
    said = online.live(root)
    found = said["matches"]
    assert said["counts"] is None                                                      # an older server, or the list is switched off
    assert [m["seconds"] for m in found] == [600, 61, 0] and [m["score"] for m in found] == [None, [2, 1], None]
    assert found[1]["home_team"] == "TOR" and found[1]["game"] == "NHL 24" and "address" not in found[1] and len(found[2]["home"]) == 24 and found[2]["away"] == ""
    counts = {"online": 2, "players": 1204, "games": 88, "goals": 301}
    for odd, want in ((counts, counts), ({**counts, "more": 1}, counts), ({**counts, "goals": "9"}, None), ({**counts, "online": -1}, None), ({"online": 1}, None), ([1], None)):
        says = {"icehouse_matches": 1, "matches": [], "counts": odd}
        assert online.live(root) == {"matches": [], "counts": want}
    for says in ({}, {"icehouse_matches": 1}, {"icehouse_matches": 1, "matches": {}}):
        assert online.live(root) is None


def test_the_live_list_is_asked_less_often_without_an_answer(ready, monkeypatch):
    asked, says = [], []
    monkeypatch.setattr(crosscrease, "matches", lambda: None)
    monkeypatch.setattr(online, "live", lambda root: asked.append(1) or (says[0] if says else None))
    ready._news = {"live": True}
    for _ in range(6):
        ready.live_look()
    assert len(asked) == 3 and ready.state()["online"]["counts"] is None                # three tries, then it waits
    says.append({"matches": [], "counts": {"online": 1, "players": 2, "games": 3, "goals": 4}})
    ready._live_at -= 60
    for _ in range(2):
        ready.live_look()
    assert len(asked) == 5 and ready.state()["online"]["counts"]["games"] == 3          # it answers: every time again


def test_live_matches_of_both_servers(ready, monkeypatch):
    says, asked = {"open": True, "text": ""}, []
    monkeypatch.setattr(online, "reach", lambda root: True)
    monkeypatch.setattr(online, "news", lambda root: says)
    monkeypatch.setattr(online, "live", lambda root: {"matches": [{"game": "NHL 24"}], "counts": None})
    monkeypatch.setattr(crosscrease, "matches", lambda: asked.append(1) or None)
    ready.online_look()
    assert ready.live_look() == {} and ready.state()["online"]["live"] is None       # ours has no list, theirs does not answer
    says["live"] = True
    ready.online_look()
    assert ready.live_look() == {} and ready.state()["online"]["live"] == [{"game": "NHL 24"}] and len(asked) == 1      # not again so soon
    monkeypatch.setattr(crosscrease, "matches", lambda: [{"game": "NHL 20"}])
    ready._theirs_at -= 60
    ready.live_look()
    assert [m["game"] for m in ready.state()["online"]["live"]] == ["NHL 24", "NHL 20"]
    del says["live"]
    ready.online_look()
    assert [m["game"] for m in ready.state()["online"]["live"]] == ["NHL 20"]


def test_a_player_can_hide_the_name(ready, monkeypatch):
    told = []
    monkeypatch.setattr(online, "tell", lambda root, mod, *hide: told.append(hide))
    for news, hide in (({}, None), ({"mods": []}, ()), ({"live": True}, (False,)), ({"live": True, "mods": []}, (False,))):
        ready._news = news
        ready._tell(None)
        assert told == ([] if hide is None else [hide])
        told.clear()
    assert ready.set_pref("hide_name", True) == {} and ready.state()["online"]["hide_name"] is True
    ready._tell(None)
    assert told == [(True,)]
