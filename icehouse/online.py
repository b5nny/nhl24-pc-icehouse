"""Online play, by B5nny. Our own engine signs in to the server by itself when the player pressed Play and has a player name (session).
With an older or another engine there is Play online: our engine a second time, as engines\\icehouse-online\\nhl24_new.exe, with its own user folder.
The launcher writes the three small files it needs; no password, token or key is ever written."""
import functools
import json
import os
import re
import shutil
import socket
import sys
import zipfile

from . import config, download, engines, update

FOLDER = "icehouse-online"
EXE = "nhl24_new.exe"
KIT = ("server.json", "nhl24-online.xml", "config.default.json")     # the server, the game patches, the settings to start with
PACKED = "icehouse-online.zip"      # in our own exe (packaging/zip_online.py): the KIT files. config.default.json may be missing
SERVER = {"server": "", "blaze_port": 10041, "web_port": 10080, "p2p_port": 3658}      # the address is never in the source, see _kit
NAME = re.compile(r"^[A-Za-z0-9_]{3,16}$")
ADDRESS = re.compile(r"^\d{1,3}(\.\d{1,3}){3}$")
WAIT_S = 4                          # for the server's answer
SINCE = (0, 9, 5, 3)                # the first nhl24pc of ours that can play online itself
NEEDS = (("General", "extra_dmem_in_mbytes", 3500), ("Network", "connected_to_network", True), ("Network", "shad_net_enabled", True))


def exe(root):
    return os.path.join(root, "engines", FOLDER, EXE)


def engine(root):
    """The online engine as engines.py lists it; None when its exe is not there. It is added to the list (not chosen)."""
    path = exe(root)
    if not os.path.isfile(path):
        return None
    known = [e for e in config.load(root).get("engines") or [] if isinstance(e, dict)]
    if not any(os.path.normcase(e.get("exe") or "") == os.path.normcase(path) for e in known):
        config.update(root, engines=known + [{"kind": "icehouse", "exe": path}])
    return next(e for e in engines.listing(root) if os.path.normcase(e["exe"]) == os.path.normcase(path))


def _read(*path):
    try:
        data = config.read_json(os.path.join(*path))
    except (OSError, ValueError):
        return {}
    return data if isinstance(data, dict) else {}


def _user(root):
    return os.path.join(os.path.dirname(exe(root)), "user")


@functools.lru_cache(maxsize=8)
def _from_pack(path, name):
    with zipfile.ZipFile(path) as z:
        return z.read(name).decode("utf-8-sig") if name in z.namelist() else None


def _kit(root, name):
    """One of KIT: online\\<name> beside the launcher wins, else the one in our exe. None of them is in the source."""
    try:
        with open(os.path.join(root, "online", name), encoding="utf-8-sig") as f:
            return f.read()
    except FileNotFoundError:
        path = packed()
        return _from_pack(path, name) if path else None


def _server(root):
    try:
        data = json.loads(_kit(root, "server.json") or "{}")
    except (OSError, ValueError):
        data = {}
    return {**SERVER, **(data if isinstance(data, dict) else {})}


def private(root):
    """A launcher packed for testers ("test" in its server.json). The released one would take its server away, so it is not offered."""
    return bool(_server(root).get("test"))


def reach(root):
    """Whether the server answers on both of its ports. Nothing is sent. None without an address."""
    server = _server(root)
    if not ADDRESS.match(str(server["server"])):
        return None
    try:
        for port in ("blaze_port", "web_port"):
            socket.create_connection((server["server"], int(server[port])), timeout=WAIT_S).close()
    except (OSError, ValueError, OverflowError):
        return False
    return True


def packed():
    path = os.path.join(getattr(sys, "_MEIPASS", ""), PACKED)
    return path if getattr(sys, "_MEIPASS", None) and os.path.isfile(path) else None


def available(root):
    """The engine is there, or this launcher can put it there: it needs both the engine and the online game patches."""
    return os.path.isfile(exe(root)) or bool(download.packed_engine() and _kit(root, "nhl24-online.xml"))


def install(root, packed_engine=None):
    """Our engine once more, for online play. It is put in when it is missing, and replaced only when the one there came from an
    earlier launcher: an engine that the player put there stays. Its user folder keeps what it has."""
    path, version = packed_engine or download.packed_engine() or (None, None)
    if not path:
        return
    prefs, there, folder = config.load(root), os.path.isfile(exe(root)), os.path.dirname(exe(root))
    # online_engine without online_version: from the first online test launcher, whose engine is older than any of ours
    if there and (not prefs.get("online_engine") or prefs.get("online_version") == version
                  or download.sha256(exe(root)) != prefs["online_engine"]):
        return
    part = folder + ".new"
    shutil.rmtree(part, ignore_errors=True)
    try:
        with zipfile.ZipFile(path) as z:
            files = [(info, EXE if rel.lower() == "nhl24.exe" else rel) for info, rel in engines.members(z)
                     if not rel.lower().startswith("user/patches/")]                        # prepare() writes the online ones
            for info, rel in files:
                target = os.path.join(part, *rel.split("/"))
                os.makedirs(os.path.dirname(target), exist_ok=True)
                with z.open(info) as src, open(target, "wb") as dst:
                    shutil.copyfileobj(src, dst, 1024 * 1024)
        new = download.sha256(os.path.join(part, EXE))
        for _, rel in sorted(files, key=lambda f: f[1] == EXE):                 # the exe last: until then the old one counts
            target = os.path.join(folder, *rel.split("/"))
            if rel.lower().startswith("user/") and os.path.exists(target):
                continue
            os.makedirs(os.path.dirname(target), exist_ok=True)
            os.replace(os.path.join(part, *rel.split("/")), target)
            if rel == "user/config.json":
                first = _kit(root, "config.default.json")
                if first:
                    config.write_text(target, first)
                for name, value in config.FIRST:
                    config.write_engine(target, name, value)
    finally:
        shutil.rmtree(part, ignore_errors=True)
    config.update(root, online_engine=new, online_version=version)


