"""Online play, by B5nny. Our own engine signs in to the server by itself when the player pressed Play and has a player name (session).
With an older or another engine there is Play online: our engine a second time, as engines\\icehouse-online\\nhl24_new.exe, with its own user folder.
The launcher writes the three small files it needs; no password or key is ever written, and the only token is the player's own, for one session."""
import functools
import http.client
import ipaddress
import json
import os
import re
import shutil
import socket
import sys
import zipfile

from . import account, config, download, engines, pings, update

FOLDER = "icehouse-online"
EXE = "nhl24_new.exe"
KIT = ("server.json", "nhl24-online.xml", "config.default.json", "ca.crt")     # the server, the game patches, the settings to start with, the
                                    # certificate that the server's accounts are checked with (without it: no accounts)
PACKED = "icehouse-online.zip"      # in our own exe (packaging/zip_online.py): the KIT files. the last two may be missing
KEPT = "kept"                       # online\kept: a test launcher's own KIT, for the launcher that takes its place. download.py looks for this line
SERVER = {"server": "", "blaze_port": 10041, "web_port": 10080, "p2p_port": 3658}      # the address is never in the source, see _kit
NAME = re.compile(r"^[A-Za-z0-9_]{3,16}$")
ADDRESS = re.compile(r"^\d{1,3}(\.\d{1,3}){3}$")
NEWS, NEWS_MAX = "/icehouse/online", 4096      # on the web port: whether online play is open, a message for the players, and the mods it allows
LIVE = "/icehouse/matches"          # there too, when the news say "live": the matches that are played now
GAME = "/icehouse/game"             # there too: the launcher says which mod is in the game, so only players with the same files meet
SIGNED_IN = ("session_token", "refresh_token", "account_id", "session_expires", "refresh_expires")     # in icehouse_online.json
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


def _text(*path):
    try:
        with open(os.path.join(*path), encoding="utf-8-sig") as f:
            return f.read()
    except FileNotFoundError:
        return None


def _has_server(text):
    try:
        data = json.loads(text or "{}")
    except ValueError:
        return False
    return isinstance(data, dict) and bool(ADDRESS.match(str(data.get("server") or "")))


def _kit(root, name):
    """One of KIT: online\\<name> beside the launcher wins, then the one in our exe, then the one that a test launcher kept. None of them
    is in the source."""
    beside = _text(root, "online", name)
    if beside is not None:
        return beside
    path = packed()
    ours = _from_pack(path, name) if path else None
    if ours is None or name == "server.json" and not _has_server(ours):
        kept = _text(root, "online", KEPT, name)
        return ours if kept is None else kept
    return ours


def keep(root):
    """A launcher packed for testers leaves its KIT beside itself. A released launcher has no server in it: after an update it goes on
    with this one, so the address never has to be in a release."""
    path = packed()
    text = _from_pack(path, "server.json") if path else None
    if not _has_server(text) or not json.loads(text).get("test"):
        return
    folder = os.path.join(root, "online", KEPT)
    os.makedirs(folder, exist_ok=True)
    for name in KIT:
        ours = _from_pack(path, name)
        if ours is not None and ours != _text(folder, name):
            config.write_text(os.path.join(folder, name), ours)


def _server(root):
    try:
        data = json.loads(_kit(root, "server.json") or "{}")
    except (OSError, ValueError):
        data = {}
    return {**SERVER, **(data if isinstance(data, dict) else {})}


def local(root):
    """Whether the server is on this PC, so that nobody else plays on it. A name that has to be looked up is not."""
    try:
        return ipaddress.ip_address(str(_server(root)["server"])).is_loopback
    except ValueError:
        return False


def private(root):
    """A launcher of a tester ("test" in its server.json). It only takes a release that goes on with the server that keep() left."""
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


