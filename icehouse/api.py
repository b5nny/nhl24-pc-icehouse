"""What the page can ask for. Every public method here is callable from the page and returns plain JSON values.

Answers to a click are {} when it worked, {"error": text} or {"ask": text} (call again with yes=True)."""
import contextlib
import functools
import io
import os
import subprocess
import sys
import threading
import time
import urllib.error
import webbrowser
import zipfile
import zlib

from . import __version__, account, archive, chel, config, controls, crosscrease, dlss5, download, engines, feed, gameplay, gfxprofile, home, install, launch, mods, nvidia, online, pc, pings, pro, ready, report, roster, saves, served, shadercache, update, xlsx

RUNNING = "NHL 24 is running. Close it first."
BUSY = "Something is still being installed."
WRITING = "ICEHOUSE is still changing the rosters in your game. Wait until it is done."
LINKS = {                            # the only pages the launcher opens, in the player's own browser
    "blueline": "https://github.com/MatusRiedl/nhl-legacy-pc-online-blueline",
    "overtime": "https://github.com/MatusRiedl/nhl19-pc-online-overtime",
    "faceoff": "https://github.com/MatusRiedl/nhl27-pc-faceoff",
    "crosscreasenet": "https://github.com/CrossCrease/CrossCreaseNet", "crosscrease": "https://github.com/CrossCrease/launcher/releases/latest",
    "puckpeak": "https://gg.puckpeak.com",               # leads to the Puck Peak Discord
    "icehouse": "https://discord.gg/CjRw5SpDd2",
}
HALF = "A mod package only went in halfway. Press Remove mod on the Mods tab first; that puts your files back."
CHANGING = "ICEHOUSE is changing your game's files. Wait until it is done, or press Cancel on Play first."
ONLINE_S = 3600                      # how often to look for a newer mod package online
LOOK_S = 20                          # how often to look for mod packages
LIVE_MISSES, LIVE_WAIT_S = 3, 30      # after so many tries without an answer, our list is asked this seldom
THEIRS_S = 20                        # how often to ask CrossCrease for their live matches, while the Multiplayer tab is open
WATCH_S = 5                          # how often to look for a missing update in the player's PKG folder


def _lower(e):
    """An answer to the player as the end of a sentence."""
    text = _said(e).rstrip(".")
    return text[:1].lower() + text[1:]


def _said(e):
    """An exception as a sentence for the player."""
    if isinstance(e, (install.Problem, ValueError)) and str(e):
        return str(e)
    if isinstance(e, urllib.error.HTTPError):
        return f"The server answered with error {e.code}. Try again later."
    if isinstance(e, (urllib.error.URLError, ConnectionError, TimeoutError)):
        return "No connection to the server. Check your internet and try again."
    if getattr(e, "winerror", None) in (225, 226):
        return download.BLOCKED.format(os.path.basename(e.filename or "a file"))
    if isinstance(e, OSError):
        return f"Windows did not allow it: {e.strerror or e}" + (f" ({e.filename})" if e.filename else "")
    return f"Something went wrong: {e or type(e).__name__}"


def _closed(news):
    return "online play is closed for now" + (f": {news['text']}" if news["text"] else "")


def _edits(n):
    return "1 roster edit that is" if n == 1 else f"{n} roster edits that are"


def _box(text, kind):
    """A Windows message, for when the page can't show one (the window is closing). Answers 6 for Yes."""
    import ctypes
    return ctypes.windll.user32.MessageBoxW(None, text, "ICEHOUSE", kind | 0x10000)


def _answer(fn):
    """A click never throws into the page."""
    @functools.wraps(fn)
    def wrapped(*args, **kwargs):
        try:
            return fn(*args, **kwargs) or {}
        except Exception as e:
            return {"error": _said(e)}
    return wrapped


