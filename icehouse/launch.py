"""Start the chosen engine, watch it, and know whether any engine runs (nothing is written while one does)."""
import contextlib
import os
import re
import shutil
import subprocess
import threading
import time

from . import config, engines

NO_WINDOW = getattr(subprocess, "CREATE_NO_WINDOW", 0)
LOG, LOG_PREVIOUS = "last-run.log", "previous-run.log"
PRIORITY = {"higher": 0x8000, "high": 0x80}      # Windows' ABOVE_NORMAL and HIGH priority classes
RUNS = 30                                        # runs on the list
KEPT, KEPT_BYTES = 20, 500_000_000               # logs of earlier runs: this many, and no more room than this; the newest always stays
KEPT_LOG = re.compile(r".+-\d{4}-\d\d-\d\d-\d{4}(-\d+)?\.log|(run|crash)-\d{8}-\d{6}\.log")       # the second is from earlier launchers
DRIVERS = ("nvlddmkm", "amdkmdag", "amdwddmg", "igfxnd", "Display")      # who writes graphics driver errors to Windows' System log


# Online sign-in, as the game and the engine print it. After AUTHEN comes an account's token, or without one the player's name (16 at most).
SECRETS = ((re.compile(r"\bnhl24_(at|rt|idt|code|blazecode)_[A-Za-z0-9._~+/=-]+"), r"<sign-in \1>"),
           (re.compile(r"\bAUTHEN:[A-Za-z0-9._~+/=-]{17,}"), "AUTHEN:<sign-in>"),
           (re.compile(r"(?i)\b(Bearer|Basic)\s+[A-Za-z0-9._~+/=-]{8,}"), r"\1 <removed>"),
           (re.compile(r"(?i)(session_?(?:id|key|token)[\"']?\s*[:=]\s*[\"']?)[A-Za-z0-9._~+/=-]{8,}"), r"\1<removed>"))


def no_sign_in(text):
    for pattern, instead in SECRETS:
        text = pattern.sub(instead, text)
    return text


def clean(path):
    """Take the sign-in out of a log that nobody writes any more. Everything else stays byte for byte, and so does its time."""
    try:
        at, changed = os.stat(path), False
        with open(path, "rb") as log, open(path + ".tmp", "wb") as out:
            for line in log:
                text = line.decode("latin-1")
                new = no_sign_in(text)
                changed = changed or new != text
                out.write(new.encode("latin-1"))
        if changed:
            os.utime(path + ".tmp", ns=(at.st_atime_ns, at.st_mtime_ns))
            os.replace(path + ".tmp", path)
        else:
            os.remove(path + ".tmp")
    except OSError:
        with contextlib.suppress(OSError):
            os.remove(path + ".tmp")


def processes():
    """[(exe name in lower case, parent process id)] of every process; None when Windows does not say."""
    if os.name != "nt":
        return None
    import ctypes
    from ctypes import wintypes

    class Entry(ctypes.Structure):
        _fields_ = [("dwSize", wintypes.DWORD), ("cntUsage", wintypes.DWORD), ("th32ProcessID", wintypes.DWORD),
                    ("th32DefaultHeapID", ctypes.c_size_t), ("th32ModuleID", wintypes.DWORD),
                    ("cntThreads", wintypes.DWORD), ("th32ParentProcessID", wintypes.DWORD),
                    ("pcPriClassBase", wintypes.LONG), ("dwFlags", wintypes.DWORD),
                    ("szExeFile", wintypes.WCHAR * 260)]

    k32 = ctypes.WinDLL("kernel32", use_last_error=True)
    k32.CreateToolhelp32Snapshot.restype = wintypes.HANDLE
    k32.CreateToolhelp32Snapshot.argtypes = (wintypes.DWORD, wintypes.DWORD)
    k32.Process32FirstW.argtypes = (wintypes.HANDLE, ctypes.POINTER(Entry))
    k32.Process32NextW.argtypes = (wintypes.HANDLE, ctypes.POINTER(Entry))
    k32.CloseHandle.argtypes = (wintypes.HANDLE,)
    snap = k32.CreateToolhelp32Snapshot(0x2, 0)                # TH32CS_SNAPPROCESS
    if not snap or snap == ctypes.c_void_p(-1).value:
        return None
    try:
        e, out = Entry(), []
        e.dwSize = ctypes.sizeof(Entry)
        ok = k32.Process32FirstW(snap, ctypes.byref(e))
        while ok:
            out.append((e.szExeFile.lower(), int(e.th32ParentProcessID)))
            ok = k32.Process32NextW(snap, ctypes.byref(e))
    finally:
        k32.CloseHandle(snap)
    return out