def news(root):
    """What the person who runs the server says: {"open": is online play open now, "text": their message}. None when the server does not
    say (an older one): then it counts as open. The answer comes from outside, so only what we know is taken from it."""
    data = _asked(root, "GET", NEWS)
    if data.get("icehouse_online") != 1 or not isinstance(data.get("open"), bool):
        return None
    said = {"open": data["open"], "text": _line(data.get("message"))}
    if isinstance(data.get("mods"), list):                 # an older server does not know about mods
        said["mods"] = [{"name": _line(m.get("name")), "version": _line(m.get("version")),
                         **({"gameplay": m["gameplay"].lower()} if isinstance(m.get("gameplay"), str) and re.fullmatch("[0-9a-fA-F]{64}", m["gameplay"]) else {})}
                        for m in data["mods"][:20] if isinstance(m, dict)]      # "gameplay": the gameplay file the server expects, when it says
    if data.get("crosscrease") is True:
        said["crosscrease"] = True
    if data.get("live") is True:                           # it has a list of the matches that are played now
        said["live"] = True
    if data.get("own_rosters") is True:                    # the game takes the server's roster, whatever the player's own one is
        said["own_rosters"] = True
    if data.get("roster_info") is True:                    # it has a page about the roster it gives every game (served.py)
        said["roster_info"] = True
    if relays := pings.sites(data.get("relays")):
        said["relays"] = relays
    if data.get("accounts") is True:
        said["accounts"] = {"needed": data.get("account_needed") is True}     # whether nobody plays without one
    return said


def _count(value, most):
    return value if type(value) is int and 0 <= value <= most else None


def live(root):
    """{"matches": [...], "counts": {...} or None}: the matches that are played on the server now, longest first, and its four numbers. None when
    it does not say. Score, period and clock are only there when the server knows them, and a side without a name is a player who does not
    want to be shown. A server without the numbers, or with the list switched off, leaves them out."""
    data = _asked(root, "GET", LIVE, most=32768)
    if data.get("icehouse_matches") != 1 or not isinstance(data.get("matches"), list):
        return None
    found = []
    for m in [m for m in data["matches"] if isinstance(m, dict)][:50]:
        one = {k: _line(m.get(k))[:24] for k in ("home", "away", "home_team", "away_team", "mode", "period", "clock")}
        one["game"] = "NHL 24"
        score = _count(m.get("home_score"), 99), _count(m.get("away_score"), 99)
        found.append({**one, "score": None if None in score else list(score), "seconds": _count(m.get("seconds"), 86400) or 0})
    says = data.get("counts") if isinstance(data.get("counts"), dict) else {}
    counts = {k: _count(says.get(k), 10 ** 9) for k in ("online", "players", "games", "goals")}
    return {"matches": sorted(found, key=lambda m: -m["seconds"]), "counts": None if None in counts.values() else counts}


def tell(root, mod, hide=None, ms=None):
    """Say which mod is in the game that starts now: None, or {"name", "version", "gameplay"}. The game itself can't: its roster value is
    the server's own, and a mod's gameplay values are patches of the running game. None when the server takes it, else why not.
    ms: how far this PC is from the server and its relays (pings.py)."""
    data = _asked(root, "POST", GAME, {"icehouse_game": 1, "name": status(root)["name"], "mod": mod, **({} if hide is None else {"hide_name": hide}), **({"pings": ms} if ms else {})})
    if data.get("icehouse_game") == 1 and data.get("ok") is True:
        return None
    return _line(data.get("message")) or "the server did not take the list of your game files"


def _asked(root, method, path, says=None, most=NEWS_MAX):
    """The server's answer to the launcher, a dict; empty when there is none that makes sense."""
    try:
        data = json.loads(_body(root, method, path, says, most) or b"{}")
    except (ValueError, RecursionError):
        return {}
    return data if isinstance(data, dict) else {}


def _body(root, method, path, says=None, most=NEWS_MAX):
    """The bytes of the server's answer, None when there is none or it is longer than `most`."""
    server = _server(root)
    if not ADDRESS.match(str(server["server"])):
        return None
    link = http.client.HTTPConnection(server["server"], int(server["web_port"]), timeout=WAIT_S)
    try:
        link.request(method, path, None if says is None else json.dumps(says).encode(),
                     {"Accept": "application/json", **({} if says is None else {"Content-Type": "application/json"})})
        answer = link.getresponse()
        body = answer.read(most + 1)
        return body if answer.status == 200 and len(body) <= most else None
    except (OSError, ValueError, http.client.HTTPException):
        return None
    finally:
        link.close()


def _line(text):
    return " ".join("".join(c if c.isprintable() else " " for c in text).split())[:200] if isinstance(text, str) else ""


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
    mine = account.load(root, str(_server(root)["server"]))
    name = mine["username"] if mine else config.load(root).get("online_name") or _read(_user(root), "icehouse_online.json").get("username")
    return {"installed": available(root), "name": name if mine or isinstance(name, str) and NAME.match(name) else "",
            "server": str(_server(root)["server"]), "account": bool(mine)}