class Api:
    def __init__(self, root=None):
        self._root = root or home()
        self._window = None
        self._game = launch.Game(self._root, self._ended)
        self._pings = pings.Pings()
        self._served = None              # the roster and the rules that the server gives every game (served.about)
        self._lists = served.Lists(self._root)
        self._tools = roster.Tools(self._root)
        self._lock = threading.RLock()
        self._job = None                 # {"kind", "text", "done", "total"} while one runs
        self._cancel = threading.Event()
        self._process = None             # nhl24pc unpacking a PKG
        self._prepared = None            # what the last Prepare shaders found
        self._problem = None             # why the last job stopped
        self._own = None                 # our own newest release
        self._asked = False              # the page has drawn
        self._newest = None              # nhl24pc's newest release
        self._pc = {}
        self._closed = threading.Event()
        self._who = None                 # the account of this start (account.fresh)
        self._signed = None              # {"on", "why"} of the game that runs: does it play online, and if not, why
        self._discord = None            # set to stop waiting for Discord in the browser
        self._live = None                # the matches on the server now and its four numbers (online.live)
        self._live_missed, self._live_at = 0, 0.0          # tries in a row without an answer, and when the last one was
        self._theirs, self._theirs_at = None, None      # and on CrossCrease's servers; when they were asked
        self._news = None                # what the server says about online play (online.news)
        self._show_now = threading.Event()  # set: look now whether the player wants to be seen online on CrossCreaseNet
        self._shows = None               # the thread that tells CrossCrease
        self._friends = False            # whether the server said that CrossCreaseNet is open
        self._chel_out = []              # the switches for Ones Now and World of CHEL that the last start left out
        self._up = None                  # whether the online server answered last time; None: not asked yet
        self._played = None              # the name of the engine that the last Play started
        self._packages = (None, None, [])     # when we looked for mod packages, for which pick, and what was there
        self._looking = threading.Lock()
        self._not_now = set()            # packages that the player put off until the next start
        self._online = None              # the newest mod package online
        self._getting = None             # {"text", "done", "total"} while it is downloaded: the game can be played meanwhile
        self._getting_problem = None
        self._get_stop = threading.Event()
        self._fix = ("tab", None)        # what the button in the mod warning does, and with which package
        self._offered = None             # the package that the page asked about
        self._tried = None               # the PKGs that the last install of this session saw

    # ---- start and end (not for the page: pywebview leaves names with _ alone)
    def _startup(self):
        os.makedirs(self._root, exist_ok=True)
        threading.Thread(target=self._look, daemon=True).start()
        threading.Thread(target=self._watch, daemon=True).start()
        threading.Thread(target=self._auto, daemon=True).start()
        threading.Thread(target=self._follow_mods, daemon=True).start()
        self._shows = threading.Thread(target=self._show_online, daemon=True)
        self._shows.start()

    def _finish(self):
        self._closed.set()
        self._get_stop.set()
        self._show_now.set()
        self._stop_job()
        self._tools.stop(roster.ANSWER_S)          # a write that has begun is finished first
        if self._shows:
            self._shows.join(3)                    # friends see at once that the launcher is closed; else after 45 seconds

    def _may_close(self):
        """The player closes the window. Not in the middle of a write, and unsaved roster edits are asked about."""
        if (self._job or {}).get("kind") in ("mod", "mod_out"):
            _box(CHANGING, 0x30)
            return False
        if self._tools.writing:
            _box(WRITING, 0x30)
            return False
        n = self._tools.unsaved()
        return not n or _box(f"You have {_edits(n)} not in the game yet. Close ICEHOUSE and lose them?", 0x34) == 6

    def _look(self):
        self._pc = pc.read()
        update.tidy(self._root)
        with contextlib.suppress(OSError):
            online.keep(self._root)
        self._renew_engine()
        try:
            self._check()
        except Exception:                # offline: Play never waits for this
            pass

    def _renew_engine(self):
        """A newer launcher brings a newer engine. It goes in by itself: a fix in it should not wait for one more click."""
        ours, main = download.packed_engine(), engines.listing(self._root)[0]
        if ours and main["installed"] and update.number(ours[1]) > update.number(main["version"]):
            with contextlib.suppress(ValueError):              # the game runs or something is being written: About still offers it
                self._start_job("engine", "Updating the game engine, nhl24pc", self._get_engine)

    def _check(self):
        own = download.ours()
        newer = own and update.number(own["version"]) > update.number(__version__)
        self._own = None if newer and online.private(self._root) and not download.keeps_server(own["version"]) else own
        if not download.packed_engine():
            self._newest = download.latest()

    def _auto(self):
        """What the player asked for on every start: a look at today's rosters, and new ratings once a week. ICEHOUSE's tools
        only work it out; nothing goes into the game until the player presses the button on that tab."""
        prefs = config.load(self._root)
        if not (prefs["auto_rosters"] or prefs["auto_ratings"]):
            return
        if self._tools_state(install.installed(self._game_dir()))["need"] or self.tools_open().get("error"):
            return
        until = time.monotonic() + 120
        while not (self._tools.slice("rail") or {}).get("loaded"):
            if self._closed.wait(.5) or time.monotonic() > until or not self._tools.alive():
                return
        try:
            if prefs["auto_rosters"]:
                self._tools.call("update_check")
            if prefs["auto_ratings"] and roster.week_due(self._tools.slice("ratings")):
                self._no_week()
                self._tools.call("ratings_build")
        except ValueError:                         # offline, or the game was started meanwhile: the tab says so
            pass

    def _idle(self):
        """Nothing would be lost if the launcher started again now."""
        return not (self._running() or self._job or self._getting or self._tools.busy() or self._tools.unsaved())

    def _leave(self):
        self._closed.set()
        if self._window:
            self._window.destroy()

    def _game_dir(self):
        return config.load(self._root).get("game") or os.path.join(self._root, "game")

    def _eboot(self):
        return os.path.join(self._game_dir(), "eboot.bin")

    def _running(self):
        return self._game.mine() or self._game.other()

    def _free(self):
        """Raise unless the game is closed and no job runs: from here on something is written."""
        if self._running():
            raise ValueError(RUNNING)
        if self._job:
            raise ValueError(BUSY)
        if self._tools.busy():
            raise ValueError(WRITING)

    def _offer(self):
        """The version of the nhl24pc this launcher has inside; run from source, the newest on GitHub."""
        ours = download.packed_engine()
        return ours[1] if ours else self._newest and self._newest["version"]

    # ---- the page's picture of everything
    def state(self):
        self._asked = True
        prefs = config.load(self._root)
        engine = engines.chosen(self._root)
        user = engines.user_dir(engine)
        settings = engines.config_file(engine)
        game = self._game_dir()
        have = install.installed(game)
        mine = self._game.mine()
        backups = saves.listing(self._root, engine)
        main = engines.listing(self._root)[0]
        newest = self._offer()
        return {
            "version": __version__, "game": have, "game_dir": game, "pkgs": prefs.get("pkgs"),
            "waiting": bool(have and not have["ready"] and prefs.get("pkgs") and not self._job),
            "engine": {**engine, "settings": config.read_engine(settings) if settings else None,
                       "nvidia": self._nvidia(engine, prefs), "user": user, "shared": engine["installed"] and not engines.beside(engine)},
            "keys": controls.read(engines.keys_file(engine)) if settings and engine["installed"] else None,
            "engines": engines.listing(self._root), "main_id": engines.MAIN, "main_installed": main["installed"], "main_version": main["version"],
            "newest": newest,
            "engine_update": bool(newest and main["installed"] and update.number(newest) > update.number(main["version"])),
            "own_update": self._own_update(), "copy_from": self._copy_from(engine),
            "custom_roster": bool(engine["installed"] and saves.custom_rosters(user)),
            "job": self._job, "problem": self._problem,
            "running": mine or self._game.other(), "mine": mine, "elapsed": self._game.elapsed(),
            "last_run": prefs.get("last_run"), "runs": self._runs(prefs), "played": prefs.get("played") or 0,
            "games": self._games(prefs), "priority": self._priority(prefs), "found": self._tools.found(),
            "diag": bool(prefs["diag"]), "auto_rosters": bool(prefs["auto_rosters"]), "auto_ratings": bool(prefs["auto_ratings"]),
            "ask_mods": bool(prefs["ask_mods"]), "gameplay": bool(prefs["gameplay"]), "mod_get": self._getting, "mod_get_problem": self._getting_problem,
            "backup": bool(prefs["backup"]), "hide": bool(prefs["hide"]), "stable": bool(prefs["stable"]),
            "backups": backups, "online": {**online.status(self._root), "edited": self._edited(), "pro": bool(self._pro_kept()), "accounts": self._accounts_open(), "up": self._up, "news": self._news, "live": self._matches(), "counts": (self._live or {}).get("counts"), "roster": self._served_here(), "hide_name": bool(prefs["hide_name"]), "safety_asked": bool(prefs["safety_asked"]), "off": bool(prefs["online_off"]),
                                           "mod": self._mod_refused(mods.inside(self._mod_root())) if have and have["ready"] else None,
                                           "one": online.one_play(self._root, engine), "now": self._signed if mine else None},
            "friends": {"on": self._friends_open(), "id": crosscrease.there(crosscrease.identity_file()), "shown": self._shown(prefs), "tell": bool(prefs["cc_online"] and not prefs["cc_told"])},
            "chel": {"on": {name: bool(prefs[name]) for name in chel.there(self._root, online.local(self._root))}, "fits": bool(engines.patch_file(engine)), "out": self._chel_out},
            "mod": self._mod_state(have, engine, prefs), "pro_size": self._pro_size(), "shader_cache": self._shader_cache(engine), "shader_prepared": self._prepared,
            "tools": self._tools_state(have), "pc": {**self._pc, "free": pc.free_gb(game)}}

    def _runs(self, prefs):
        logs = os.path.join(self._root, "logs")
        out = [{**r, "log": r["log"] if r.get("log") and os.path.isfile(os.path.join(logs, r["log"])) else None} for r in launch.runs(prefs)]
        if out and not out[0]["log"] and os.path.isfile(os.path.join(logs, launch.LOG)) and not self._game.mine():
            out[0]["log"] = launch.LOG
        return out

    def _shader_cache(self, engine):
        """The engine's shader cache for the Graphics tab; None for an engine without a user folder of its own."""
        if not engine["installed"] or not engines.beside(engine):
            return None
        user, text = engines.user_dir(engine), None
        log = os.path.join(user, "log", "shad_log.txt")
        if not self._running() and os.path.isfile(log):
            with open(log, encoding="utf-8", errors="replace") as f:
                text = f.read()
        return {**shadercache.summary(user, text, bool(self._running())), "can_prepare": shadercache.can_prepare(engine["exe"])}

    @_answer
    def shader_prepare(self):
        """Prepare: the engine builds every saved pipeline and leaves before the game starts (NHLPORT_PREPARE_SHADERS)."""
        self._free()
        engine = engines.chosen(self._root)
        if not engines.beside(engine) or not engine["installed"]:
            raise ValueError("This engine can't prepare shaders from here.")
        if not shadercache.can_prepare(engine["exe"]):
            raise ValueError("This engine can't prepare shaders yet. It comes with a later engine.")
        if not (self._shader_cache(engine) or {}).get("pipelines"):
            raise ValueError("There are no saved shaders to prepare yet. Play once first.")
        text = "Preparing the shaders"
        return self._start_job("engine", text, lambda: self._prepare_shaders(engine, text))

    def _prepare_shaders(self, engine, text):
        env = {**engines.environment(engine, config.load(self._root)), "NHLPORT_PREPARE_SHADERS": "1"}
        self._say(text, 0, 0)
        process = subprocess.Popen(engines.command(engine, self._eboot()), cwd=os.path.dirname(engine["exe"]), stdin=subprocess.DEVNULL,
                                   stdout=subprocess.PIPE, stderr=subprocess.STDOUT, env=env, creationflags=launch.NO_WINDOW,
                                   text=True, errors="replace")
        self._process = process
        found = None

        def watch():
            nonlocal found
            found = shadercache.read_prepare(process.stdout, lambda done, total: self._say(text, done, total))
            if found is not None and process.poll() is None:
                try:
                    process.wait(20)
                except subprocess.TimeoutExpired:
                    pass
        watcher = threading.Thread(target=watch, daemon=True)
        watcher.start()
        while watcher.is_alive():
            if self._cancel.is_set():
                break
            watcher.join(0.5)
        if process.poll() is None:
            process.kill()                   # an engine without the option has started the game: stop it
        process.wait()
        if self._cancel.is_set():
            raise download.Cancelled()
        if found is None:
            raise ValueError("This engine stopped before the shaders were ready. Your cache is as it was.")
        self._prepared = found

    @_answer
    def shader_clear(self):
        """Clear and rebuild: the cache folders are put aside (kept as .old until the new ones work). Saves and settings stay."""
        self._free()
        engine = engines.chosen(self._root)
        if not engines.beside(engine):
            raise ValueError("This engine keeps its files elsewhere. Clear its shader cache in the engine itself.")
        if not shadercache.clear(engines.user_dir(engine)):
            raise ValueError("There is no shader cache to clear yet.")

    @staticmethod
    def _priority(prefs):
        return prefs.get("priority") if prefs.get("priority") in config.PRIORITIES else "normal"

    def _games(self, prefs):
        """Every game folder the player has used: ours first, the chosen one always on the list."""
        ours, now = os.path.join(self._root, "game"), self._game_dir()
        known = [p for p in prefs.get("games") or [] if isinstance(p, str)]
        out = {}
        for path in [ours, *known, now]:
            have = install.installed(path)
            if have or path == now or path in known:
                out.setdefault(os.path.normcase(path), {"dir": path, "ours": path == ours, "found": bool(have),
                                                        "ready": bool(have and have["ready"]), "on": os.path.normcase(path) == os.path.normcase(now)})
        return list(out.values())

    def _own_update(self):
        """The version of a newer launcher; only the packed one can update itself."""
        new = self._own and self._own["version"]
        return new if new and update.packed() and update.number(new) > update.number(__version__) else None

    def _copy_from(self, engine):
        """The other engines that have NHL 24 saves."""
        if not engine["installed"]:
            return []
        return [{"id": e["id"], "name": e["name"]} for e in engines.listing(self._root)
                if e["id"] != engine["id"] and e["installed"] and saves.folders(engines.user_dir(e))
                and engines.user_dir(e) != engines.user_dir(engine)]

    # ---- jobs: one at a time, on a thread
    def _start_job(self, kind, text, work):
        with self._lock:
            self._free()
            if kind in ("install", "mod"):
                self._stop_tools()                 # it reads the files that are about to be replaced
            self._cancel.clear()
            self._problem = None
            self._job = {"kind": kind, "text": text, "done": 0, "total": 0}

        def run():
            try:
                work()
            except download.Cancelled:
                pass
            except Exception as e:
                self._problem = _said(e)
            finally:
                self._process = None
                self._job = None
        threading.Thread(target=run, daemon=True).start()

    def _say(self, text, done, total):
        self._job = {**(self._job or {}), "text": text, "done": done, "total": total}

    def _say_fixed(self, text, done, total):
        """A step that Cancel can't stop: half of it would leave the game broken."""
        self._say(text, done, total)
        self._job["fixed"] = True

    def _stop_job(self):
        self._cancel.set()
        process = self._process
        if process is not None and process.poll() is None:
            process.kill()

    def _set_process(self, process):
        self._process = process
        if self._cancel.is_set():
            process.kill()

    def _get_engine(self):
        """Put nhl24pc in place: the one inside our exe, or from source a checked download."""
        self._say("Getting the game engine, nhl24pc", 0, 0)
        ours = download.packed_engine()
        if ours:
            self._say(f"Installing nhl24pc v{ours[1]}", 0, 0)
            return engines.install(self._root, *ours)
        info = self._newest = download.latest()
        text = f"Downloading nhl24pc v{info['version']}"
        path = download.fetch(os.path.join(self._root, "engines", ".downloads"), info,
                              lambda done, total: self._say(text, done, total), self._cancel)
        self._say(f"Installing nhl24pc v{info['version']}", 0, 0)
        engines.install(self._root, path, info["version"])
        os.remove(path)

    @staticmethod
    def _seen(folder):
        return [(p, os.path.getsize(p)) for p in install.find_pkgs(folder) + archive.find(folder)]

    def _install(self, folder):
        self._tried = self._seen(folder)
        self._say("Looking for NHL 24 in your folder", 0, 0)
        pkgs, packed = install.find_pkgs(folder), archive.find(folder)
        if not pkgs and not packed:
            raise install.Problem("No PKG in this folder. It needs the base game and the 1.60 update.")
        have = None
        if pkgs:
            have = install.run(self._engine_exe(), folder, self._game_dir(), self._say, self._cancel, self._set_process)
        if packed and not (have and have["ready"]):
            self._unpack(packed)

    def _engine_exe(self):
        exe = engines.main_exe(self._root)
        if not os.path.isfile(exe):
            self._get_engine()
        return exe

    def _unpack(self, archives):
        archive.run(self._engine_exe(), archives, self._game_dir(), self._say, self._cancel, self._set_process)

    def _watch(self):
        """The base game is in but the 1.60 update is not: look in the PKG folder, and go on when a new PKG is complete
        (its size stays the same between two looks). After a start it looks once: the PKG may have come in the meantime."""
        before = None
        while not self._closed.wait(WATCH_S):
            try:
                prefs = config.load(self._root)
                have = install.installed(self._game_dir())
                if not prefs.get("pkgs") or not have or have["ready"] or self._job or self._running():
                    before = None
                    continue
                now = self._seen(prefs["pkgs"])
                if now == before and now != self._tried:
                    self._start_job("install", "Looking for the update", lambda: self._install(prefs["pkgs"]))
                before = now
            except (OSError, ValueError):
                continue

    # ---- setting up
    def _pick(self, file=None):
        """A folder, or a file of the kind `file` names."""
        import webview
        kind = webview.FileDialog.OPEN if file else webview.FileDialog.FOLDER
        args = {"file_types": (file,)} if file else {}
        found = self._window.create_file_dialog(kind, **args)
        return os.path.abspath(found[0]) if found else None

    @_answer
    def choose_pkgs(self):
        self._free()
        folder = self._pick()
        if folder:
            config.update(self._root, pkgs=folder)
            return self.install()

    @_answer
    def choose_archive(self):
        """A zip, 7z or rar of the PKGs or of the game folders; the base game and the update may be two archives."""
        self._free()
        import webview
        found = self._window.create_file_dialog(webview.FileDialog.OPEN, allow_multiple=True,
                                                file_types=("Archives (*.zip;*.7z;*.rar;*.001)",))
        if found:
            files = sorted(os.path.abspath(f) for f in found if not archive.LATER.search(f))
            if not files:
                raise ValueError("Choose the first part of a split archive.")
            self._start_job("install", "Looking into your archive", lambda: self._unpack(files))

    @_answer
    def install(self):
        folder = config.load(self._root).get("pkgs")
        if not folder or not os.path.isdir(folder):
            raise ValueError("Your PKG folder is not there any more. Choose it again.")
        self._start_job("install", "Looking for NHL 24 in your folder", lambda: self._install(folder))

    @_answer
    def cancel(self):
        self._stop_job()

    @_answer
    def choose_game(self):
        self._free()
        folder = self._pick()
        if not folder:
            return
        self._stop_tools()
        for path in (folder, os.path.join(folder, "game")):
            if install.installed(path):
                ours = os.path.normcase(path) == os.path.normcase(os.path.join(self._root, "game"))
                known = [p for p in config.load(self._root).get("games") or [] if os.path.normcase(p) != os.path.normcase(path)]
                config.update(self._root, game=None if ours else path, games=known if ours else known + [path])
                self._problem = None
                return
        raise ValueError("There is no unpacked NHL 24 in that folder (no eboot.bin).")

    @_answer
    def pick_game(self, path):
        """Another copy of the game from the list. Unsaved roster edits belong to the copy they were made in."""
        with self._lock:
            self._free()
            one = next((g for g in self._games(config.load(self._root)) if g["dir"] == path), None)
            if not one or not one["found"]:
                raise ValueError("There is no NHL 24 in that folder any more.")
            n = self._tools.unsaved()
            if n:
                raise ValueError(f"You have {_edits(n)} not in the game yet. Save or drop them first.")
            self._stop_tools()
            config.update(self._root, game=None if one["ours"] else path)

    @_answer
    def forget_game(self):
        """Take the chosen copy off the list. Its folder stays as it is."""
        with self._lock:
            self._free()
            n = self._tools.unsaved()
            if n:
                raise ValueError(f"You have {_edits(n)} not in the game yet. Save or drop them first.")
            self._stop_tools()
            gone = os.path.normcase(self._game_dir())
            left = [p for p in config.load(self._root).get("games") or [] if os.path.normcase(p) != gone]
            config.update(self._root, game=None, games=left)

    # ---- engines
    @_answer
    def get_engine(self):
        self._start_job("engine", "Getting the game engine, nhl24pc", self._get_engine)

    @_answer
    def check_engine(self):
        self._check()
        with contextlib.suppress(Exception):               # the engine's news counts, also when the mod packages can't be reached
            self._online = feed.newest(feed.address(self._root))

    @_answer
    def update_launcher(self):
        info = self._own
        if not self._own_update():
            raise ValueError("This is the newest ICEHOUSE.")
        n = self._tools.unsaved()
        if n:
            raise ValueError(f"You have {_edits(n)} not in the game yet. Save or drop them first.")

        def work():
            text = f"Downloading ICEHOUSE {info['version']}"
            path = download.fetch(os.path.join(self._root, "engines", ".downloads"), info,
                                  lambda done, total: self._say(text, done, total), self._cancel)
            self._say(f"Starting ICEHOUSE {info['version']}", 0, 0)
            new = update.beside(path, os.path.dirname(update.me()))
            self._stop_tools()
            update.swap(update.me(), new)
            self._leave()
        self._start_job("launcher", "Getting the new ICEHOUSE", work)

    @_answer
    def add_engine(self, exe=False):
        self._free()
        path = self._pick("Programs (*.exe)" if exe else None)
        if path:
            engines.add(self._root, path)

    @_answer
    def pick_engine(self, engine):
        self._free()
        if engine not in [e["id"] for e in engines.listing(self._root)]:
            raise ValueError("That engine is not on the list.")
        config.update(self._root, engine=engine)
        now = engines.chosen(self._root)
        others = self._copy_from(now)
        if others and not saves.folders(engines.user_dir(now)):
            return {"copy": others}

    @_answer
    def copy_saves(self, engine):
        """Another engine's saves into the chosen one."""
        with self._lock:
            self._free()
            now = engines.chosen(self._root)
            source = next((e for e in engines.listing(self._root) if e["id"] == engine and e["id"] != now["id"]), None)
            if not source or not now["installed"]:
                raise ValueError("That engine is not on the list.")
            saves.copy(self._root, source, engines.user_dir(source), now, engines.user_dir(now))

    @_answer
    def forget_engine(self):
        """Take the chosen engine off the list. Its folder stays as it is."""
        self._free()
        gone = engines.chosen(self._root)
        if gone["own"]:
            left = [e for e in config.load(self._root).get("engines") or [] if e.get("exe") != gone["exe"]]
            config.update(self._root, engines=left, engine=None)

    # ---- online play
    def _wants_online(self, engine):
        """Play signs in with this engine and these settings, when the server lets it."""
        return online.one_play(self._root, engine) and not config.load(self._root)["online_off"] and bool(online.status(self._root)["name"])

    def _signs_in(self, engine, asked=False):
        """(whether the game signs in this time, why not). asked: the server has just been asked."""
        if not self._wants_online(engine):
            return False, None
        if not asked:
            self._ask_server()
        if self._edits_stop():
            return False, "your game has roster edits"
        mod = self._mod_online()
        if config.load(self._root)["online_always"] and not mod:
            self._tell(mod)
            return True, None
        if not self._up:
            return False, "the server does not answer"
        if self._news and not self._news["open"]:
            return False, _closed(self._news)
        self._who, why = self._account()
        why = why or self._tell(mod)
        return why is None, why

    def _account(self):
        """(the account that the game signs in with, None for only the name; why the game can't sign in)."""
        accounts = (self._news or {}).get("accounts")
        if not accounts:
            return None, None
        try:
            who = account.fresh(self._root, online._server(self._root), online.ca(self._root), crosscrease.identity_file())
        except account.Refused as e:
            online.signed_out(self._root)
            return None, _lower(e)
        except (OSError, ValueError) as e:
            return None, _lower(e)
        return who, "this server needs an account, see the Multiplayer tab" if accounts["needed"] and not who else None

    def _mod_online(self):
        """The mod in the game, as the server hears of it: {"name", "version", "gameplay"}. None without one."""
        now = mods.inside(self._mod_root())
        path = gameplay.of(self._mod_root()) if now and config.load(self._root)["gameplay"] else None
        return now and {"name": now["name"], "version": now["version"], "gameplay": gameplay.mark(path) if path else ""}

    def _mod_refused(self, mod):
        """Why this mod can't be used online now; None when it can, or without one."""
        allowed = (self._news or {}).get("mods")
        if not mod or any((mod["name"], mod["version"]) == (m["name"], m["version"]) for m in allowed or []):
            return None
        if not allowed:
            return "your game has a mod package in it"
        return f"your game has {mod['name']} {mod['version']}, and online play uses {' or '.join(m['name'] + ' ' + m['version'] for m in allowed)}"

    def _mod_warning(self, mod):
        """What the player has to know about the mod before an online start: ready.unlike with what the two buttons do. None when all is well."""
        root = self._mod_root()
        now = ready.unlike(self._news, mod, config.load(self._root)["gameplay"], gameplay.brings(root))
        if not now:
            return None
        wanted, text, label, self._fix = (self._news or {}).get("mods") or [], [now["text"]], "Open the Mods tab", ("tab", None)
        if now["kind"] == "off":
            label, self._fix = "Switch them on and play", ("gameplay", None)
        elif self._getting:
            text.append("A mod package is being downloaded now. It goes in when the game is closed.")
        elif now["kind"] != "closed" and os.path.basename(self._game_dir()).lower() == "game":
            if now["kind"] in ("broken", "changed"):
                wanted = [mod]
            wanted = sorted(wanted, key=lambda m: not mod or m["name"] != mod["name"])          # the player's own mod first
            here = next((p for m in wanted for p in self._packages[2] if (p["name"], p["version"]) == (m["name"], m["version"]) and os.path.isfile(p["file"])), None)
            far = self._online if self._online and any((self._online["name"], self._online["version"]) == (m["name"], m["version"]) for m in wanted) else None
            if no := self._mod_no(here or far):
                text.append(no)                            # a button that downloads it would be no help
            elif one := here or far:
                self._fix = ("put" if here else "get", one)
                name = ready.short_name(one["name"])
                label = f"{'Put' if here else 'Download'} {name} {one['version']}{' in' if here else ''}"
                text.append(f"{name} is on this PC already." if here else f"{name} is a download of {one['size'] / 1024 ** 3:.1f} GB.")
                if mods.rosters_in(root):
                    text.append("Your ICEHOUSE roster changes come off when it goes in.")
        return {"kind": now["kind"], "title": now["title"], "text": " ".join(text), "fix": label, "anyway": "Play anyway" if now["starts"] else "Play offline"}

    @_answer
    def mod_fix(self):
        """The player pressed the first button of the mod warning. start: the game can start now; tab: the rest is on the Mods tab."""
        (do, package), self._fix = self._fix, ("tab", None)
        if do == "gameplay":
            self._free()
            config.update(self._root, gameplay=True)
            return {"start": True}
        if do in ("put", "get"):
            self._mod_ready()
        if do == "put":
            self._put_in(package, self._mod_root())
        elif do == "get":
            config.update(self._root, mod_get=package["version"])
            self._get_mod(package)
        return {"tab": "mods", "goes_in": do != "tab"}

    def _tell(self, mod):
        """Tell the server which mod is in the game, also when there is none: then the last answer no longer counts. Returns why the game
        can't play online with these files, or None. A mod that is not allowed is told too: a game that is started anyway then meets nobody.
        An older server is not told: without a mod all is as before. One with a list of matches also hears whether the player's name may be in it."""
        news, hide = self._news or {}, config.load(self._root)["hide_name"]
        ms = self._pings.known()
        said = online.tell(self._root, mod, *((bool(hide),) if news.get("live") else ()), **({"ms": ms} if ms else {})) if "mods" in news or news.get("live") else None
        return self._mod_refused(mod) or said

    def _online_patches(self, own, mod):
        """The online patches and the mod's gameplay values in one file, when the server was told about them."""
        return gameplay.join(own, gameplay.of(self._mod_root())) if own and mod and mod["gameplay"] else own

    def _ask_server(self):
        self._up = online.reach(self._root)
        self._news = online.news(self._root) if self._up else None
        self._served = served.about(self._root) if (self._news or {}).get("roster_info") else None
        relays = (self._news or {}).pop("relays", {})          # their addresses don't go to the page
        if self._news and not self._running():
            self._pings.look(online._server(self._root)["server"], relays)
        if not (self._news or {}).get("live"):
            self._live = None
        if self._news:                   # a server that does not answer for a moment does not close the friends page
            self._friends = bool(self._news.get("crosscrease"))

    @_answer
    def online_name(self, name):
        self._free()
        if online.status(self._root)["account"]:
            raise ValueError("You are signed in with your account, and the name belongs to it. Sign out first.")
        online.set_name(self._root, name)

    def _accounts_open(self):
        return bool((self._news or {}).get("accounts") and online.ca(self._root))

    @_answer
    def account_sign_in(self, name="", invite=""):
        """With the CrossCrease ID on this PC. The answer's "ask" says what the server wants to know first: a name or an invite code."""
        self._free()
        if not self._accounts_open():
            raise ValueError("Accounts are not open on this server.")
        try:
            account.sign_in(self._root, online._server(self._root), online.ca(self._root), crosscrease.identity_file(), str(name).strip()[:16], str(invite).strip()[:64])
        except account.Refused as e:
            return {"error": str(e), "ask": e.ask}

    @_answer
    def account_sign_out(self):
        self._free()
        name = online.status(self._root)["name"]
        account.sign_out(self._root, online._server(self._root), online.ca(self._root))
        online.signed_out(self._root)
        if not config.load(self._root).get("online_name") and online.NAME.match(name):
            online.set_name(self._root, name)

    def _my_id(self):
        """Only for a player who is signed in with the CrossCrease ID of this PC: nothing of this is there before accounts are open."""
        mine, path = account.load(self._root, str(online._server(self._root)["server"])), crosscrease.identity_file()
        if not mine:
            raise ValueError("Sign in with CrossCrease first.")
        if crosscrease.current(path) != mine["id"]:
            raise ValueError("There is another CrossCrease ID on this PC now. Sign in again.")
        return path

    @_answer
    def account_safety(self):
        """Whether the player can get back in on another PC. Not in state(): the Discord name has no place in a report."""
        return crosscrease.safety(self._my_id())

    @_answer
    def account_password(self, new):
        crosscrease.first_password(self._my_id(), new)

    @_answer
    def account_discord(self):
        """Answers when the player is done in the browser, or gave up."""
        mine, self._discord = threading.Event(), None
        who = self._my_id()
        self._discord = mine
        return {"discord": crosscrease.discord(who, webbrowser.open, lambda s: mine.wait(s) or self._closed.is_set())}

    @_answer
    def account_discord_stop(self):
        if self._discord:
            self._discord.set()

    def _matches(self):
        """Ours first; None when neither server says anything."""
        return None if self._live is None and self._theirs is None else [*(self._live or {"matches": ()})["matches"], *(self._theirs or ())]

    @_answer
    def live_look(self):
        """The page does this every few seconds while the Multiplayer tab is open. CrossCrease is asked three times a minute at most."""
        if self._theirs_at is None or time.monotonic() - self._theirs_at >= THEIRS_S:
            self._theirs_at = time.monotonic()
            self._theirs = crosscrease.matches()
        if not (self._news or {}).get("live"):
            self._live = None
        elif self._live_missed < LIVE_MISSES or time.monotonic() - self._live_at >= LIVE_WAIT_S:
            self._live, self._live_at = online.live(self._root), time.monotonic()
            self._live_missed = 0 if self._live else self._live_missed + 1

    @_answer
    def online_look(self):
        """Ask the server whether it is there. The page does this while the Play or the Multiplayer tab is open."""
        self._ask_server()

    def _served_here(self):
        """What the page shows about the server's roster: {"one": the one for this game or None, "mod": this game's mod, "rules"}."""
        if not self._served or not self._served["rosters"]:
            return None
        mod = mods.inside(self._mod_root())
        return {"one": served.mine(self._served, mod), "mod": mod and f"{mod['name']} {mod['version']}", "rules": self._served["rules"],
                "taken": config.load(self._root).get("online_taken") if self._edited() else None}

    @_answer
    def online_changes(self, find="", most=served.SHOWN):
        """What was changed in the server's roster for this game. The list is fetched the first time somebody looks."""
        one = (self._served_here() or {}).get("one")
        if not one or not one["list"]:
            return {"error": "The server has no list of changes for your game now."}
        return self._lists.page(one["list"], find, most)

    @_answer
    def online_take(self):
        """The player wants the ratings of the server's roster offline too. Teams and lines are not in the server's list."""
        one = (self._served_here() or {}).get("one")
        if not one or not one["list"]:
            raise ValueError("The server has no list of changes for your game now.")
        self._mod_ready()
        players = served.values(self._lists.players(one["list"]))

        def work():
            mine = not self._tools.alive()
            if mine:
                self._tools.start(self._mod_root())
            try:
                self._until(lambda: (self._tools.slice("rail") or {}).get("loaded"), 180)
                with self._tools.hold():
                    self._tools.call("served", [{"made": one["made"], "players": players}])
                self._until(self._edited, 180)             # the tools read the roster again first
                config.update(self._root, online_taken=one["made"])
            finally:
                if mine:
                    self._stop_tools()
        self._start_job("roster", "Putting the online ratings into your game", work)

    def _no_week(self):
        """Weekly ratings start from the game's own. With the online ratings in the game they would count this season twice."""
        if config.load(self._root).get("online_taken") and self._edited():
            raise ValueError("Your game has the ratings of the online roster. Press Put back the game's roster first, then work out your own.")

    def _edited(self):
        """The game has roster edits of the launcher's. Only the roster tools know; what they said last is kept."""
        undo = ((self._tools.slice("save") or {}).get("undo") or {}) if self._tools.alive() else None
        before = bool(config.load(self._root).get("roster_edited"))
        if not undo:
            return before
        now = bool(undo.get("enabled"))
        if now != before:
            config.update(self._root, roster_edited=now or None, **({} if now else {"online_taken": None}))
        return now

    @staticmethod
    def _shown(prefs):
        return bool(prefs["cc_online"] and prefs["cc_told"])

    def _show_online(self):
        """While the launcher is open, in the tray or minimized too, and whatever the game does: everyone there sees the player online. Not through the
        Ice House server, so neither its restarts nor an offline game change it. On unless the player switches it off, but never before the page said so and the player answered."""
        seen, missed = False, 0
        while not self._closed.is_set():
            self._show_now.clear()
            want = self._shown(config.load(self._root))
            if want or seen:
                code = crosscrease.show(crosscrease.identity_file(), want)
                seen, missed = want, 0 if code == 200 else missed + 1
            self._show_now.wait(min(300, crosscrease.SHOWN_S * 2 ** min(missed, 5)))       # a service that is down is asked less and less
        if seen:
            crosscrease.show(crosscrease.identity_file(), False)

    def _edits_stop(self):
        """Roster edits keep the game offline, unless the server gives every player its own roster."""
        return self._edited() and not (self._news or {}).get("own_rosters")

    def _friends_open(self):
        """The person who runs the server opens CrossCreaseNet for the launchers. Friends and chat themselves never go through that server."""
        return self._friends or bool(config.load(self._root)["friends_on"])

    @_answer
    def friends(self, op, fields=None):
        """CrossCreaseNet's friends and chat, straight from this PC to CrossCrease."""
        if not self._friends_open():
            raise ValueError("Friends are not open yet.")
        code, answer = crosscrease.ask(crosscrease.identity_file(), op, fields if isinstance(fields, dict) else {})
        if code != 200:
            raise ValueError(answer["error"])
        return answer

    def play_online(self, yes=False):
        return self.play(yes, True)

    # ---- mod packages (.cimspkg)
    def _mod_root(self):
        """Paths in a package start at the folder that holds `game`."""
        return os.path.dirname(self._game_dir())

    def _mod_state(self, have, engine, prefs):
        """The package in the game, and the newest one on this PC (or the one the player chose)."""
        if not have or not have["ready"] or os.path.basename(self._game_dir()).lower() != "game":
            return None
        now, root, picked = mods.inside(self._mod_root()), self._mod_root(), prefs.get("mod")
        when, for_what, found = self._packages
        if when is None or for_what != picked or time.monotonic() - when > LOOK_S:
            threading.Thread(target=self._scan, args=(picked,), daemon=True).start()     # a sleeping drive takes seconds
        new = found[0] if found else None
        online = self._online
        if online and (new and feed.number(new["version"]) >= feed.number(online["version"]) and new["name"] == online["name"]
                       or now and now["whole"] and now["name"] == online["name"] and not feed.newer(online, now)):
            online = None                                  # it is here already
        return {"in": now and {k: now[k] for k in ("name", "version", "whole")}, "gameplay": bool(gameplay.of(root)), "ask": self._mod_question(now, new, online, prefs),
                "no": self._mod_no(online or new), "fitted": self._mod_fitted(online or new),
                "online": online and {**{k: online[k] for k in ("name", "version", "size", "need", "notes")}, "here": feed.waiting(self._mod_folder(), online)}, "new": new and
                {**{k: new[k] for k in ("name", "version", "size", "files", "need", "notes", "zip")}, "file": os.path.basename(new["file"]),
                 "same": bool(now and now["whole"] and (now["name"], now["version"]) == (new["name"], new["version"]))}}

    def _mod_no(self, package):
        """Why this package is not for the player's edition of the game, or None."""
        return package and mods.wrong_edition((install.installed(self._game_dir()) or {}).get("id"), package.get("requires"), package["name"], package["version"])

    def _mod_fitted(self, package):
        """This package is for another edition of the game, and ICEHOUSE can fit it to the player's."""
        title = (install.installed(self._game_dir()) or {}).get("id")
        return bool(package and mods.wrong_edition(title, package.get("requires"), "") and not self._mod_no(package))

    def _mod_question(self, now, new, online, prefs):
        """What the pop-up asks: a package that is newer than the one in the game, or the first one. Once for each start, and never
        again for one that the player skips."""
        one = online or new
        if not one or self._mod_no(one) or not prefs["ask_mods"] or now and (not now["whole"] or not feed.newer(one, now)) or not feed.number(one["version"]):
            return None
        name = f"{one['name']} {one['version']}"
        if name in self._not_now or name == prefs.get("mod_skip") or self._running() or self._job or self._getting or self._tools.busy():
            return None
        how = (f"It is a download of {one['size'] / 1024 ** 3:.1f} GB. You can play meanwhile; it goes in when the game is closed." if online
               else "It is on this PC already.")
        return {"id": name, "online": bool(online), "title": f"{name} is here", "text": " ".join(filter(None, (
            f"You have {now['version']}." if now else "", how, "Your game is checked first, and what the package replaces is kept, so you can take it out again.",
            "Roster changes you made with ICEHOUSE come off when it goes in.")))}

    @_answer
    def mod_answer(self, name, answer):
        """The player's answer to the pop-up: yes, later or skip."""
        ask = (self.state()["mod"] or {}).get("ask")
        if not ask or ask["id"] != name:
            raise ValueError("There is something newer now. Look at the Mods tab.")
        if answer == "yes" and ask["online"]:
            return self.mod_get()
        if answer == "yes":
            self._mod_ready()
            return self._put_in(self._packages[2][0], self._mod_root())
        if answer == "skip":
            config.update(self._root, mod_skip=name)
        else:
            self._not_now.add(name)

    def _scan(self, picked, wait=False):
        """Look for packages on this PC. One look at a time."""
        if not self._looking.acquire(blocking=wait):
            return
        try:
            found = {}
            for folder, depth in [(os.path.join(os.path.expanduser("~"), "Downloads"), mods.DEPTH), *((d, mods.DEPTH) for d in mods.drives())]:
                for f in mods.find(folder, depth):
                    found.setdefault(os.path.normcase(f["file"]), f)
            found = mods.in_order(found.values())
            if picked and os.path.isfile(picked):
                with contextlib.suppress(OSError, install.Problem):
                    found = [mods.facts(picked)]
            self._packages = (time.monotonic(), picked, found)
        finally:
            self._looking.release()

    def _mod_folder(self):
        return os.path.join(self._root, "mods")

    def _follow_mods(self):
        """While the launcher is open: look for a newer package online now and then; the page asks about it. A download that
        the player said yes to goes on after a start."""
        while True:
            try:
                self._online = feed.newest(feed.address(self._root))
                if self._online and config.load(self._root).get("mod_get") == self._online["version"]:
                    self._get_mod(self._online)
            except Exception:                              # offline, or a settings file that is busy: the next look may work
                pass
            if self._closed.wait(ONLINE_S):
                return

    def _get_mod(self, package):
        """Download it, then put it in as soon as nothing else is going on: the player has said yes to both."""
        with self._lock:
            if self._getting or self._closed.is_set():
                return
            self._get_stop.clear()
            self._getting_problem = None
            self._getting = {"text": f"Downloading {package['name']} {package['version']}", "done": 0, "total": package["size"]}

        def say(done, total, full=False):
            self._getting = {**self._getting, "done": done, "total": total, "full": full}

        def run():
            try:
                folder = self._mod_folder()
                feed.tidy(folder, feed.file_name(package))
                room = package["size"] - sum(os.path.getsize(os.path.join(folder, n)) for n in (os.listdir(folder) if os.path.isdir(folder) else ()))
                free = pc.free_gb(self._root)
                if free is not None and free * 1024 ** 3 < room + mods.SPARE:
                    raise install.Problem(f"Not enough space on the drive for the download: it needs {room / 1024 ** 3:.1f} GB, {free} GB are free.")
                path = feed.fetch(folder, package, say, self._get_stop)
                new = mods.facts(path)
                self._getting = {"text": "Downloaded. It goes in when the game is closed", "done": 0, "total": 0, "size": package["size"]}
                while True:
                    with self._lock:
                        root = self._mod_root()
                        free = not (self._running() or self._job or self._tools.busy() or self._tools.unsaved())
                        if free:
                            self._mod_ready()
                            config.update(self._root, mod_get=None)
                            self._put_in(new, root)
                            return
                    if self._get_stop.wait(2):
                        raise download.Cancelled
            except download.Cancelled:
                pass
            except Exception as e:
                self._getting_problem = _said(e)
            finally:
                self._getting = None
        threading.Thread(target=run, daemon=True).start()

    def _put_in(self, new, root):
        """The job. A package that we downloaded or unzipped ourselves is deleted afterwards."""
        def work():
            path, folder = new["file"], self._mod_folder()
            try:
                if new["zip"]:
                    path = mods.unzip(path, folder, self._say, self._cancel)
                mods.install(root, path, self._rosters_out, self._say, self._cancel)
                self._xfactors_off()
            finally:
                if new["zip"] and path != new["file"]:
                    os.remove(path)
            if os.path.normcase(os.path.dirname(path)) == os.path.normcase(folder):
                feed.tidy(folder)
                if config.load(self._root).get("mod") == new["file"]:
                    config.update(self._root, mod=None)
                self._packages = (None, None, [])
        self._start_job("mod", "Checking the mod package", work)

    @_answer
    def mod_get(self):
        """Download the newest package and put it in."""
        self._mod_ready()
        if not self._online:
            raise ValueError("There is no newer mod package online.")
        if no := self._mod_no(self._online):
            raise ValueError(no)
        config.update(self._root, mod_get=self._online["version"])
        self._get_mod(self._online)

    @_answer
    def mod_check(self):
        """Look online again now."""
        self._online = feed.newest(feed.address(self._root))

    @_answer
    def mod_get_stop(self):
        """What is downloaded stays, and the next download goes on from there."""
        self._get_stop.set()
        config.update(self._root, mod_get=None)

    @_answer
    def mod_get_drop(self):
        """Cancel: what is downloaded goes too."""
        self._get_stop.set()
        config.update(self._root, mod_get=None)
        self._until(lambda: not self._getting, 30, False)
        feed.tidy(self._mod_folder())
        self._getting_problem = None

    def _mod_ready(self):
        self._free()
        have = install.installed(self._game_dir())
        if not have or not have["ready"]:
            raise ValueError("NHL 24 1.60 is not installed yet.")
        if os.path.basename(self._game_dir()).lower() != "game":
            raise ValueError("A mod package needs the game's folder to be called game.")
        n = self._tools.unsaved()
        if n:
            raise ValueError(f"You have {_edits(n)} not in the game yet. Save or drop them first.")

    def _xfactors_off(self):
        """The player's switch, for the roster that a mod package just brought. The package is in either way."""
        if not config.load(self._root)["xfactors_off"]:
            return
        self._say("Turning X-Factors off", 0, 0)
        try:
            self._tools.start(self._mod_root())
            self._until(lambda: (self._tools.slice("rail") or {}).get("loaded"), 180)
            with self._tools.hold():
                self._tools.call("xfactors", [True])
        except (ValueError, install.Problem) as e:
            config.update(self._root, xfactors_off=False)
            raise install.Problem(f"The package is in your game. X-Factors are on, because turning them off did not work: {e}") from e
        finally:
            self._stop_tools()

    def _rosters_out(self):
        """ICEHOUSE's own "Put back the game's roster", pressed for the player, who has said yes to it."""
        self._say("Putting back the game's roster", 0, 0)
        root = self._mod_root()
        self._tools.start(root)
        try:
            self._until(lambda: (self._tools.slice("rail") or {}).get("loaded"), 180)
            done = []
            with self._tools.hold():
                def press():
                    try:
                        self._tools.call("undo_saves")
                        done.append(None)
                    except ValueError as e:
                        done.append(e)
                threading.Thread(target=press, daemon=True).start()
                self._until(lambda: done or self._tools.slice("question"), 60)
                question = self._tools.slice("question")
                if not done and question:
                    self._tools.call("answer", [question["id"], "yes"])
                self._until(lambda: done, roster.ANSWER_S)
            if done[0]:
                raise done[0]
        finally:
            self._stop_tools()
        if mods.rosters_in(root):
            raise install.Problem("ICEHOUSE could not put back the game's roster, so the package was left alone. Press Put back the "
                                  "game's roster on the Roster tab, then try again.")

    def _until(self, ready, seconds, tools=True):
        end = time.monotonic() + seconds
        while not ready():
            if tools and not self._tools.alive():
                raise install.Problem(self._tools.text or "ICEHOUSE's roster tools stopped.")
            if time.monotonic() > end:
                raise install.Problem("ICEHOUSE's roster tools took too long to answer." if tools else "The download did not stop. Try again.")
            time.sleep(.1)

    @_answer
    def mod_choose(self):
        self._free()
        path = self._pick(f"Mod packages (*{mods.EXT};*.zip)")
        if path:
            mods.facts(path)
            config.update(self._root, mod=path)
            self._scan(path, True)

    @_answer
    def mod_install(self, yes=False):
        """Put the package in, in place of an older one."""
        self._mod_ready()
        if not yes:
            self._scan(config.load(self._root).get("mod"), True)
            self._offered = self._packages[2][0] if self._packages[2] else None      # yes is to this one, whatever comes in meanwhile
        new, root = self._offered, self._mod_root()
        if not new or not os.path.isfile(new["file"]):
            raise ValueError(f"There is no mod package ({mods.EXT}) on this PC. Choose the file.")
        if no := self._mod_no(new):
            raise ValueError(no)
        now, mine = mods.inside(root), mods.rosters_in(root)
        if not yes:
            return {"ask": " ".join(filter(None, (
                f"{new['name']} {new['version']} is unzipped first. That takes {new['size'] / 1024 ** 3:.1f} GB until it is in your game." if new["zip"]
                else f"{new['name']} {new['version']} changes {new['files']} files of your game and takes {new['need'] / 1024 ** 3:.1f} GB.",
                f"It goes in the place of {now['name']} {now['version']}." if now else "",
                "Your game is checked first, and what it replaces is kept, so you can take it out again.",
                "The roster changes you made with ICEHOUSE come off, because the package brings its own rosters." if mine else "")))}
        self._put_in(new, root)

    @_answer
    def mod_remove(self, yes=False):
        self._mod_ready()
        root = self._mod_root()
        now = mods.inside(root)
        if not now:
            raise ValueError("There is no mod package in this game.")
        if not yes:
            return {"ask": f"Every file goes back to what it was before {now['name']}, and is checked."
                           + (" The roster changes you made with ICEHOUSE come off too." if mods.rosters_in(root) else "")}
        self._start_job("mod_out", f"Taking {now['name']} out", lambda: mods.remove(root, self._rosters_out, self._say_fixed))

    def _mod_patches(self, engine, prefs):
        """The patch file with the mod's gameplay values in it; None: the engine's own."""
        own, mod = engines.patch_file(engine), gameplay.of(self._mod_root())
        if not (own and mod and prefs["gameplay"]):
            return None
        try:
            return gameplay.join(own, mod)
        except (OSError, SyntaxError):                 # a file that can't be read is no reason not to play
            return None

    # ---- playing
    @_answer
    def play(self, yes=False, online_play=False, offline=False):
        """offline: the player pressed Play offline. The server is not asked or told anything, and the game gets none of the online files."""
        with self._lock:
            self._free()
            self._game.settle()                    # the run before is written down first: its log and settings are its own
            have = install.installed(self._game_dir())
            if not have or not have["ready"]:
                raise ValueError("NHL 24 1.60 is not installed yet.")
            engine = online.prepare(self._root) if online_play else engines.chosen(self._root)
            if not engine["installed"]:
                raise ValueError(f"{engine['name']} is not there any more. Choose another engine.")
            if (mods.inside(self._mod_root()) or {"whole": True})["whole"] is False:
                raise ValueError(HALF)
            user = engines.user_dir(engine)
            if not engine["own"]:
                os.makedirs(user, exist_ok=True)     # without it nhl24pc uses the shared folder in AppData
            ask = []
            if engine["own"] and not engines.beside(engine):
                ask.append(f"This engine has no user folder of its own. Your saves go to {user}, which other PS4 games use too.")
            if self._tools.unsaved():
                ask.append(f"You have {_edits(self._tools.unsaved())} not in the game yet. They are lost when the game starts.")
            if online_play and not yes:
                self._ask_server()
                if not self._up:
                    ask.append("The server does not answer. It may be off, or your internet or firewall blocks it.")
                elif self._news and not self._news["open"]:
                    ask.append("Online play is closed for now, so the server lets nobody in." + (f' It says: "{self._news["text"]}"' if self._news["text"] else ""))
            if online_play and self._edits_stop():
                ask.append("Your game has roster edits. Online play is only tested with the game's own roster, and both players need the same one. "
                           "Put back the game's roster on the Roster tab first.")
            mod, refused, warning, asked = self._mod_online() if online_play else None, None, None, False
            if online_play:
                refused = self._tell(mod)
                warning = None if yes or refused else self._mod_warning(mod)
            elif not offline and not yes and self._wants_online(engine):
                self._ask_server()
                asked = True
                if self._up and (self._news or {}).get("open") and not self._edits_stop():       # else it starts offline for another reason
                    warning = self._mod_warning(self._mod_online())
            if mod and refused:
                ask.append("Your game has a mod package in it, and the server does not take it now. Both players need the same game files. "
                           "You can remove it on the Mods tab.")
            elif refused:
                ask.append(f"The server says: {refused}.")
            if online_play and self._pro_kept():
                ask.append("PS4 Pro mode is on in your game. Online play is only tested without it. You can switch it off on the Graphics tab.")
            if warning:
                return {"ask": " ".join([*ask, warning["text"]]), "mod": warning}
            if ask and not yes:
                return {"ask": " ".join(ask) + " Play anyway?"}
            self._stop_tools()                     # the game needs the memory
            prefs, settings = config.load(self._root), engines.config_file(engine)
            if prefs["backup"]:
                saves.backup(self._root, engine, user)
            if settings and config.read_engine(settings)["pro"]:     # another copy of the game, or one that was installed again
                self._pro_on(settings)
            can = self._nvidia(engine, prefs) if settings else None
            if can and config.read_engine(settings)["dlss5"]:         # the folder may have moved since it was turned on
                config.write_engine(settings, "dlss5_file", dlss5.file(self._root, prefs["dlss5_own"]) or "")
            patch, on, why = None, online_play, None
            if online_play and mod and not refused:
                patch = self._online_patches(engines.patch_file(engine), mod)
            if not online_play:
                self._who = None
                on, why = (False, None) if offline else self._signs_in(engine, asked)
                patch = self._online_patches(online.session(self._root, engine, self._who), self._mod_online()) if on else online.offline(self._root, engine) or self._mod_patches(engine, prefs)
            patch, self._chel_out = chel.add(self._root, prefs, patch or engines.patch_file(engine), online.local(self._root))
            try:
                online.profile(self._root, engine)
            except OSError:                        # only a name: never a reason not to play
                pass
            self._played, self._signed = engine["name"], {"on": on, "why": why}
            self._game.start(engines.command(engine, self._eboot(), patch), engines.environment(engine, config.load(self._root)),
                             self._priority(config.load(self._root)), online.status(self._root)["name"])
        if config.load(self._root)["hide"] and self._window:
            self._window.hide()

    def _ended(self, seconds, code):
        try:
            try:
                online.back(self._root)            # first: remember can take seconds, and the next Play changes these settings again
            finally:
                launch.remember(self._root, seconds, code, self._played)
                engine = engines.chosen(self._root)
                if not code and engine["name"] == self._played and engines.beside(engine):
                    shadercache.settle(engines.user_dir(engine))        # a rebuilt cache that loaded fine: the old one can go
                if engine["name"] == self._played and engines.beside(engine):
                    launch.clean(os.path.join(engines.user_dir(engine), "log", "shad_log.txt"))         # the engine's own copy of the log
        finally:
            if self._window and not self._closed.is_set():
                self._window.show()

    # ---- ICEHOUSE's roster tools: tabs Roster, Lines, Ratings and About (web/tools talks to them through tool and tools_news)
    def _tools_state(self, have):
        """What the page shows in place of a tab that can't open yet: need is game, name, exe, oodle or None."""
        need = None
        if not self._tools.alive():
            need = ("game" if not have or not have["ready"] else "name" if os.path.basename(self._game_dir()).lower() != "game"
                    else "exe" if not roster.there() else None if roster.find_oodle(self._root) else "oodle")
        return {"state": self._tools.state, "text": self._tools.text, "need": need, "busy": self._tools.busy(),
                "unsaved": self._tools.unsaved()}

    def _stop_tools(self):
        if not self._tools.stop(20):
            raise ValueError("ICEHOUSE's roster tools are still closing. Try again in a moment.")

    @_answer
    def tools_open(self):
        with self._lock:
            if self._tools.alive():
                return
            self._free()
            have = install.installed(self._game_dir())
            if not have or not have["ready"]:
                raise ValueError("NHL 24 1.60 is not installed yet.")
            if os.path.basename(self._game_dir()).lower() != "game":
                raise ValueError("The roster tools need the game's folder to be called game.")
            if (mods.inside(self._mod_root()) or {"whole": True})["whole"] is False:
                raise ValueError(HALF)
            self._tools.start(os.path.dirname(self._game_dir()))

    @_answer
    def choose_oodle(self):
        folder = self._pick()
        if folder:
            found = roster.find_oodle(self._root, folder)
            if not found:
                raise ValueError(f"There is no {roster.OODLE} in that folder.")
            config.update(self._root, oodle=found)

    def tools_news(self, since=0):
        return self._tools.news(since)

    @_answer
    def tool(self, name, args=()):
        """A click in one of ICEHOUSE's tabs. One that changes the game's files keeps everything else off them until it is done."""
        with contextlib.ExitStack() as held:
            if name == "answer":                   # to the question of a save that is held already
                if self._running():
                    raise ValueError(RUNNING)
            elif name in roster.WRITES:
                with self._lock:
                    self._free()
                    held.enter_context(self._tools.hold())
            if name == "ratings_build":
                self._no_week()
            result = self._tools.call(name, args)
            if name == "xfactors" or name in ("undo_saves", "ratings_undo"):      # a mod that goes in later gets the same
                config.update(self._root, xfactors_off=name == "xfactors" and bool(args[0]))
            return {"result": result}

    @_answer
    def sheet_save(self, scope):
        """The rosters as an Excel file, where the player wants it."""
        if scope not in ("team", "nhl", "all"):
            raise ValueError("Unknown choice.")
        import webview
        path = self._window.create_file_dialog(webview.FileDialog.SAVE, save_filename="NHL 24 roster.xlsx", file_types=("Excel (*.xlsx)",))
        path = path if isinstance(path, str) else path and path[0]
        if not path:
            return
        path = os.path.abspath(path if path.lower().endswith(".xlsx") else path + ".xlsx")
        book = self._tools.call("sheet_out", [scope])
        data = xlsx.write(io.BytesIO(), [(s["name"], s["rows"]) for s in book["sheets"]])
        try:
            with open(path + ".new", "wb") as f:
                f.write(data)
            os.replace(path + ".new", path)
        except PermissionError:
            with contextlib.suppress(OSError):
                os.remove(path + ".new")
            raise ValueError("Windows did not allow it. Close the file in Excel, or save under another name.") from None
        return {"path": path, "players": book["players"]}

    @_answer
    def sheet_open(self):
        """A changed Excel file: what differs becomes roster edits. Nothing is in the game until Save."""
        import webview
        found = self._window.create_file_dialog(webview.FileDialog.OPEN, file_types=("Excel (*.xlsx)",))
        if not found:
            return
        try:
            with open(found[0], "rb") as f:
                book = xlsx.read(f.read(xlsx.MAX_FILE + 1))
        except PermissionError:
            raise ValueError("Windows did not allow it. Close the file in Excel first.") from None
        except xlsx.XlsxError as e:
            raise ValueError(f"The file can't be used: {e}.") from None
        except (xlsx.ET.ParseError, zipfile.BadZipFile, NotImplementedError, EOFError, zlib.error):
            raise ValueError("The file can't be used: it is damaged or has a password.") from None
        done = self._tools.call("sheet_in", [book])
        return done and {"done": done, "file": os.path.basename(found[0])}

    # ---- settings and saves
    @_answer
    def set_pref(self, name, value):
        if name not in config.DEFAULTS or not isinstance(value, bool):
            raise ValueError("Unknown setting.")
        if value and name in chel.LOCAL and name not in chel.there(self._root, online.local(self._root)):
            raise ValueError("This is only for tests with a server on this PC.")
        config.update(self._root, **{name: value, **({"cc_told": True} if name == "cc_online" else {})})
        if name == "cc_online":
            self._show_now.set()

    @_answer
    def set_priority(self, value):
        if value not in config.PRIORITIES:
            raise ValueError("Unknown setting.")
        config.update(self._root, priority=value)

    @_answer
    def read_log(self, name):
        """The end of a run's log for the page, without the player's name and folders: it gets pasted into Discord."""
        if name not in [r["log"] for r in self._runs(config.load(self._root)) if r["log"]]:
            raise ValueError("That log is not there any more.")
        path, most = os.path.join(self._root, "logs", name), 60_000
        text = report.tail(path, most)
        if text is None:
            raise ValueError("Windows did not let ICEHOUSE read that log.")
        return {"text": report.scrub(text, self._folders()), "cut": os.path.getsize(path) > most}

    def _folders(self):
        return {"game folder": self._game_dir(), "ICEHOUSE folder": self._root, "home": os.path.expanduser("~"),
                "engine folder": os.path.dirname(engines.chosen(self._root)["exe"]), "PKG folder": config.load(self._root).get("pkgs")}

    @_answer
    def set_engine(self, name, value):
        self._free()
        engine = engines.chosen(self._root)
        if not engine["installed"]:
            raise ValueError("Install the engine first.")
        path = engines.config_file(engine)
        if not path or name in engine["lacks"]:
            raise ValueError("Change this in the engine itself.")
        if name in ("upscale", "frames") and value in ("dlss", 1, 2, 3):
            can = self._nvidia(engine)
            if not can or not (can["dlss"] if name == "upscale" else 0 < value <= can["frames"]):
                raise ValueError("Your graphics card or this engine can't do that.")
            if not can["here"]:
                return self._start_job("engine", "Getting NVIDIA's files", lambda: self._get_nvidia(engine, path, name, value))
        if name == "dlss5" and value:
            can = self._nvidia(engine)
            if not can or not can["dlss"] or not can["dlss5"]["can"]:
                raise ValueError("Your graphics card or this engine can't do that.")
            if not can["dlss5"]["source"]:
                return self._start_job("engine", "Getting the DLSS 5 file", lambda: self._get_dlss5(path))
        if name == "pro":
            return self._set_pro(path, value)
        config.write_engine(path, name, value)

    def _set_pro(self, path, value):
        """The switch is in the engine's settings, the fix that keeps the picture is in the game (pro.py): first the game, so that the
        engine never has it alone. What was there is kept in icehouse.json, one entry for each copy of the game."""
        if value:
            self._pro_on(path)
        else:
            config.write_engine(path, "pro", False)
            kept = self._pro_kept()
            if kept:
                pro.off(pro.eboot(self._game_dir()), kept)
                self._keep_pro(None)
                if config.read_engine(path)["memory"] == pro.MEMORY:
                    config.write_engine(path, "memory", kept.get("memory", 0))

    def _pro_on(self, path):
        game = pro.eboot(self._game_dir())
        now = config.read_engine(path)["memory"]
        kept, write = pro.on(game, self._pro_size(), self._pro_kept())
        if now != pro.MEMORY:
            kept.setdefault("memory", now)
        self._keep_pro(kept)                       # before the write: a PC that goes off in between can still go back
        write()
        if isinstance(now, int) and now < pro.MEMORY:
            config.write_engine(path, "memory", pro.MEMORY)
        config.write_engine(path, "pro", True)

    def _pro_size(self):
        size = config.load(self._root).get("pro_size")
        return size if size in pro.SIZES else pro.USUAL

    def _pro_kept(self):
        return (config.load(self._root).get("pro_kept") or {}).get(os.path.normcase(self._game_dir()))

    def _keep_pro(self, kept):
        all_kept = {**(config.load(self._root).get("pro_kept") or {}), os.path.normcase(self._game_dir()): kept}
        config.update(self._root, pro_kept={k: v for k, v in all_kept.items() if v} or None)

    @_answer
    def set_pro_size(self, size):
        """The size of the picture that the game draws in PS4 Pro mode."""
        if size not in pro.SIZES:
            raise ValueError("Unknown setting.")
        self._free()
        engine = engines.chosen(self._root)
        path = engines.config_file(engine)
        config.update(self._root, pro_size=size)
        if engine["installed"] and path and config.read_engine(path)["pro"]:
            self._pro_on(path)

    def _nvidia(self, engine, prefs=None):
        """What the graphics card and this engine can do; None when the engine has none of it."""
        can = nvidia.about(engine, self._pc.get("gpu_name"))
        return can and {**can, "dlss5": dlss5.about(self._root, engine, (prefs or config.load(self._root))["dlss5_own"])}

    def _get_dlss5(self, path=None):
        """Download it, and turn DLSS 5 on when `path`, the engine's settings, is given."""
        text = "Downloading the DLSS 5 file"
        self._say(text, 0, 0)
        dlss5.get(self._root, lambda done, total: self._say(text, done, total), self._cancel)
        if path:
            config.write_engine(path, "dlss5", True)

    @_answer
    def use_dlss5(self, whose):
        """Whose DLSS 5 file Play uses. "pick" lets the player choose their own, "ours" downloads ours when it isn't there."""
        self._free()
        if whose == "pick":
            path = self._pick("DLSS 5 (*.dll)")
            if not path:
                return None
            dlss5.check(path)
            return self._start_job("engine", "Copying your DLSS 5 file", lambda: self._take_dlss5(path))
        have = dlss5.about(self._root, {"exe": ""}, whose == "own")["source"]
        if whose == "ours" and have != "ours":
            def work():
                self._get_dlss5()
                config.update(self._root, dlss5_own=False)
            return self._start_job("engine", "Getting the DLSS 5 file", work)
        config.update(self._root, dlss5_own=whose == "own")

    def _take_dlss5(self, path):
        dlss5.take(self._root, path)
        config.update(self._root, dlss5_own=True)

    @_answer
    def use_nvidia(self, whose):
        """NVIDIA's files for DLSS and frame generation: "ours" downloads them, "pick" takes the player's own."""
        self._free()
        engine = engines.chosen(self._root)
        if not (self._nvidia(engine) or {}).get("dlss"):
            raise ValueError("Your graphics card or this engine can't do that.")
        if whose == "ours":
            return self._start_job("engine", "Getting NVIDIA's files", lambda: self._get_nvidia(engine))
        path = self._pick("NVIDIA files (*.zip;*.dll)")
        if path:
            self._start_job("engine", "Copying your NVIDIA files", lambda: nvidia.take(path, os.path.dirname(engine["exe"])))

    def _get_nvidia(self, engine, path=None, name=None, value=None):
        text = "Downloading NVIDIA's files"
        self._say(text, 0, 0)
        nvidia.get(self._root, os.path.dirname(engine["exe"]), lambda done, total: self._say(text, done, total), self._cancel)
        if path:
            config.write_engine(path, name, value)

    def _keys_file(self):
        self._free()
        path = engines.keys_file(engines.chosen(self._root))
        if not path or not os.path.isfile(path):
            raise ValueError("This engine has no key file yet. It makes one on its first start.")
        return path

    @_answer
    def set_key(self, button, key):
        controls.set_key(self._keys_file(), button, key)

    @_answer
    def reset_keys(self):
        controls.reset(self._keys_file())

    @_answer
    def set_dead(self, side, value):
        controls.set_dead(self._keys_file(), side, value)

    @_answer
    def backup_now(self):
        self._free()
        engine = engines.chosen(self._root)
        if not saves.backup(self._root, engine, engines.user_dir(engine)):
            raise ValueError("There are no NHL 24 saves with this engine yet.")

    @_answer
    def restore(self, name):
        with self._lock:
            self._free()
            engine = engines.chosen(self._root)
            saves.restore(self._root, engine, engines.user_dir(engine), name)

    def _ready_facts(self):
        """What ready.check needs: read from this PC and from the server's last answer. Hashes are of files, never of anything personal."""
        engine, prefs = engines.chosen(self._root), config.load(self._root)
        have, mod = install.installed(self._game_dir()), mods.inside(self._mod_root())
        path = gameplay.of(self._mod_root()) if mod else None
        status, news = online.status(self._root), self._news
        launcher = ready.launcher_file()
        return {
            "game_ready": bool(have and have["ready"]), "running": bool(self._running()),
            "engine_ok": bool(engine["installed"] and online.one_play(self._root, engine)), "engine_version": engine["version"],
            "engine_hash": ready.sha256_of(engine["exe"]) if engine["installed"] else None,
            "launcher_version": __version__, "launcher_hash": ready.sha256_of(launcher) if launcher else None,
            "server": bool(status["server"]), "up": self._up, "news": news, "name": status["name"], "account": status.get("account"),
            "offline_pref": bool(prefs["online_off"]),
            "mod": mod, "mod_problem": self._mod_refused(mod) if mod and news else None,
            "gameplay_switch": bool(prefs["gameplay"]), "gameplay": gameplay.mark(path) if path else "",
            "edited": bool(self._edited()), "pro": bool(self._pro_kept()),
            "gfx": self._gfx_lines(),
            "gpu": (self._pc or {}).get("gpu_name"), "driver": pc.driver_version(), "driver_error": (prefs.get("last_run") or {}).get("driver")}

    def _gfx_lines(self):
        """[GFX-nnn] lines of the last run: from the engine's own log, else the launcher's copy of it. [] for engines without the codes."""
        engine, found = engines.chosen(self._root), []
        for path in (os.path.join(engines.user_dir(engine), "log", "shad_log.txt"), os.path.join(self._root, "logs", launch.LOG)):
            text = report.tail(path, 4_000_000)
            found = ready.gfx_lines(report.scrub(text, self._folders(), (online._server(self._root).get("server"),))) if text else []
            if found:
                break
        return found

    def _gfx_choice(self, width=None, height=None):
        engine = engines.chosen(self._root)
        path = engines.config_file(engine)
        now = config.read_engine(path) if path and engine["installed"] else None
        if not now:
            raise ValueError("Set up the game first: these settings belong to the game engine.")
        screen = (int(width), int(height)) if isinstance(width, (int, float)) and isinstance(height, (int, float)) and width > 0 and height > 0 else None
        return engine, path, now, gfxprofile.recommend(self._pc.get("gpu_name"), self._pc.get("vram"), screen, want=now["size"])

    @_answer
    def graphics_recommend(self, width=None, height=None):
        """What suits this card, next to what is set now. Changes nothing."""
        engine, path, now, rec = self._gfx_choice(width, height)
        return {**rec, "now": {k: now[k] for k in ("size", "upscale", "sharpen")}, "same": all(now[k] == rec[k] for k in ("size", "upscale", "sharpen"))}

    @_answer
    def graphics_apply(self, width=None, height=None):
        """Write the recommendation. The player changes anything on the Graphics tab afterwards. DLSS only when this engine and card can do it
        and NVIDIA's files are already there; else FSR. Frame cap, PS4 Pro mode and game memory are not touched."""
        self._free()
        engine, path, now, rec = self._gfx_choice(width, height)
        if "upscale" in engine["lacks"] or "size" in engine["lacks"]:
            raise ValueError("Change this in the engine itself.")
        can = self._nvidia(engine)
        if rec["upscale"] == "dlss" and not (can and can["dlss"] and can["here"]):
            rec = {**rec, "upscale": "fsr"}
        for name in ("size", "upscale", "sharpen"):
            config.write_engine(path, name, rec[name])
        return {"size": rec["size"], "upscale": rec["upscale"], "sharpen": rec["sharpen"]}

    @_answer
    def ready_check(self):
        """"Ready to test?": asks the server again, then lists what would stop two players meeting. Nothing is sent but the usual question."""
        self._ask_server()
        return ready.check(self._ready_facts())

    @_answer
    def make_report(self):
        state, engine = self.state(), engines.chosen(self._root)
        facts = {k: state[k] for k in ("version", "game", "pc", "last_run", "problem", "stable", "main_version")}
        check = ready.check(self._ready_facts())
        facts["pc"] = {**facts["pc"], "graphics_driver": pc.driver_version()}
        facts["graphics codes"] = self._gfx_lines() or "none (the engine writes none, or nothing was logged)"
        facts["ready to test"] = {"ready": check["ready"], "files": check["code"], "checks": [f"{i['level']}: {i['title']}: {i['text']}" for i in check["items"]]}
        facts["server said"] = {k: v for k, v in (self._news or {}).items() if k in ("open", "text", "mods", "own_rosters")} or None
        facts["engine"] = {k: state["engine"][k] for k in ("kind", "version", "settings", "shared", "installed")}
        facts["Ones Now and World of CHEL"] = state["chel"]
        facts["roster tools"] = {**state["tools"], "build": roster.known_build()}
        logs, user = os.path.join(self._root, "logs"), engines.user_dir(engine)
        prefs = config.load(self._root)
        files = {prefs.get(key) or name: os.path.join(logs, name) for key, name in (("log_name", launch.LOG), ("log_before", launch.LOG_PREVIOUS), ("", "roster-tools.log"))}
        if not state["engine"]["shared"]:          # the shared folder's log may be from another game
            files["engine.log"] = os.path.join(user, "log", "shad_log.txt")
        path = report.make(self._root, facts, files, self._folders(), online.status(self._root)["name"], hide=(online._server(self._root).get("server"),))
        if self._window:
            subprocess.Popen(["explorer", "/select,", path], creationflags=launch.NO_WINDOW)      # the file, ready to send
        return {"name": os.path.basename(path)}

    @_answer
    def set_rosters_aside(self):
        with self._lock:
            self._free()
            engine = engines.chosen(self._root)
            saves.set_rosters_aside(self._root, engine, engines.user_dir(engine))

    @_answer
    def open_link(self, name):
        if name not in LINKS:
            raise ValueError("ICEHOUSE doesn't know that page.")
        webbrowser.open(LINKS[name])

    @_answer
    def open(self, what):
        path = {"log": os.path.join(self._root, "logs", launch.LOG), "game": self._game_dir(),
                "licences": os.path.join(getattr(sys, "_MEIPASS", None) or os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "THIRD-PARTY.txt"),
                "saves": engines.user_dir(engines.chosen(self._root))}.get(what)
        if not path or not os.path.exists(path):
            raise ValueError("That is not there yet.")
        os.startfile(path)
