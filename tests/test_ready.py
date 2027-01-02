import zipfile

import pytest

from icehouse import online, ready, report

GOOD = "a" * 64
OTHER = "b" * 64
MOD = {"name": "Center Ice", "version": "2026.12.22", "whole": True, "files": []}


def facts(**kw):
    base = {"game_ready": True, "running": False, "engine_ok": True, "engine_version": "0.9.5.3.3", "engine_hash": "c" * 64,
            "launcher_version": "0.1.3", "launcher_hash": "d" * 64, "server": True, "up": True,
            "news": {"open": True, "text": "", "mods": [{"name": "Center Ice", "version": "2026.12.22"}]},
            "name": "Tester", "account": False, "offline_pref": False, "mod": MOD, "mod_problem": None, "gameplay_switch": True,
            "gameplay": GOOD, "edited": False, "pro": False, "gpu": "RTX", "driver": "32.0.1", "driver_error": None}
    return {**base, **kw}


def bad(r):
    return [i["title"] for i in r["items"] if i["level"] == "bad"]


def test_everything_in_order_is_ready():
    r = ready.check(facts())
    assert r["ready"] and not bad(r)
    assert "Center Ice 2026.12.22, gameplay aaaaaaaa" in r["code"] and "engine 0.9.5.3.3 cccccccc" in r["code"]


def test_server_that_names_another_gameplay_file_is_not_ready():
    news = {"open": True, "text": "", "mods": [{"name": "Center Ice", "version": "2026.12.22", "gameplay": OTHER}]}
    r = ready.check(facts(news=news))
    assert not r["ready"] and bad(r) == ["Game files"] and "bbbbbbbb" in r["items"][-2]["text"] + str(r["items"])
    assert ready.check(facts(news={**news, "mods": [{**news["mods"][0], "gameplay": GOOD}]}))["ready"]


def test_the_same_version_with_no_gameplay_file_does_not_pair():
    assert bad(ready.check(facts(gameplay="", gameplay_switch=True))) == ["Game files"]
    assert bad(ready.check(facts(gameplay_switch=False))) == ["Game files"]


def test_each_thing_that_stops_a_match():
    for change, title in ((dict(game_ready=False), "Game"), (dict(engine_ok=False), "Engine"), (dict(server=False), "Server"), (dict(up=False), "Server"),
                          (dict(news={"open": False, "text": "Back at 9"}), "Server"), (dict(name=""), "Player name"),
                          (dict(offline_pref=True), "Offline switch"), (dict(edited=True), "Roster"), (dict(mod_problem="your game has a mod"), "Game files"),
                          (dict(mod={**MOD, "whole": False}), "Game files")):
        r = ready.check(facts(**change))
        assert not r["ready"] and title in bad(r), change


def test_warnings_do_not_stop_a_match():
    r = ready.check(facts(running=True, pro=True, driver_error="nvlddmkm 13", edited=True, news={"open": True, "text": "", "own_rosters": True}))
    assert r["ready"] and {i["level"] for i in r["items"]} >= {"warn", "ok"}


def test_no_mod_and_no_server_address_in_the_result():
    r = ready.check(facts(mod=None, gameplay=""))
    assert r["ready"] and "no mod" in r["code"] and "192." not in str(r)


CI = {"name": "Center Ice mod", "version": "2026.12.22"}


@pytest.mark.parametrize("mods, mod, more, kind, starts, words", [
    ([CI], None, {}, "none", True, "without it"),
    ([CI], {**CI, "version": "2026.9.30", "gameplay": GOOD}, {}, "older", False, "2026.12.22"),
    ([CI], {**CI, "version": "2027.1.5", "gameplay": GOOD}, {}, "newer", False, "2026.12.22"),
    ([CI], {"name": "Retro", "version": "1", "gameplay": ""}, {}, "other", False, "Center Ice 2026.12.22"),
    ([], {**CI, "gameplay": GOOD}, {}, "closed", False, "takes no mods"),
    ([CI], {**CI, "gameplay": ""}, {"switch": False}, "off", True, "switched them off"),
    ([CI], {**CI, "gameplay": ""}, {}, "broken", True, "Put Center Ice in again"),
    ([{**CI, "gameplay": OTHER}], {**CI, "gameplay": GOOD}, {}, "changed", True, "bbbbbbbb"),
])
def test_what_is_said_about_a_mod_that_does_not_match(mods, mod, more, kind, starts, words):
    r = ready.unlike({"open": True, "mods": mods}, mod, **more)
    assert (r["kind"], r["starts"]) == (kind, starts) and words in r["text"]


def test_nothing_is_said_when_the_mod_matches():
    good = {**CI, "gameplay": GOOD}
    assert ready.unlike({"mods": [CI]}, good) is None and ready.unlike({"mods": [{**CI, "gameplay": GOOD}]}, good) is None
    assert ready.unlike(None, None) is None and ready.unlike({"mods": []}, None) is None
    assert ready.unlike({"mods": [CI]}, {**CI, "gameplay": ""}, brings=False) is None               # a mod without gameplay values
    r = ready.check(facts(mod=None, gameplay="", news={"open": True, "text": "", "mods": [CI]}))
    assert r["ready"] and [i["text"] for i in r["items"] if i["level"] == "warn" and i["title"] == "Game files"][0].startswith("You're playing without Center Ice")


def test_server_gameplay_code_is_read_only_when_it_is_a_hash(monkeypatch):
    said = {"icehouse_online": 1, "open": True, "mods": [{"name": "A", "version": "1", "gameplay": GOOD.upper()}, {"name": "B", "version": "2", "gameplay": "zz"}, {"name": "C", "version": "3"}]}
    monkeypatch.undo()
    monkeypatch.setattr(online, "_asked", lambda *a, **k: said)
    mods = online.news("x")["mods"]
    assert mods == [{"name": "A", "version": "1", "gameplay": GOOD}, {"name": "B", "version": "2"}, {"name": "C", "version": "3"}]


def test_report_hides_the_servers_address(tmp_path):
    log = tmp_path / "l.log"
    log.write_text("connect 203.0.113.9:1234 and 203.0.113.99 ok", encoding="utf-8")
    path = report.make(str(tmp_path), {"x": "203.0.113.9"}, {"l.log": str(log)}, {}, "Tester", hide=("203.0.113.9",))
    with zipfile.ZipFile(path) as z:
        text = z.read("l.log").decode() + z.read("report.txt").decode()
    assert "203.0.113.9" not in text.replace("203.0.113.99", "") and "<server>:1234" in text and "203.0.113.99" in text


def test_gfx_lines_and_faults():
    log = "x\n[GFX-001] card RTX driver 1\n[GFX-101] device lost  here\n[GFX-101] device lost here\nmore"
    lines = ready.gfx_lines(log)
    assert lines == ["[GFX-001] card RTX driver 1", "[GFX-101] device lost here"] and ready.gfx_lines("nothing") == [] and ready.gfx_lines(None) == []
    r = ready.check(facts(gfx=lines))
    assert r["ready"] and any(i["title"] == "Graphics codes" and "GFX-101" in i["text"] for i in r["items"])
    quiet = ready.check(facts(gfx=["[GFX-001] card"]))
    assert any(i["title"] == "Graphics codes" and i["level"] == "ok" for i in quiet["items"])
    assert not any(i["title"] == "Graphics codes" for i in ready.check(facts())["items"])