def set_name(root, name):
    name = (name or "").strip()
    if not NAME.match(name):
        raise ValueError("Use 3 to 16 letters, digits or _. Every player needs a different name.")
    config.update(root, online_name=name)


def ca(root):
    return _kit(root, "ca.crt")


def _sign_in(user, st, server, who=None):
    """icehouse_online.json: the engine reads it when it starts, and the game then signs in by itself, as `who`
    (account.fresh) or with only the name."""
    mine = os.path.join(user, "icehouse_online.json")
    saved = _read(mine)
    if saved.get("server") != st["server"] and (saved.get("session_token") or saved.get("refresh_token")):                # the sign-in of one server never goes to another
        saved = {k: v for k, v in saved.items() if k not in SIGNED_IN}
    if who or "session_expires" in saved:                  # an account's token from an earlier start is never used again
        saved = {k: v for k, v in saved.items() if k not in SIGNED_IN}
    if who:
        saved.update(session_token=who["session_token"], account_id=who["psn_account_id"], session_expires=who["session_expires"])
    config.write_json(mine, {"blaze_secure": 0, "blaze_hostname": "", "connect_on_demand": False, "account_id": 0, "session_token": "",
                             **saved, "enabled": True, "server": st["server"], "blaze_port": int(server["blaze_port"]),
                             "web_port": int(server["web_port"]), "username": st["name"]})


def signed_out(root):
    """No token stays behind in the engines' files."""
    for user in (engines.user_dir(engines.chosen(root)), _user(root)):
        path = os.path.join(user, "icehouse_online.json")
        saved = _read(path)
        if any(saved.get(k) for k in SIGNED_IN):
            config.write_json(path, {k: v for k, v in saved.items() if k not in SIGNED_IN})


def one_play(root, engine):
    """This engine plays online itself, so Play is all there is to press. Only the main one: another engine's version is not known."""
    return bool(engine["kind"] == engines.MAIN and not engine["own"] and engine["installed"]
                and update.number(engine["version"]) >= SINCE and ADDRESS.match(str(_server(root)["server"])) and _kit(root, "nhl24-online.xml"))


def session(root, engine, who=None):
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
    _sign_in(user, status(root), server, who)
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


def _first_users():
    """What the engine itself writes to users.json on its first start (user_manager.cpp, CreateDefaultUsers)."""
    return {"Users": {"commit_hash": "", "user": [
        {"np_age": 30, "np_country": "us", "np_date_of_birth": "1994-01-01", "np_language": "en", "player_index": i, "shadnet_email": "", "shadnet_enabled": False,
         "shadnet_npid": "", "shadnet_password": "", "shadnet_token": "", "user_color": i, "user_id": 999 + i, "user_name": "shadPS4" + (f"-{i}" if i > 1 else "")}
        for i in (1, 2, 3, 4)]}}


def profile(root, engine):
    """The saved player name is the name of the engine's first player too, so the game shows it offline as well. The saves belong to
    the player's number, 1000, and stay where they are. A name that the player gave the engine elsewhere is kept. Before the
    engine's first start there is no file yet: then it gets the one that the engine would make."""
    name, path = status(root)["name"], os.path.join(engines.user_dir(engine), "users.json")
    if engine["kind"] != engines.MAIN or engine["own"] or not name:
        return
    data = _read(path) if os.path.exists(path) else _first_users()
    users = data.get("Users", {}).get("user") if isinstance(data.get("Users"), dict) else None
    first = next((u for u in users if isinstance(u, dict) and u.get("user_id") == 1000), None) if isinstance(users, list) else None
    if not first or first.get("user_name") not in ("shadPS4", name, config.load(root).get("profile_name")):
        return
    if first["user_name"] != name:
        first["user_name"] = name
        config.write_json(path, data)
    if config.load(root).get("profile_name") != name:
        config.update(root, profile_name=name)


def prepare(root):
    """Write icehouse_online.json, user\\patches\\nhl24.xml and the three settings the online engine needs."""
    install(root)
    st = status(root)
    if not st["installed"]:
        raise ValueError("The online engine is not installed (engines\\icehouse-online\\nhl24_new.exe).")
    if not st["name"]:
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
