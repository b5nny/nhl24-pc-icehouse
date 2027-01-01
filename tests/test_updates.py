import hashlib
import json
import os
import re
import shutil
import sys
import zipfile

import pytest

from conftest import wait
from icehouse import api, download, engines, guard, report, roster, update
from test_play import engine_at, put_save


def own_release(server, files, tag="v9.0.0"):
    """Our own release on the test server: {file name: bytes}."""
    base = os.environ["ICEHOUSE_OWN_RELEASES"].rsplit("/", 1)[0] + "/"
    assets = []
    for name, data in files.items():
        (server / name).write_bytes(data)
        assets.append({"name": name, "browser_download_url": base + name, "size": len(data),
                       "digest": "sha256:" + hashlib.sha256(data).hexdigest()})
    (server / "own.json").write_text(json.dumps({"tag_name": tag, "assets": assets}))


def test_only_the_engine_in_the_exe_is_used(launcher, server, root, engine_zip, tmp_path, monkeypatch):
    """The set-up takes our engine out of the exe, even offline. A newer one of HajDEO's is neither offered nor downloaded, and
    our release has nothing but the launcher."""
    own_release(server, {"NHL-24-Icehouse.exe": b"MZ"})
    assert download.ours()["version"] == "9.0.0" and download.latest()["name"] == "NHL24-PC-v0.9.5.zip"
    inside = tmp_path / "exe"
    inside.mkdir()
    shutil.copy(engine_zip, inside / "NHL24-PC-v0.9.4-icehouse.zip")
    monkeypatch.setattr(sys, "_MEIPASS", str(inside), raising=False)
    online = os.environ["ICEHOUSE_RELEASES"]
    monkeypatch.setenv("ICEHOUSE_RELEASES", "http://127.0.0.1:9/no")
    monkeypatch.setenv("ICEHOUSE_OWN_RELEASES", "http://127.0.0.1:9/no")
    assert launcher.get_engine() == {}
    wait(lambda: not launcher.state()["job"])
    s = launcher.state()
    assert s["problem"] is None and s["main_version"] == "0.9.4" and os.listdir(inside) == ["NHL24-PC-v0.9.4-icehouse.zip"]
    monkeypatch.setenv("ICEHOUSE_RELEASES", online)
    monkeypatch.setenv("ICEHOUSE_OWN_RELEASES", online.replace("latest", "own"))
    assert launcher.check_engine() == {}
    s = launcher.state()
    assert s["newest"] == "0.9.4" and not s["engine_update"] and launcher.get_engine() == {}
    wait(lambda: not launcher.state()["job"])
    assert launcher.state()["main_version"] == "0.9.4"


def test_a_newer_engine_in_the_exe_is_offered(ready, root, engine_zip, tmp_path, monkeypatch):
    assert not ready.state()["engine_update"]
    inside = tmp_path / "exe"
    inside.mkdir()
    shutil.copy(engine_zip, inside / "NHL24-PC-v0.9.5.2-icehouse.zip")
    monkeypatch.setattr(sys, "_MEIPASS", str(inside), raising=False)
    s = ready.state()
    assert s["engine_update"] and s["newest"] == "0.9.5.2"
    monkeypatch.setenv("ICEHOUSE_RELEASES", "http://127.0.0.1:9/no")                     # needs no download
    assert ready.get_engine() == {}
    wait(lambda: not ready.state()["job"])
    s = ready.state()
    assert s["main_version"] == "0.9.5.2" and not s["engine_update"] and s["problem"] is None


