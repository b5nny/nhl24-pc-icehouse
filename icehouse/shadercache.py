"""The engine's shader and pipeline cache: what is in it, why it was reset, clear and rebuild, prepare before Play.

The engine keeps one cache folder per game and picture mode in its own user\\cache (CUSA37933 for the US game, CUSA37934 for
the EU one, "-motion" added when the motion-input capture is on). Each pipeline is a .key file, each shader a .meta and a
.spv file, and profile.bin says which graphics card and driver features the cache was made for. The engine reads all of
it at every start (log line "Preloaded N pipelines") and throws it away when profile.bin differs. Nothing in here is
game data we ship: the launcher only counts, moves and deletes the player's own files.
"""
import os
import re
import shutil
import time

BACKUP = ".old"                      # CUSA37933 -> CUSA37933.old while a rebuilt cache has not proved itself yet
KINDS = {".key": "pipelines", ".spv": "shaders"}
SERIALS = {"CUSA37933": "US", "CUSA37934": "EU"}


def cache_dir(user):
    return os.path.join(user, "cache")


def _stats(path):
    """Counts and bytes of one cache folder."""
    out = {"pipelines": 0, "shaders": 0, "bytes": 0, "newest": 0, "profile": False}
    with os.scandir(path) as it:
        for f in it:
            if not f.is_file():
                continue
            st = f.stat()
            out["bytes"] += st.st_size
            out["newest"] = max(out["newest"], int(st.st_mtime))
            ext = os.path.splitext(f.name)[1].lower()
            if ext in KINDS:
                out[KINDS[ext]] += 1
            elif f.name.lower() == "profile.bin":
                out["profile"] = True
    return out


def _one(path, name):
    serial = name.split("-")[0].split(".")[0]
    isdir = os.path.isdir(path)
    out = {"name": name, "serial": serial, "region": SERIALS.get(serial, ""), "motion": "-motion" in name,
           "zip": not isdir, "backup": name.endswith(BACKUP) or name.endswith(BACKUP + ".zip")}
    if isdir:
        out.update(_stats(path))
    else:                             # the engine can keep the cache in one zip instead (pipeline_cache_archived)
        st = os.stat(path)
        out.update({"pipelines": 0, "shaders": 0, "bytes": st.st_size, "newest": int(st.st_mtime), "profile": True})
    return out


def scan(user):
    """Every cache the engine has made, the ones in use first. [] when there is none."""
    root = cache_dir(user)
    if not os.path.isdir(root):
        return []
    found = []
    for name in sorted(os.listdir(root)):
        path = os.path.join(root, name)
        if name.upper().startswith("CUSA") and (os.path.isdir(path) or name.lower().endswith(".zip")):
            found.append(_one(path, name))
    return sorted(found, key=lambda c: (c["backup"], -c["newest"]))


PRELOADED = re.compile(r"WarmUp: Preloaded (\d+) pipelines")
STALE = re.compile(r"WarmUp: (\d+) stale pipelines")
COMPILED = re.compile(r"compiled (\d+) pipelines / (\d+) shaders")
SETTING = re.compile(r"Vulkan PipelineCacheEnabled: (\w+)")


def last_start(text):
    """What the engine's log says about the cache in its last start: how many it loaded, whether it was reset and how many
    shaders still had to be compiled while playing. Only the last start counts (a log can hold several)."""
    if not text:
        return None
    start = text.rfind("Vulkan PipelineCacheEnabled")
    if start > 0:
        text = text[start:]
    out = {"loaded": None, "stale": 0, "reset": False, "archive": False, "on": None, "compiled_pipelines": 0, "compiled_shaders": 0}
    m = SETTING.search(text)
    if m:
        out["on"] = m.group(1).lower() == "true"
    for m in PRELOADED.finditer(text):
        out["loaded"] = int(m.group(1))
    for m in STALE.finditer(text):
        out["stale"] = int(m.group(1))
    out["reset"] = "Pipeline cache isn't compatible with current system" in text
    out["archive"] = "Cache archive" in text and "not found or archive is corrupted" in text
    for m in COMPILED.finditer(text):
        out["compiled_pipelines"] += int(m.group(1))
        out["compiled_shaders"] += int(m.group(2))
    return out


