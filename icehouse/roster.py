"""ICEHOUSE's roster tools (rosters, lines, ratings): starts icehouse-engine.exe and talks to it in JSON lines.

All reading and writing of rosters is ICEHOUSE's own code in that program. It is never killed while it writes."""
import contextlib
import datetime
import glob
import hashlib
import json
import os
import re
import subprocess
import sys
import shutil
import threading
import zipfile

from . import config, home

NO_WINDOW = getattr(subprocess, "CREATE_NO_WINDOW", 0)
EXE, OODLE = "icehouse-engine.exe", "oo2core_9_win64.dll"
# These change the game's files, or answer the question that does
WRITES = {"save", "undo_saves", "answer", "ratings_apply", "ratings_undo", "update_apply", "mine_put_back", "xfactors"}
ANSWER_S = 600
NO_EXE = "This copy of ICEHOUSE came without the roster tools (icehouse-engine.exe)."
NO_OODLE = ("NHL 24's roster files are packed with Oodle, a library that ICEHOUSE may not give out. Your own ICEHOUSE roster "
            f"launcher has it ({OODLE}). Choose the folder of that launcher once.")


def exe():
    """The helper: unpacked once from the packed launcher (unpack), else what packaging/build_helper.ps1 made."""
    here = os.environ.get("ICEHOUSE_HELPER")
    if here:
        return here
    if getattr(sys, "frozen", False):
        return os.path.join(_packed_folder(), EXE)
    return os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "helper", "out", EXE)


def _packed():
    return os.path.join(sys._MEIPASS, "helper.zip")


def _packed_folder():
    """roster-tools\\program-<which>, beside the launcher: a new launcher with another helper gets a new folder."""
    try:
        with open(_packed() + ".sha256", encoding="ascii") as f:
            which = f.read(12)
    except OSError:
        which = "none"
    return os.path.join(home(), "roster-tools", "program-" + which)


def there():
    return os.path.isfile(exe()) or bool(getattr(sys, "frozen", False)) and os.path.isfile(_packed())


def unpack():
    """The packed launcher holds the helper as one zip. It is unpacked on first use; older ones go."""
    if os.path.isfile(exe()) or not there():
        return
    target = _packed_folder()
    shutil.rmtree(target + ".new", ignore_errors=True)
    with zipfile.ZipFile(_packed()) as z:
        z.extractall(target + ".new")
    shutil.rmtree(target, ignore_errors=True)
    os.replace(target + ".new", target)
    for old in glob.glob(os.path.join(glob.escape(os.path.dirname(target)), "program-*")):
        if os.path.normcase(old) != os.path.normcase(target):
            shutil.rmtree(old, ignore_errors=True)


def _is_x64_dll(path):
    try:
        with open(path, "rb") as f:
            head = f.read(4096)
        at = int.from_bytes(head[0x3C:0x40], "little")
        return head[:2] == b"MZ" and head[at:at + 4] == b"PE\0\0" and head[at + 4:at + 6] == b"\x64\x86"
    except OSError:
        return False


def find_oodle(root, folder=None):
    """The player's own Oodle: in the folder they picked, or in an ICEHOUSE launcher folder beside our own."""
    picked = folder or config.load(root).get("oodle")
    places = [picked] if picked else []
    if not folder:
        places += [root, *sorted(glob.glob(os.path.join(root, "IceHouseLauncher*")), reverse=True),
                   *sorted(glob.glob(os.path.join(os.path.dirname(root), "IceHouseLauncher*")), reverse=True)]
    for place in places:
        for path in (place, os.path.join(place, OODLE)):
            if os.path.isfile(path) and os.path.basename(path).lower() == OODLE and _is_x64_dll(path):
                return os.path.abspath(path)
    return None


def weekly(data, folder):
    """Where ICEHOUSE keeps the weekly ratings of this game: what every player started from, by his number. A number is somebody else in
    another mod or version, so each has its own folder. ICEHOUSE itself has one for all games of a Windows user; that one is never changed.
    A game that has roster changes in it now goes on with what is there: its players no longer are what they started from."""
    from . import mods
    mod = mods.inside(folder)
    name = re.sub(r"[^\w.-]+", "-", f"{mod['name']} {mod['version']}").strip("-. ").lower()[:80] if mod else ""
    own = os.path.join(data, "weekly", name or "game")
    if not os.path.isdir(own):
        shared = os.path.join(os.environ.get("LOCALAPPDATA") or "", "IceHouse", "WeeklyRatings")
        part = own + ".part"
        shutil.rmtree(part, ignore_errors=True)
        try:
            changed = mods.rosters_in(folder)
        except (OSError, ValueError, KeyError, AttributeError):        # its list can't be read: nothing is forgotten
            changed = True
        if os.path.isabs(shared) and os.path.isdir(shared) and changed:
            shutil.copytree(shared, part)
        else:
            os.makedirs(part)
        os.rename(part, own)
    return own