def status(root):
    """The name also comes from a set-up made earlier with Play Online.bat, so nobody is asked twice."""
    name = config.load(root).get("online_name") or _read(_user(root), "icehouse_online.json").get("username")
    return {"installed": available(root), "name": name if isinstance(name, str) and NAME.match(name) else "",
            "server": str(_server(root)["server"])}


def set_name(root, name):
    name = (name or "").strip()
    if not NAME.match(name):
        raise ValueError("Use 3 to 16 letters, digits or _. Every player needs a different name.")
    config.update(root, online_name=name)


def _sign_in(user, st, server):
    """icehouse_online.json: the engine reads it when it starts, and the game then signs in by itself."""
    mine = os.path.join(user, "icehouse_online.json")
    config.write_json(mine, {"blaze_secure": 0, "blaze_hostname": "", "connect_on_demand": False, "account_id": 0, "session_token": "",
                             **_read(mine), "enabled": True, "server": st["server"], "blaze_port": int(server["blaze_port"]),
                             "web_port": int(server["web_port"]), "username": st["name"]})


def one_play(root, engine):
    """This engine plays online itself, so Play is all there is to press. Only the main one: another engine's version is not known."""
    return bool(engine["kind"] == engines.MAIN and not engine["own"] and engine["installed"]
                and update.number(engine["version"]) >= SINCE and ADDRESS.match(str(_server(root)["server"])) and _kit(root, "nhl24-online.xml"))


def session(root, engine):
    """Make the player's own engine sign in this time. The game patches it needs come back, for --patch: its own patch file stays."""
    user, server = engines.user_dir(engine), _server(root)
    path, patch = os.path.join(user, "config.json"), os.path.join(user, "nhl24-online.xml")
    back(root)
    data = _read(path)
    if os.path.isfile(path) and not data:
        raise ValueError("The engine's config.json can't be read.")
    before = []
    for section, key, value in (*NEEDS, ("Network", "p2p_port", int(server["p2p_port"]))):
        part = data[section] if isinstance(data.get(section), dict) else data.setdefault(section, {})
        if part.get(key) != value:
            before.append([section, key, part.get(key), value])
            part[key] = value
    config.write_text(patch, _kit(root, "nhl24-online.xml"))
    config.update(root, online_before={"file": path, "values": before} if before else None)       # first: nothing is lost if we stop here
    if before:
        config.write_json(path, data)
    _sign_in(user, status(root), server)
    return patch


def back(root):
    """Put back the settings that session() changed, unless the player changed them since."""
    was = config.load(root).get("online_before")
    if not isinstance(was, dict):
        return
    data = _read(was["file"])
    for section, key, old, new in was["values"]:
        part = data.get(section)
        if isinstance(part, dict) and part.get(key) == new:
            if old is None:
                del part[key]
            else:
                part[key] = old
    if data:
        config.write_json(was["file"], data)
    config.update(root, online_before=None)


def offline(root, engine):
    """The player's own engine does not sign in this time."""
    back(root)
    mine = os.path.join(engines.user_dir(engine), "icehouse_online.json")
    if engine["kind"] == engines.MAIN and not engine["own"] and _read(mine).get("enabled"):
        config.write_json(mine, {**_read(mine), "enabled": False})


def prepare(root):
    """Write icehouse_online.json, user\\patches\\nhl24.xml and the three settings the online engine needs."""
    install(root)
    st = status(root)
    if not st["installed"]:
        raise ValueError("The online engine is not installed (engines\\icehouse-online\\nhl24_new.exe).")
    if not NAME.match(st["name"]):
        raise ValueError("Choose your online player name first.")
    if not ADDRESS.match(st["server"]):
        raise ValueError("This launcher has no server for online play yet.")
    patch, first = _kit(root, "nhl24-online.xml"), _kit(root, "config.default.json")
    if not patch:
        raise ValueError("The online engine's patch file is missing (online\\nhl24-online.xml beside the launcher).")
    user, server = _user(root), _server(root)
    os.makedirs(os.path.join(user, "patches"), exist_ok=True)
    _sign_in(user, st, server)
    config.write_text(os.path.join(user, "patches", "nhl24.xml"), patch)
    settings = os.path.join(user, "config.json")
    if not os.path.isfile(settings):
        config.write_text(settings, first or "{}\n")
        for name, value in config.FIRST:
            config.write_engine(settings, name, value)
    data = config.read_json(settings)
    for section, key, value in (*NEEDS, ("Network", "p2p_port", int(server["p2p_port"]))):
        data.setdefault(section, {})[key] = value
    config.write_json(settings, data)
    return engine(root)