def why(last, caches):
    """One plain sentence for the page, or "" when the cache looks fine."""
    if not last:
        return ""
    if last["on"] is False:
        return "Keeping shaders is switched off, so every start compiles them again."
    if last["reset"]:
        return ("The cache was reset at the last start because the graphics card or its driver no longer matches "
                "the one it was made for. It fills again while you play.")
    if last["archive"]:
        return "The cache file was missing or damaged at the last start, so it began empty."
    if last["loaded"] in (None, 0) and any(c["pipelines"] for c in caches if not c["backup"]):
        return ("The last start loaded no shaders although the cache has some. The engine skips them when its "
                "profile.bin is missing, which can happen after a crash in the first seconds.")
    if last["stale"]:
        return f"{last['stale']} saved pipelines were made by another engine version and were skipped."
    return ""


def clear(user):
    """Put the caches aside so the next start builds new ones: CUSA37933 becomes CUSA37933.old. Saves and settings are in
    other folders and stay. A backup that a rebuilt cache has not replaced yet is kept, because that one was the good one."""
    root = cache_dir(user)
    moved = 0
    for c in scan(user):
        if c["backup"]:
            continue
        path = os.path.join(root, c["name"])
        name, ext = (c["name"][:-4], ".zip") if c["zip"] else (c["name"], "")
        old = os.path.join(root, name + BACKUP + ext)
        if os.path.exists(old):
            if c["pipelines"] == 0 and not c["zip"]:     # nothing worth keeping: an empty cache never replaces a backup
                shutil.rmtree(path) if os.path.isdir(path) else os.remove(path)
                continue
            shutil.rmtree(old) if os.path.isdir(old) else os.remove(old)
        os.rename(path, old)
        moved += 1
    return moved


def settle(user):
    """After a start that worked: a backup goes when its replacement has a profile and as many pipelines as half of it."""
    root, gone = cache_dir(user), 0
    caches = scan(user)
    by_name = {c["name"]: c for c in caches}
    for c in caches:
        if not c["backup"]:
            continue
        new = by_name.get(c["name"].replace(BACKUP, "", 1))
        if new and new["profile"] and new["pipelines"] >= max(1, c["pipelines"] // 2):
            path = os.path.join(root, c["name"])
            shutil.rmtree(path) if os.path.isdir(path) else os.remove(path)
            gone += 1
    return gone


def size_text(n):
    for unit in ("bytes", "KB", "MB", "GB"):
        if n < 1024 or unit == "GB":
            return f"{n:.0f} {unit}" if unit == "bytes" else f"{n:.1f} {unit}"
        n /= 1024


def summary(user, log_text=None, running=False):
    """What the page shows. The log is not read while the game runs (the engine is writing it)."""
    caches = scan(user)
    last = None if running else last_start(log_text)
    live = [c for c in caches if not c["backup"]]
    return {"caches": caches, "pipelines": sum(c["pipelines"] for c in live), "shaders": sum(c["shaders"] for c in live),
            "bytes": sum(c["bytes"] for c in live), "backup_bytes": sum(c["bytes"] for c in caches if c["backup"]),
            "newest": max([c["newest"] for c in live] or [0]), "last": last, "why": why(last, caches),
            "text": size_text(sum(c["bytes"] for c in live))}


PROGRESS = re.compile(r"PREPARE: (\d+)/(\d+)")
DONE = re.compile(r"PREPARE: done, (\d+) of (\d+) pipelines built in ([\d.]+) s")
EMPTY = "PREPARE: done, the cache was empty"


OPTION = b"NHLPORT_PREPARE_SHADERS"
_asked = {}                                 # exe -> (its size and time, the answer)


def can_prepare(exe):
    """The engine knows the option. One that doesn't would just open the game, so its file is asked first."""
    try:
        now = os.stat(exe)
        mark = now.st_size, now.st_mtime_ns
        if _asked.get(exe, (None,))[0] != mark:
            with open(exe, "rb") as f:
                _asked[exe] = mark, OPTION in f.read()
        return _asked[exe][1]
    except OSError:
        return False


def read_prepare(lines, say):
    """Follow the engine's output of a prepare run. say(done, total) moves the bar. Returns what it found:
    {"built": n, "total": n, "seconds": s} when it finished, {"empty": True} for an empty cache, None when the engine
    never said PREPARE (an engine without the option just starts the game: the caller must stop it)."""
    for line in lines:
        m = PROGRESS.search(line)
        if m:
            say(int(m.group(1)), int(m.group(2)))
        m = DONE.search(line)
        if m:
            return {"built": int(m.group(1)), "total": int(m.group(2)), "seconds": float(m.group(3))}
        if EMPTY in line:
            return {"empty": True}
    return None
