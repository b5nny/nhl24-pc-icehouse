import json
import os
import shutil
import time

import pytest

from conftest import wait
from icehouse import config, engines, launch, saves


def engine_at(folder, fake_exe, name, user=True):
    os.makedirs(os.path.join(folder, "user") if user else folder)
    return shutil.copy(fake_exe, os.path.join(folder, name))


def how(exe, ms, code):
    with open(os.path.join(os.path.dirname(exe), "how.txt"), "w") as f:
        f.write(f"{ms} {code}")


def ran(exe):
    return open(os.path.join(os.path.dirname(exe), "ran.txt")).read().split("\n")


def put_save(user, text, title="CUSA37933"):
    d = os.path.join(user, "home", "1000", "savedata", title, "slot")
    os.makedirs(d, exist_ok=True)
    with open(os.path.join(d, "data"), "w") as f:
        f.write(text)
    return os.path.join(d, "data")


def test_play_close_and_crash(ready, root):
    exe = engines.main_exe(root)
    save = put_save(os.path.join(os.path.dirname(exe), "user"), "one")
    how(exe, 1500, 0)
    assert ready.play() == {}
    s = ready.state()
    assert s["running"] and s["mine"] and len(s["backups"]) == 1
    for answer in (ready.play(), ready.set_engine("fsr", False), ready.restore(s["backups"][0]), ready.get_engine(),
                   ready.pick_engine("nhl24pc"), ready.backup_now()):                        # nothing is written while it runs
        assert "running" in answer["error"]
    wait(lambda: ready.state()["last_run"])
    folder = os.path.dirname(exe)
    assert ran(exe) == ["--game", os.path.join(root, "game", "eboot.bin"), "--patch",
                        os.path.join(folder, "user", "patches", "nhl24.xml"), f"cwd={folder}", "drain=", "priority=Normal", "diag="]
    assert ready.state()["last_run"]["code"] == 0 and open(save).read() == "one"
    how(exe, 0, 3)
    ready.set_pref("stable", True)
    wait(lambda: not ready.state()["running"])
    assert ready.play() == {}
    wait(lambda: ready.state()["last_run"]["code"] == 3)
    assert "drain=1" in ran(exe)
    assert not os.path.exists(os.environ["APPDATA"])


def test_the_players_own_engines(ready, root, fake_exe, tmp_path):
    ice = engine_at(str(tmp_path / "ice"), fake_exe, "nhl24_new.exe")
    shad = engine_at(str(tmp_path / "shad"), fake_exe, "shadPS4.exe", user=False)
    engines.add(root, os.path.dirname(ice))
    assert ready.state()["engine"]["kind"] == "icehouse" and ready.play() == {}
    wait(lambda: ready.state()["last_run"])
    assert ran(ice)[:2] == ["--game", os.path.join(root, "game", "eboot.bin")] and "--patch" not in ran(ice)
    engines.add(root, shad)
    s = ready.state()
    assert s["engine"]["kind"] == "shadps4" and s["engine"]["shared"] and "stable" in s["engine"]["lacks"]
    assert len(s["engines"]) == 3 and s["engine"]["settings"] is None
    assert "engine itself" in ready.set_engine("fsr", False)["error"] and not os.path.exists(os.environ["APPDATA"])
    wait(lambda: not ready.state()["running"])
    assert "shadPS4" in ready.play()["ask"] and not os.path.exists(os.path.join(tmp_path, "shad", "ran.txt"))
    assert ready.play(True) == {}
    wait(lambda: os.path.exists(os.path.join(tmp_path, "shad", "ran.txt")))
    wait(lambda: not ready.state()["running"])
    ready.forget_engine()
    assert ready.state()["engine"]["id"] == "nhl24pc" and os.path.isfile(shad)
    with pytest.raises(ValueError):
        engines.add(root, root)


