"""Center Ice packages online: which one is the newest, and getting it.

A small list (mods/latest.json in our repository, made by packaging/list_mod.py) says which package is the newest and has the SHA-256
of every piece of it. The package itself is one file on our own server. Its address comes with the launcher (address):
without one there is nothing online. A download goes on after a break, and every piece is checked as soon as it is there, against the
list that came from GitHub."""
import hashlib
import http.client
import json
import os
import re
import sys
import urllib.error
import urllib.parse

from . import download
from .download import Cancelled
from .install import Problem

LIST = "https://raw.githubusercontent.com/MatusRiedl/nhl24-pc-icehouse/main/mods/latest.json"
FORMAT = 2
MAX_LIST = 4 * 1024 * 1024
FULL_S = 20                                 # how long to wait when the server has no room for one more download
TRIES, WAIT_S = 30, 10                      # how often a broken connection is tried again without getting anywhere
READ = 1024 * 1024


def address(root):
    """Where the packages are: mods\\server.txt beside the launcher wins, else the one in our exe. It is not in the source."""
    for path in (os.path.join(root, "mods", "server.txt"), os.path.join(getattr(sys, "_MEIPASS", ""), "mods-server.txt")):
        try:
            with open(path, encoding="utf-8-sig") as f:
                if re.fullmatch(r"https?://\S+", text := f.read().strip()):
                    return text
        except OSError:
            continue
    return None


def number(version):
    """"2026.12.22" -> (2026, 12, 22)."""
    return tuple(int(n) for n in re.findall(r"\d+", str(version))[:6])


def _package(data, address):
    """The list -> {name, version, size, need, files, notes, url, piece, pieces: [sha256]}. ValueError when it makes no sense."""
    if data.get("format") != FORMAT:
        raise ValueError("newer kind")
    size, piece, pieces, name = data["size"], data["piece"], [p.lower() for p in data["pieces"]], data["file"]
    good = all(isinstance(n, int) and n > 0 for n in (size, piece)) and all(re.fullmatch(r"[0-9a-f]{64}", p) for p in pieces)
    if not good or len(pieces) != -(-size // piece) or not number(data["version"]) or not re.fullmatch(r"[\w-][\w.-]*", name):
        raise ValueError("wrong list")
    return {"name": str(data["name"]), "version": str(data["version"]), "size": size, "need": int(data.get("need") or 0),
            "files": int(data.get("files") or 0), "notes": str(data.get("notes") or ""),
            "requires": str(data.get("requires") or "CUSA37933"),      # the lists so far don't say it: every package was made from the US edition
            "piece": piece, "pieces": pieces,
            "url": address.rstrip("/") + "/" + urllib.parse.quote(name)}


def newest(address):
    """The newest package that is online, or None. Raises when there is no connection."""
    if not address:
        return None
    try:
        with download.open_url(os.environ.get("ICEHOUSE_MOD_LIST") or LIST) as f:
            return _package(json.loads(f.read(MAX_LIST).decode("utf-8")), address)
    except urllib.error.HTTPError as e:
        if e.code != 404:
            raise
    except (ValueError, KeyError, TypeError, AttributeError):
        pass
    return None


def newer(package, now):
    """This package is an update of the one in the game."""
    return bool(package and now and package["name"] == now["name"] and number(package["version"]) > number(now["version"]))


def file_name(package):
    return re.sub(r"[^\w .-]", "_", f"{package['name']} {package['version']}").strip(" .") + ".cimspkg"


def waiting(folder, package):
    """How much of the package is here from an earlier download."""
    path = os.path.join(folder, file_name(package))
    return next((os.path.getsize(p) for p in (path, path + ".part") if os.path.isfile(p)), 0)


def fetch(folder, package, say, stop):
    """Get the package into this folder; returns its path. What is there of it already is checked and kept."""
    os.makedirs(folder, exist_ok=True)
    final = os.path.join(folder, file_name(package))
    if os.path.isfile(final) and os.path.getsize(final) == package["size"]:
        return final
    with open(final + ".part", "a+b"):
        pass
    with open(final + ".part", "r+b") as f:
        at = _checked(f, package, say, stop)
        left, damaged = TRIES, None
        while at < package["size"]:
            before = at
            try:
                at = _stream(f, package, at, say, stop)
            except Problem:
                at = f.seek(0, os.SEEK_END)                # it ends before the damage
                if damaged == at:
                    raise
                damaged = at
            except (urllib.error.URLError, ConnectionError, TimeoutError, http.client.HTTPException) as e:
                if isinstance(e, urllib.error.HTTPError) and e.code < 500 and e.code != 429:
                    raise
                if isinstance(e, urllib.error.HTTPError) and e.code in (429, 503):       # full: it takes only so many at a time
                    say(at, package["size"], True)
                    if stop.wait(FULL_S):
                        raise Cancelled from None
                    continue
                at = f.seek(0, os.SEEK_END)                # all of it came from this connection or was checked before
                left = TRIES if at > before else left - 1
                if left <= 0:
                    raise ConnectionError from None
                if stop.wait(WAIT_S):
                    raise Cancelled from None
    os.replace(final + ".part", final)
    return final


def _checked(f, package, say, stop):
    """Cut the file where it stops being right: whole pieces that match stay, and what is there of the next one. Returns its size."""
    size, piece, at = package["size"], package["piece"], 0
    here = f.truncate(min(f.seek(0, os.SEEK_END), size))
    while at < here:
        n = min(piece, size - at)
        if here - at < n:                                  # checked when the rest of it is there
            return here
        h, left = hashlib.sha256(), n
        f.seek(at)
        while left:
            if stop.is_set():
                raise Cancelled
            data = f.read(min(READ, left))
            h.update(data)
            left -= len(data)
        if h.hexdigest() != package["pieces"][at // piece]:
            return f.truncate(at)
        at += n
        say(at, size)
    return at


def _stream(f, package, at, say, stop):
    """One connection, from byte `at` on, to the end or until it breaks. A piece that is wrong is a Problem; the file then ends before it."""
    size, piece = package["size"], package["piece"]
    h = hashlib.sha256()
    f.seek(at - at % piece)
    left = at % piece
    while left:
        data = f.read(min(READ, left))
        h.update(data)
        left -= len(data)
    with download.open_url(package["url"], at) as r:
        if at and r.status != 206:
            raise Problem("The server can't go on with a download that stopped. Try again later.")
        while at < size:
            if stop.is_set():
                f.flush()
                raise Cancelled
            end = min(at - at % piece + piece, size)
            data = r.read(min(READ, end - at))
            if not data:
                raise ConnectionError
            f.write(data)
            f.flush()
            h.update(data)
            at += len(data)
            if at == end:
                if h.hexdigest() != package["pieces"][(at - 1) // piece]:
                    f.truncate((at - 1) // piece * piece)
                    raise Problem("The mod package was damaged on its way twice. Try again later.")
                h = hashlib.sha256()
            say(at, size)
    return at


def tidy(folder, keep=None):
    """Packages that were downloaded for an install are gone once it is done: they are as large as half the game."""
    try:
        names = os.listdir(folder)
    except OSError:
        return
    for name in names:
        if name.endswith((".cimspkg", ".cimspkg.part")) and name.removesuffix(".part") != keep:
            try:
                os.remove(os.path.join(folder, name))
            except OSError:
                pass
