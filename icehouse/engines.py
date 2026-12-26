"""The engines that can run the game. nhl24pc is ours to install and update; the others belong to the player.

An engine is a dict {"id", "kind", "exe"}. Everything that differs between kinds is in KINDS and the functions below;
the rest of the launcher never looks at an exe name."""
import ntpath
import os
import shutil
import stat
import zipfile

from . import config

MAIN = "nhl24pc"
KINDS = {
    "nhl24pc": {"name": "nhl24pc", "exes": ("nhl24.exe",), "patch": True},
    "icehouse": {"name": "ICEHOUSE build", "exes": ("nhl24_new.exe",), "patch": True},
    "shadps4": {"name": "shadPS4", "exes": ("shadps4.exe",), "patch": False, "lacks": ("smooth", "stable", "diag")},
}
KEEP = ("config.json", "input_config")      # the player's own files in user\: an update never replaces them


def main_folder(root):
    return os.path.join(root, "engines", MAIN)


def main_exe(root):
    return os.path.join(main_folder(root), "nhl24.exe")


def kind_of(exe):
    name = ntpath.basename(exe).lower()
    return next((k for k, v in KINDS.items() if name in v["exes"]), "shadps4")


def find_exe(path):
    """The engine's exe for a folder or an exe the player picked. ICEHOUSE's folder may hold both exes: its own wins."""
    if os.path.isfile(path):
        return path if path.lower().endswith(".exe") else None
    for kind in ("icehouse", "nhl24pc", "shadps4"):
        for name in KINDS[kind]["exes"]:
            exe = os.path.join(path, name)
            if os.path.isfile(exe):
                return exe
    return None


def listing(root):
    """Every engine: the main one first (installed or not), then the ones the player added."""
    prefs = config.load(root)
    out = [{"id": MAIN, "kind": MAIN, "exe": main_exe(root), "version": prefs.get("engine_version"), "own": False}]
    for e in prefs.get("engines") or []:
        if isinstance(e, dict) and e.get("exe") and e.get("kind") in KINDS:
            out.append({"id": e["exe"], "kind": e["kind"], "exe": e["exe"], "version": None, "own": True})
    for e in out:
        e["lacks"] = list(KINDS[e["kind"]].get("lacks", ()))       # settings the page hides for this kind
        e["installed"] = os.path.isfile(e["exe"])
        e["name"] = KINDS[e["kind"]]["name"] + (f" v{e['version']}" if e["version"] else "")
        if e["own"]:
            e["name"] += f" ({os.path.basename(os.path.dirname(e['exe']))})"
    return out


def chosen(root):
    want = config.load(root).get("engine", MAIN)
    engines = listing(root)
    return next((e for e in engines if e["id"] == want), engines[0])


def add(root, path):
    """Remember an engine of the player's. Nothing in its folder is touched."""
    exe = find_exe(path)
    if not exe:
        raise ValueError("No engine found there. Pick the folder with nhl24_new.exe, nhl24.exe or shadPS4.exe.")
    exe = os.path.abspath(exe)
    if os.path.normcase(exe) == os.path.normcase(main_exe(root)):
        config.update(root, engine=MAIN)
        return MAIN
    known = [e for e in config.load(root).get("engines") or [] if isinstance(e, dict)
             and os.path.normcase(e.get("exe") or "") != os.path.normcase(exe)]
    config.update(root, engines=known + [{"kind": kind_of(exe), "exe": exe}], engine=exe)
    return exe


def beside(engine):
    """This engine has its own user\\ folder beside its exe (the ones we install always get one)."""
    return not engine["own"] or os.path.isdir(os.path.join(os.path.dirname(engine["exe"]), "user"))


def user_dir(engine):
    """Where this engine keeps saves and settings: user\\ beside its exe, else the shared shadPS4 folder."""
    if beside(engine):
        return os.path.join(os.path.dirname(engine["exe"]), "user")
    return os.path.join(os.environ.get("APPDATA") or os.path.expanduser("~"), "shadPS4")