def test_restore_keeps_a_way_back(ready, root):
    engine = engines.chosen(root)
    user = engines.user_dir(engine)
    save, other = put_save(user, "old"), put_save(user, "nhl19", "CUSA11111")
    assert ready.backup_now() == {}
    first = ready.state()["backups"][0]
    put_save(user, "new")
    put_save(user, "nhl19 later", "CUSA11111")
    assert ready.restore(first) == {}
    assert open(save).read() == "old" and open(other).read() == "nhl19 later"
    undo = next(n for n in ready.state()["backups"] if "before restore" in n)
    assert ready.restore(undo) == {} and open(save).read() == "new"
    assert "not there" in ready.restore("../x.zip")["error"]
    assert not [n for n in os.listdir(user) if n.startswith(".")]


def test_restore_that_fails_leaves_the_saves(ready, root, monkeypatch):
    engine = engines.chosen(root)
    user = engines.user_dir(engine)
    save = put_save(user, "old")
    mine = os.path.join(user, "home", "1000", "savedata", "CUSA37933.old")
    os.makedirs(mine)
    ready.backup_now()
    first = ready.state()["backups"][0]
    put_save(user, "new")
    real = os.replace

    def held(a, b):
        if b.endswith("CUSA37933") and not a.endswith(".now"):
            raise PermissionError(13, "in use")
        return real(a, b)
    monkeypatch.setattr(saves.os, "replace", held)
    assert "error" in ready.restore(first)
    monkeypatch.undo()
    assert open(save).read() == "new" and os.path.isdir(mine)


def test_only_the_newest_backups_stay(root, tmp_path, monkeypatch):
    engine = {"kind": "nhl24pc", "exe": str(tmp_path / "e" / "nhl24.exe")}
    user = str(tmp_path / "e" / "user")
    put_save(user, "x")
    for i in range(saves.KEEP + 3):
        monkeypatch.setattr(saves.time, "strftime", lambda f, i=i: f"2026-01-01 00.00.{i:02d}")
        saves.backup(root, engine, user)
    names = saves.listing(root, engine)
    assert len(names) == saves.KEEP and names[0].endswith("12.zip")


def test_settings_keep_unknown_keys(ready, root):
    path = os.path.join(engines.main_folder(root), "user", "config.json")
    for name, value in (("display", "borderless"), ("size", "1440p"), ("sharpen", 70), ("vsync", True), ("language", "cs"),
                        ("fsr", False), ("one_player", True)):
        assert ready.set_engine(name, value) == {}
        assert ready.state()["engine"]["settings"][name] == value
    data = json.load(open(path, encoding="utf-8"))
    assert data["Odd"] == {"keep": 1} and data["GPU"]["rcas_attenuation"] == 300 and data["Input"]["merge_controllers"] is True
    assert "fsr_enabled" in open(path + ".before-icehouse", encoding="utf-8-sig").read()
    assert "error" in ready.set_engine("evil", True) and "error" in ready.set_engine("size", "8K")
    with open(path, "w") as f:
        f.write("{broken")
    assert "error" in ready.set_engine("fsr", True) and open(path).read() == "{broken"


def test_settings_defaults(tmp_path):
    s = config.read_engine(str(tmp_path / "none.json"))
    assert s["display"] == "window" and s["fsr"] and s["language"] == "en" and s["sharpen"] == 75


def test_a_custom_roster_can_be_set_aside(ready, root):
    user = engines.user_dir(engines.chosen(root))
    save = put_save(user, "profile")
    assert not ready.state()["custom_roster"]
    custom = os.path.join(user, "home", "1000", "savedata", "CUSA37933", "RosterCustom0")
    os.makedirs(custom)
    with open(os.path.join(custom, "DATA"), "w") as f:
        f.write("mine")
    assert ready.state()["custom_roster"] and ready.set_rosters_aside() == {}
    s = ready.state()
    assert not s["custom_roster"] and not os.path.exists(custom) and open(save).read() == "profile"
    assert ready.set_rosters_aside()["error"]
    engine, only = engines.chosen(root), s["backups"][0]
    for i in range(saves.KEEP + 3):                            # later backups never push the only copy out
        saves.backup(root, engine, user, f"n{i:02}")
    assert len(saves.listing(root, engine)) == saves.KEEP + 1
    assert ready.restore(only) == {} and open(os.path.join(custom, "DATA")).read() == "mine"