def test_a_newer_engine_goes_in_on_start(ready, root, engine_zip, tmp_path, monkeypatch):
    inside = tmp_path / "exe"
    inside.mkdir()
    shutil.copy(engine_zip, inside / "NHL24-PC-v0.9.5.2-icehouse.zip")
    before = ready.state()["main_version"]
    monkeypatch.setattr(sys, "_MEIPASS", str(inside), raising=False)
    with monkeypatch.context() as m:
        m.setattr(ready, "_running", lambda: True)
        ready._renew_engine()                                   # not under a running game
        assert not ready._job and ready.state()["main_version"] == before != "0.9.5.2"
    ready._renew_engine()
    wait(lambda: not ready.state()["job"])
    s = ready.state()
    assert s["main_version"] == "0.9.5.2" and not s["engine_update"] and s["problem"] is None
    ready._renew_engine()                                       # nothing left to do
    assert not ready._job


def test_links_open_only_our_pages(launcher, monkeypatch):
    opened = []
    monkeypatch.setattr(api.webbrowser, "open", opened.append)
    web = os.path.join(os.path.dirname(api.__file__), "web")
    page, app = (open(os.path.join(web, name), encoding="utf-8").read() for name in ("index.html", "app.js"))
    with open(os.path.join(web, "friends.js"), encoding="utf-8") as f, open(os.path.join(web, "account.js"), encoding="utf-8") as g:
        page += f.read() + g.read()
    about = re.findall(r"\['(\w+)', '[\w.]+(?:/\w+)?', '[\w ]+ ?[\w]*'\]", app.split("const discords")[1].split("\n")[0])
    assert sorted({*re.findall(r'data-link="(\w+)"', page + app), *about}) == sorted(api.LINKS)
    assert all(launcher.open_link(n) == {} for n in api.LINKS) and opened == list(api.LINKS.values())
    assert "error" in launcher.open_link("https://example.com") and len(opened) == len(api.LINKS)


def test_the_launcher_updates_itself(launcher, server, tmp_path, monkeypatch):
    own_release(server, {"NHL-24-Icehouse.exe": b"MZ new"})
    assert launcher.check_engine() == {} and launcher.state()["own_update"] is None           # from source: never
    exe = tmp_path / "app" / "NHL 24 Icehouse.exe"
    exe.parent.mkdir()
    exe.write_text("old")
    started = []
    monkeypatch.setattr(update, "packed", lambda: True)
    monkeypatch.setattr(update, "me", lambda: str(exe))
    monkeypatch.setattr(update.swap, "__defaults__", (lambda *a: started.append(a),))
    assert launcher.state()["own_update"] == "9.0.0" and launcher.update_launcher() == {}
    wait(lambda: started)
    wait(lambda: not launcher.state()["job"])
    assert exe.read_text() == "MZ new" and (exe.parent / update.OLD).read_text() == "old" and launcher._closed.is_set()
    update.tidy(str(exe.parent), 0)
    assert os.listdir(exe.parent) == ["NHL 24 Icehouse.exe"]
    (tmp_path / "page.html").write_text("<html>")
    with pytest.raises(ValueError):
        update.beside(str(tmp_path / "page.html"), str(exe.parent))


def test_an_update_that_cannot_start_puts_the_old_one_back(tmp_path):
    exe, new = tmp_path / "NHL 24 Icehouse.exe", tmp_path / update.NEW
    exe.write_text("old")
    new.write_text("new")

    def no(*a):
        raise PermissionError(13, "blocked")
    with pytest.raises(OSError):
        update.swap(str(exe), str(new), no)
    assert exe.read_text() == "old"
    assert update.number("0.10.0") > update.number("v0.9.9") and update.number("x") == ()


def test_saves_go_along_to_another_engine(ready, root, fake_exe, tmp_path):
    main = engines.user_dir(engines.chosen(root))
    put_save(main, "mine")
    ice = engine_at(str(tmp_path / "ice"), fake_exe, "nhl24_new.exe")
    engines.add(root, ice)
    ready.pick_engine("nhl24pc")
    offer = ready.pick_engine(ice)["copy"]
    assert [x["id"] for x in offer] == ["nhl24pc"] and ready.state()["copy_from"] == offer
    user = os.path.dirname(ice) + "\\user"
    theirs = put_save(user, "theirs").replace("1000", "1")          # this engine calls its player 1
    shutil.move(os.path.join(user, "home", "1000"), os.path.join(user, "home", "1"))
    assert ready.copy_saves("nhl24pc") == {}
    assert open(theirs).read() == "mine" and os.listdir(os.path.join(user, "home")) == ["1"]
    assert open(os.path.join(main, "home", "1000", "savedata", "CUSA37933", "slot", "data")).read() == "mine"
    undo = next(n for n in ready.state()["backups"] if "before copy" in n)
    assert ready.restore(undo) == {} and open(theirs).read() == "theirs"
    assert "error" in ready.copy_saves("nope") and "error" in ready.copy_saves(ice)


