"""ICEHOUSE's roster tools as the launcher sees them, with a stand-in for the helper."""
import datetime
import os
import sys
import threading

import pytest

from conftest import wait
from icehouse import api, config, engines, launch, roster

HERE = os.path.dirname(os.path.abspath(__file__))


@pytest.fixture
def tools(ready, root, tmp_path, monkeypatch):
    """The launcher with a game, and its tools open."""
    out = tmp_path / "written.txt"
    start = roster.Tools.start
    monkeypatch.setattr(roster.Tools, "start", lambda self, home: start(self, home, [sys.executable, os.path.join(HERE, "fake_helper.py"), str(out)]))
    monkeypatch.setattr(roster, "exe", lambda: sys.executable)
    monkeypatch.setattr(roster, "find_oodle", lambda root, folder=None: "x")
    ready.out = out
    assert ready.tools_open() == {}
    wait(lambda: "rail" in ready.tools_news(0)["slices"])
    return ready


def save(a):
    """Press Save, up to its question."""
    done = []
    threading.Thread(target=lambda: done.append(a.tool("save", [None])), daemon=True).start()
    wait(lambda: (a.tools_news(0)["slices"].get("question") or {}).get("id") == 7)
    return done


def test_news_and_clicks(tools):
    news = tools.tools_news(0)
    assert news["state"] == "ready" and news["slices"]["rail"] ["rows"] == ["EDM é"]
    assert tools.tools_news(news["seq"])["slices"] == {}
    assert tools.tool("rail_team", ["é", 3]) == {"result": ["rail_team", ["é", 3]]}
    assert tools.tool("bad") == {"error": "No such player."}


def test_a_save_keeps_everything_else_off_the_game(tools, root):
    config.update(root, pkgs=root)
    done = save(tools)
    assert tools.state()["tools"]["busy"]
    for click in (tools.play, tools.install, tools.choose_game, tools.backup_now, lambda: tools.tool("undo_saves")):
        assert click() == {"error": api.WRITING}
    assert tools.tool("rail_team", [1])["result"]           # looking around still works
    tools.tool("answer", [7, "yes"])
    wait(lambda: done)
    assert done[0]["result"] and tools.out.read_text() == "saved" and not tools.state()["tools"]["busy"]


def test_closing_waits_for_the_write(tools):
    save(tools)
    tools.tool("answer", [7, "yes"])
    wait(lambda: tools._tools.writing)
    tools._finish()
    assert tools.out.read_text() == "saved" and not tools._tools.alive()


def test_play_asks_about_unsaved_edits_and_frees_the_memory(tools, root):
    with open(os.path.join(os.path.dirname(engines.main_exe(root)), "how.txt"), "w") as f:
        f.write("400 0")
    tools.tool("edit", [2])
    assert "2 roster edits" in tools.play()["ask"] and tools._tools.alive()
    assert tools.play(True) == {} and not tools._tools.alive()
    assert tools.tools_open() == {"error": api.RUNNING}
    wait(lambda: not tools.state()["running"])
    assert tools.tools_open() == {}


def test_no_write_while_any_nhl24_runs(tools, monkeypatch):
    monkeypatch.setattr(launch.Game, "other", lambda self: True)
    for name in roster.WRITES:
        assert tools.tool(name) == {"error": api.RUNNING}


def test_a_dead_helper_is_said_and_can_be_started_again(tools, root):
    assert "error" in tools.tool("die")
    wait(lambda: tools.state()["tools"]["state"] == "failed")
    assert "boom" in open(os.path.join(root, "logs", "roster-tools.log")).read()
    assert tools.tools_open() == {}
    wait(lambda: tools.state()["tools"]["state"] == "ready")


def test_what_is_missing(launcher, root, tmp_path, monkeypatch):
    need = lambda: launcher.state()["tools"]["need"]
    assert need() == "game" and "not installed" in launcher.tools_open()["error"]
    monkeypatch.setattr(api.install, "installed", lambda p: {"id": "CUSA37933", "region": "US", "base": "1.00", "update": "1.60", "version": "1.60", "ready": True})
    monkeypatch.setattr(roster, "exe", lambda: sys.executable)
    assert need() == "oodle" and "Oodle" in launcher.tools_open()["error"]
    folder = tmp_path / "IceHouseLauncher v5"
    folder.mkdir()
    monkeypatch.setattr(launcher, "_pick", lambda exe=False: str(folder))
    (folder / roster.OODLE).write_bytes(b"not a dll")
    assert "error" in launcher.choose_oodle() and need() == "oodle"
    dll = bytearray(200)
    dll[:2], dll[0x3C], dll[0x80:0x86] = b"MZ", 0x80, b"PE\0\0\x64\x86"
    (folder / roster.OODLE).write_bytes(dll)
    assert need() is None                                    # beside our own folder: found without asking
    (folder / roster.OODLE).rename(tmp_path / roster.OODLE)
    assert need() == "oodle"
    monkeypatch.setattr(launcher, "_pick", lambda exe=False: str(tmp_path))
    assert launcher.choose_oodle() == {} and need() is None
    config.update(root, game=str(tmp_path / "NHL24"))
    assert need() == "name" and "called game" in launcher.tools_open()["error"]


def test_what_the_launcher_looks_up_by_itself(tools, root):
    calls = lambda: (tools._tools.slice("called") or {}).get("names") or []
    tools._auto()
    assert calls() == []                                    # off until the player asks for it
    config.update(root, auto_rosters=True, auto_ratings=True)
    tools._auto()
    wait(lambda: len(calls()) == 2)
    assert calls() == ["update_check", "ratings_build"]
    assert tools.state()["found"] == {"rosters": 5, "ratings": 1234}
    tools._auto()                                           # this week's ratings are there now
    wait(lambda: len(calls()) == 3)
    assert calls()[2] == "update_check"


def test_a_new_week_starts_on_monday():
    day = datetime.date(2026, 12, 24)                       # a Thursday
    week = lambda d: {"week": {"date": d}}
    assert roster.week_due(None, day) and roster.week_due({"week": None}, day) and roster.week_due(week("2026-12-20"), day)
    assert not roster.week_due(week("2026-12-21"), day) and not roster.week_due(week("2026-12-24"), day)


def test_the_online_ratings_go_into_the_game(tools, root, monkeypatch):
    one = {"mod": None, "made": "2026-12-31", "list": "0" * 16, "changed": 2}
    monkeypatch.setattr(tools, "_served_here", lambda: {"one": one})
    monkeypatch.setattr(tools._lists, "players", lambda name: [{"id": 7, "name": "Made Up", "team": "TOR", "changes": [("c_speed", 85, 86), ("team", "MTL", "TOR")]},
                                                               {"id": 9, "name": "Only Moved", "team": "BOS", "changes": [("team", "MTL", "BOS")]}])
    assert tools.online_take() == {}
    wait(lambda: config.load(root).get("online_taken"))
    wait(lambda: not tools.state()["job"])
    assert tools.tools_news(0)["slices"]["got"] == [{"made": "2026-12-31", "players": [{"id": 7, "name": "Made Up", "set": {"c_speed": 86}}]}]
    assert tools._tools.alive()                                              # the player had them open
    assert "Put back the game's roster" in tools.tool("ratings_build")["error"]
    tools.tool("undo_saves")
    wait(lambda: not tools._edited())
    assert config.load(root).get("online_taken") is None and "error" not in tools.tool("ratings_build")
    one["list"] = None
    assert "no list" in tools.online_take()["error"]