class Game:
    """The engine that this launcher started. on_end(seconds, exit code) runs on the watching thread."""

    def __init__(self, root, on_end=lambda seconds, code: None):
        self.root, self.on_end = root, on_end
        self.process = None
        self.started = 0.0
        self._ending = None              # the thread that waits for the game and then writes the run down
        self._seen = (0.0, False)

    def mine(self):
        return self.process is not None and self.process.poll() is None

    def elapsed(self):
        return int(time.time() - self.started) if self.mine() else 0

    def other(self):
        """An engine that this launcher did not start runs. Our own children don't count: nhl24.exe also unpacks PKGs."""
        if time.monotonic() - self._seen[0] > 2:
            known = engines.exe_names(self.root)
            self._seen = (time.monotonic(), any(
                name in known and parent != os.getpid() for name, parent in processes() or ()))
        return self._seen[1]

    def start(self, command, env=None, priority="normal", player=""):
        logs = os.path.join(self.root, "logs")
        os.makedirs(logs, exist_ok=True)
        log = os.path.join(logs, LOG)
        before = config.load(self.root).get("log_name")
        if os.path.exists(log):
            before = before or named(player, os.path.getmtime(log), logs)
            keep_log(logs, before)                       # it is there already, unless the launcher was closed while that game ran
            shutil.move(log, os.path.join(logs, LOG_PREVIOUS))
        config.update(self.root, log_before=before, log_name=named(player, time.time(), logs))
        with open(log, "wb") as out:
            self.process = subprocess.Popen(command, cwd=os.path.dirname(command[0]), stdin=subprocess.DEVNULL, stdout=out,
                                            stderr=subprocess.STDOUT, env=env,
                                            creationflags=NO_WINDOW | PRIORITY.get(priority, 0))
        self.started = time.time()
        self._ending = threading.Thread(target=self._wait, args=(self.process, self.started), daemon=True)
        self._ending.start()

    def settle(self, seconds=10):
        """Wait until everything after the last run is done (on_end). Nothing to wait for while a game runs."""
        if self._ending and not self.mine():
            self._ending.join(seconds)

    def _wait(self, process, started):
        code = process.wait()
        self._seen = (0.0, False)
        self.on_end(int(time.time() - started), code)


def named(player, at, folder, end=".log"):
    """A file name that says whose it is and from when, such as b5nny-2026-12-31-1913.log. One that is free in this folder."""
    who = re.sub(r"[^A-Za-z0-9_-]+", "_", player or "").strip("_-")[:24] or "player"
    base = who + time.strftime("-%Y-%m-%d-%H%M", time.localtime(at))
    return next(n for n in (f"{base}{'' if i == 1 else f'-{i}'}{end}" for i in range(1, 1000)) if not os.path.exists(os.path.join(folder, n)))


def keep_log(logs, name):
    """A copy of the last run's log under its own name, so that the next run does not replace it. Whether it is there."""
    path = os.path.join(logs, name)
    try:
        if not os.path.exists(path):
            clean(os.path.join(logs, LOG))
            shutil.copy2(os.path.join(logs, LOG), path + ".tmp")
            os.replace(path + ".tmp", path)
        newest = sorted((e for e in os.scandir(logs) if KEPT_LOG.fullmatch(e.name)), key=lambda e: -e.stat().st_mtime)
        room = KEPT_BYTES
        for i, e in enumerate(newest):
            room -= e.stat().st_size
            if i and (i >= KEPT or room < 0):
                os.remove(e.path)
            elif e.name.startswith(("run-", "crash-")):
                clean(e.path)                            # earlier launchers left the sign-in in it
    except OSError:
        pass
    return os.path.isfile(path)


def _driver_events(since):
    """Windows' own list of graphics driver errors from then on, as XML; "" when it does not say."""
    if os.name != "nt":
        return ""
    who = " or ".join(f"@Name='{d}'" for d in DRIVERS)
    at = time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime(since))
    tool = os.path.join(os.environ.get("SystemRoot", r"C:\Windows"), "System32", "wevtutil.exe")
    try:
        return subprocess.run([tool, "qe", "System", f"/q:*[System[Provider[{who}] and (Level=1 or Level=2 or Level=3) and TimeCreated[@SystemTime>='{at}']]]",
                               "/c:50", "/rd:true", "/f:xml"], stdin=subprocess.DEVNULL, capture_output=True, timeout=5,
                              creationflags=NO_WINDOW).stdout.decode("utf-8", "replace")
    except (OSError, subprocess.SubprocessError):
        return ""


def driver_error(since):
    """The graphics driver errors since then, such as "nvlddmkm 13, 153", or None. The game can close without an error code after one."""
    found = {}
    for event in re.findall(r"<Event\b.*?</Event>", _driver_events(since), re.S):
        who, number = re.search(r"<Provider Name=['\"]([^'\"]+)", event), re.search(r"<EventID[^>]*>(\d+)<", event)
        if who and number:
            found.setdefault(who[1], set()).add(int(number[1]))
    return "; ".join(f"{who} {', '.join(map(str, sorted(ids)))}" for who, ids in sorted(found.items())) or None


def remember(root, seconds, code, engine=None):
    """The last runs and the play time in all, for the Play tab. Every run keeps its log for a while (keep_log)."""
    prefs, run = config.load(root), {"seconds": seconds, "code": code, "ended": int(time.time()), "engine": engine}
    driver = driver_error(time.time() - seconds - 1)
    if driver:
        run["driver"] = driver
    if prefs.get("log_name") and keep_log(os.path.join(root, "logs"), prefs["log_name"]):
        run["log"] = prefs["log_name"]
    config.update(root, last_run=run, runs=([run] + runs(prefs))[:RUNS], played=int(prefs.get("played") or 0) + seconds)


def runs(prefs):
    """The newest first. Before this list there was only last_run."""
    found = prefs.get("runs") if isinstance(prefs.get("runs"), list) else [prefs.get("last_run")]
    return [r for r in found if isinstance(r, dict) and "seconds" in r]