class Tools:
    """One helper process and its newest picture of every tab."""

    def __init__(self, root):
        self.root = root
        self.process = None
        self.state, self.text = "off", ""           # off | starting | ready | failed
        self.writing = False
        self._lock = threading.RLock()
        self._out = threading.Lock()                # one line at a time into the helper
        self._slices, self._log = {}, []            # name -> (seq, value)
        self._seq = 0
        self._next = 0
        self._waiting = {}                          # id -> [event, answer]
        self._changing = 0                          # calls under way that write

    def alive(self):
        return self.process is not None and self.process.poll() is None

    def busy(self):
        """Something is being written, or a save waits for the player's answer."""
        return self.alive() and (self.writing or self._changing > 0)

    @contextlib.contextmanager
    def hold(self):
        """Around a call that writes: nothing else may use the game's files until it is done."""
        with self._lock:
            self._changing += 1
        try:
            yield
        finally:
            with self._lock:
                self._changing -= 1

    def start(self, folder, command=None):
        """Start the helper for the folder that holds `game`. Does nothing when it runs."""
        with self._lock:
            if self.alive():
                return
            oodle, data = None, os.path.join(self.root, "roster-tools")
            if command is None:
                unpack()
                if not os.path.isfile(exe()):
                    raise ValueError(NO_EXE)
                oodle = find_oodle(self.root)
                if not oodle:
                    raise ValueError(NO_OODLE)
                command = [exe(), "--home", folder, "--data", data, "--oodle", oodle]
            env = {**os.environ, "ICEHOUSE_RATINGS_DIR": weekly(data, folder)}
            self.state, self.text, self.writing, self._slices, self._log = "starting", "Starting ICEHOUSE's tools", False, {}, []
            self._waiting = {}
            logs = os.path.join(self.root, "logs")
            os.makedirs(logs, exist_ok=True)
            with open(os.path.join(logs, "roster-tools.log"), "wb") as err:
                self.process = subprocess.Popen(command, cwd=os.path.dirname(command[0]) or None, stdin=subprocess.PIPE,
                                                stdout=subprocess.PIPE, stderr=err, creationflags=NO_WINDOW, env=env)
            threading.Thread(target=self._read, args=(self.process,), daemon=True).start()

    def _read(self, process):
        why = ""
        for line in process.stdout:
            try:
                m = json.loads(line)
            except ValueError:
                continue
            if m.get("fatal"):
                why = m["fatal"]
            elif m.get("ready"):
                self.state = "ready"
            elif "slices" in m:
                with self._lock:
                    self._seq += 1
                    self.writing = bool(m.get("writing"))
                    for name, value in m["slices"].items():
                        self._slices[name] = (self._seq, value)
                    self._log = (self._log + (m.get("log") or {}).get("lines", []))[-500:]
            elif "id" in m:
                slot = self._waiting.pop(m["id"], None)
                if slot:
                    slot[1] = m
                    slot[0].set()
        process.wait()
        with self._lock:
            if self.process is process:
                self.state, self.writing = ("failed", False) if self.state != "off" else ("off", False)
                self.text = why or "ICEHOUSE's tools stopped."
            for slot in self._waiting.values():
                slot[0].set()
            self._waiting = {}

    def call(self, name, args=(), wait=ANSWER_S):
        """Send one click and wait for its answer. Raises ValueError with the helper's own words."""
        with self._lock:
            if not self.alive():
                raise ValueError(self.text or "ICEHOUSE's tools are not running.")
            self._next += 1
            number, slot = self._next, [threading.Event(), None]
            self._waiting[number] = slot
        try:
            line = json.dumps({"id": number, "call": name, "args": list(args)}, ensure_ascii=False) + "\n"
            try:
                with self._out:
                    self.process.stdin.write(line.encode("utf-8"))
                    self.process.stdin.flush()
            except OSError:
                raise ValueError("ICEHOUSE's tools stopped.") from None
            slot[0].wait(wait)
            answer = slot[1]
            if answer is None:
                raise ValueError(self.text or "ICEHOUSE's tools did not answer.")
            if answer.get("error"):
                raise ValueError(answer["error"])
            return answer.get("result")
        finally:
            with self._lock:
                self._waiting.pop(number, None)

    def news(self, since=0):
        """What changed after `since`, for the page."""
        with self._lock:
            return {"state": self.state, "seq": self._seq, "writing": self.writing,
                    "slices": {k: v for k, (seq, v) in self._slices.items() if seq > since}}

    def slice(self, name):
        with self._lock:
            return self._slices.get(name, (0, None))[1]

    def found(self):
        """What waits on the About and Ratings tabs, for the Play tab."""
        if not self.alive():
            return {"rosters": 0, "ratings": 0}
        rosters, week = (self.slice("updates") or {}).get("roster") or {}, self.slice("ratings") or {}
        return {"rosters": sum(_whole(c.get("value")) for c in rosters.get("counts") or []) if rosters.get("can_apply") else 0,
                "ratings": _whole((week.get("week") or {}).get("changed")) if week.get("can_apply") else 0}

    def unsaved(self):
        return int((self.slice("save") or {}).get("edits_count") or 0) if self.alive() else 0

    def stop(self, wait=0):
        """Let the helper finish and go: it ends by itself once its input closes, after a write that has begun."""
        with self._lock:
            process, self.state, self.text = self.process, "off", ""
        if process is None or process.poll() is not None:
            return True
        try:
            process.stdin.close()
        except OSError:
            pass
        try:
            process.wait(wait)
            return True
        except subprocess.TimeoutExpired:
            return False


def _whole(n):
    """ICEHOUSE writes 1234 as "1,234", or with the player's own separator."""
    return int("".join(c for c in str(n) if c.isdigit()) or 0)


def week_due(ratings, today=None):
    """The ratings were last worked out before this week's Monday, or never."""
    today = today or datetime.date.today()
    try:
        last = datetime.date.fromisoformat(((ratings or {}).get("week") or {}).get("date") or "")
    except ValueError:
        return True
    return last < today - datetime.timedelta(days=today.weekday())


def known_build():
    """SHA-256 of the ICEHOUSE launcher that the helper was built with, for the report."""
    path = os.path.join(os.path.dirname(exe()), "NHL 24 Launcher.dll")
    try:
        with open(path, "rb") as f:
            return hashlib.file_digest(f, "sha256").hexdigest()
    except OSError:
        return None