def test_the_report_names_nobody(ready, root, monkeypatch, tmp_path):
    monkeypatch.setenv("USERNAME", "Robin Example")
    monkeypatch.setenv("COMPUTERNAME", "ROBINS-PC")
    users = "Users"
    os.makedirs(os.path.join(root, "logs"), exist_ok=True)
    with open(os.path.join(root, "logs", "last-run.log"), "w", encoding="utf-8") as f:
        f.write(f"open {root}\\game\\eboot.bin on ROBINS-PC\n{root}/engines/x\nC:\\{users}\\Robin Example\\AppData\\x\n"
                f"C:\\\\{users}\\\\someone\\\\y\nrobin example")
    name = ready.make_report()["name"]
    with zipfile.ZipFile(os.path.join(root, "logs", name)) as z:
        texts = {n: z.read(n).decode() for n in z.namelist()}
    assert name.startswith("player-20") and name.endswith("-report.zip")
    assert set(texts) == {"report.txt", "last-run.log"} and '"kind": "nhl24pc"' in texts["report.txt"]
    for text in texts.values():
        for private in ("Robin", "robin", "ROBINS", "someone", str(tmp_path), "my pkgs"):
            assert private not in text
    assert "<game folder>\\eboot.bin" in texts["last-run.log"]
    assert report.scrub("nothing here", {}) == "nothing here"


def test_the_packed_helper_is_unpacked_once(root, tmp_path, monkeypatch):
    with zipfile.ZipFile(tmp_path / "helper.zip", "w") as z:
        z.writestr(roster.EXE, "exe")
    (tmp_path / "helper.zip.sha256").write_text("abcdef0123456789")
    old = os.path.join(root, "roster-tools", "program-old")
    os.makedirs(old)
    monkeypatch.delenv("ICEHOUSE_HELPER", raising=False)
    monkeypatch.setattr(sys, "frozen", True, raising=False)
    monkeypatch.setattr(sys, "_MEIPASS", str(tmp_path), raising=False)
    monkeypatch.setattr(roster, "home", lambda: root)
    assert roster.there() and not os.path.exists(roster.exe())
    roster.unpack()
    assert open(roster.exe()).read() == "exe" and "program-abcdef012345" in roster.exe() and not os.path.exists(old)


def test_a_blank_window_starts_again_once(launcher, monkeypatch):
    assert guard.gone(61, False, 0) and not guard.gone(59, False, 9) and guard.gone(9, True, 3) and not guard.gone(999, True, 2)
    monkeypatch.setattr(guard.launch, "processes", lambda: [("rtss.exe", 1)])
    monkeypatch.setenv(guard.SWITCHES, "")
    assert guard.prepare() is False and os.environ[guard.SWITCHES] == "--in-process-gpu"
    started, said = [], []
    monkeypatch.setattr(guard.update, "start_again", lambda *a, **k: started.append(k))
    guard.Guard(launcher, False, said.append).act()
    assert started == [{guard.TRY: "1"}] and not said and launcher._closed.is_set()
    guard.Guard(launcher, True, said.append).act()
    assert len(started) == 1 and "did not draw" in said[0]


def test_nothing_starts_again_while_something_would_be_lost(launcher, monkeypatch):
    assert launcher._idle()
    monkeypatch.setattr(launcher, "_running", lambda: True)
    assert not launcher._idle() and isinstance(launcher, api.Api)