def test_runs_logs_and_priority(ready, root, monkeypatch):
    monkeypatch.setattr(launch, "CRASHES", 2)
    exe = engines.main_exe(root)
    config.update(root, last_run={"seconds": 9, "code": 0, "ended": 1}, played=9)       # from before there was a list
    assert [r["seconds"] for r in ready.state()["runs"]] == [9]
    assert ready.set_priority("realtime")["error"] and ready.set_priority("higher") == {} and ready.set_pref("diag", True) == {}
    for n in range(2, launch.CRASHES + 4):
        how(exe, 0, 3)
        assert ready.play() == {}
        wait(lambda: len(ready.state()["runs"]) == n and not ready.state()["running"])
        time.sleep(1.05)                            # a log's name has seconds in it
    runs = ready.state()["runs"]
    assert "priority=AboveNormal" in ran(exe) and "diag=1" in ran(exe)
    assert len(runs) == launch.CRASHES + 3 and [bool(r["log"]) for r in runs] == [True] * launch.CRASHES + [False] * 3
    text = ready.read_log(runs[0]["log"])["text"]
    assert "log of" in text and root not in text
    for name in ("..\\config.json", "nothing.log", None):
        assert ready.read_log(name)["error"]


def test_several_copies_of_the_game(ready, root, tmp_path, monkeypatch):
    ours, other = os.path.join(root, "game"), str(tmp_path / "second" / "game")
    shutil.copytree(ours, other)
    shutil.copytree(ours + "-UPDATE", other + "-UPDATE")
    assert [g["dir"] for g in ready.state()["games"]] == [ours]
    monkeypatch.setattr(ready, "_pick", lambda *a, **k: os.path.dirname(other))
    assert ready.choose_game() == {} and ready.state()["game_dir"] == other
    assert ready.pick_game(ours) == {} and ready.state()["game_dir"] == ours
    assert [(g["dir"], g["on"], g["ready"]) for g in ready.state()["games"]] == [(ours, True, True), (other, False, True)]
    assert ready.pick_game(str(tmp_path))["error"] and ready.pick_game(other) == {}
    os.rename(other, other + "x")
    assert [g["found"] for g in ready.state()["games"]] == [True, False] and ready.pick_game(ours) == {} and ready.pick_game(other)["error"]
    os.rename(other + "x", other)
    assert ready.pick_game(other) == {} and ready.forget_game() == {}
    assert [g["dir"] for g in ready.state()["games"]] == [ours] and os.path.isdir(other)


def test_frame_rate_limit(ready, root):
    path = os.path.join(os.path.dirname(engines.main_exe(root)), "user", "config.json")
    assert ready.state()["engine"]["settings"]["cap"] == 60
    assert ready.set_engine("cap", 120) == {} and ready.set_engine("fps", True) == {}
    data = config.read_json(path)
    assert data["GPU"]["vblank_frequency"] == 120 and data["General"]["show_fps_counter"] is True
    for bad in (30, "120", True, None):
        assert ready.set_engine("cap", bad)["error"]
    assert ready.state()["engine"]["settings"]["cap"] == 120


def test_the_last_runs_keep_their_logs(tmp_path):
    log = tmp_path / launch.LOG
    for i in range(launch.KEPT + 2):
        log.write_text(str(i))
        os.utime(log, (1_700_000_000 + i * 60,) * 2)
        launch.keep_run_log(str(tmp_path), str(log))
    kept = sorted(p for p in tmp_path.iterdir() if p.name.startswith("run-"))
    assert [p.read_text() for p in kept] == [str(i) for i in range(2, launch.KEPT + 2)]
    launch.keep_run_log(str(tmp_path), str(tmp_path / "gone.log"))      # nothing to copy is no reason to stop the game