def config_file(engine):
    """The settings file that the launcher may change; None for an engine of the player's that has none of its own (the
    shared shadPS4 folder belongs to other games too)."""
    path = os.path.join(user_dir(engine), "config.json")
    return path if not engine["own"] or beside(engine) and os.path.isfile(path) else None


def keys_file(engine):
    """The engine's key file, under the same rule as its settings. It uses one file for every game unless told otherwise."""
    settings = config_file(engine)
    if not settings:
        return None
    return os.path.join(user_dir(engine), "input_config", "default.ini")


def command(engine, eboot, patch=None):
    """The engine started with a game does not load its own NHL 24 patch file by itself, so it is named too."""
    args = [engine["exe"], "--game", eboot]
    patch = patch or os.path.join(user_dir(engine), "patches", "nhl24.xml")
    if KINDS[engine["kind"]]["patch"] and os.path.isfile(patch):
        args += ["--patch", patch]
    return args


def environment(engine, prefs):
    """The variables this engine gets. Stable mode (nhl24pc's NHLPORT_READBACK_DRAIN) waits for the GPU."""
    env = dict(os.environ)
    for name, variable in (("stable", "NHLPORT_READBACK_DRAIN"), ("diag", "NHLPORT_DIAG")):
        if prefs.get(name) and name not in KINDS[engine["kind"]].get("lacks", ()):
            env[variable] = "1"
    return env


def exe_names(root):
    names = {n for k in KINDS.values() for n in k["exes"]}
    return names | {os.path.basename(e["exe"]).lower() for e in listing(root)}


# ---- installing nhl24pc --------------------------------------------------------------------------------------------
def members(z):
    """The files of the zip, relative to the folder that holds nhl24.exe. Refuses paths that leave it."""
    infos = [i for i in z.infolist() if not i.is_dir()]
    names = [i.filename.replace("\\", "/") for i in infos]
    base = next((n[:-len("nhl24.exe")] for n in sorted(names, key=len) if n.lower().split("/")[-1] == "nhl24.exe"), None)
    if base is None:
        raise ValueError("The download has no nhl24.exe.")
    out = []
    for info, name in zip(infos, names):
        if not name.startswith(base):
            continue
        rel = name[len(base):]
        parts = rel.split("/")
        if stat.S_ISLNK(info.external_attr >> 16) or ".." in parts or "" in parts or any(":" in p for p in parts):
            raise ValueError("The download holds a file with a bad path.")
        out.append((info, rel))
    return out


def install(root, zip_path, version):
    """Put a checked nhl24pc zip into engines\\nhl24pc. Program files are replaced; the player's saves, settings and keys
    stay. It is unpacked beside the old version first, so a full disk or a damaged zip changes nothing."""
    target, new = main_folder(root), main_folder(root) + ".new"
    settings = os.path.join(target, "user", "config.json")
    first = not os.path.exists(settings)
    shutil.rmtree(new, ignore_errors=True)
    try:
        with zipfile.ZipFile(zip_path) as z:
            files = members(z)
            for info, rel in files:
                path = os.path.join(new, *rel.split("/"))
                os.makedirs(os.path.dirname(path), exist_ok=True)
                with z.open(info) as src, open(path, "wb") as dst:
                    shutil.copyfileobj(src, dst, 1024 * 1024)
        # nhl24.exe last: while it is missing or old, the version on record stays the old one
        for _, rel in sorted(files, key=lambda m: m[1].lower() == "nhl24.exe"):
            parts = rel.split("/")
            path = os.path.join(target, *parts)
            mine = parts[0].lower() == "user" and len(parts) > 1 and parts[1].lower() in KEEP
            if mine and os.path.exists(path):
                continue
            os.makedirs(os.path.dirname(path), exist_ok=True)
            os.replace(os.path.join(new, *parts), path)
        os.makedirs(os.path.join(target, "user"), exist_ok=True)
        for name, value in config.FIRST if first else ():
            config.write_engine(settings, name, value)
    finally:
        shutil.rmtree(new, ignore_errors=True)
    config.update(root, engine_version=version.lstrip("v"))
