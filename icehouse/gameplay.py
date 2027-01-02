"""A mod's gameplay values: patches of the running game in its own user\\patches\\nhl24.xml. The engine takes one patch file, so with the
switch on (Mods tab) it gets one that holds its own patches and the mod's. Neither file is changed."""
import hashlib
import os
import xml.etree.ElementTree as ET

from . import config, mods

FILE = os.path.join("user", "patches", "nhl24.xml")
BOTH = "nhl24-with-mod.xml"


def _places(block):
    """Which bytes of which version of the game it writes."""
    return {(block.get("AppVer"), (line.get("Address") or "").lower()) for line in block.iter("Line")}


def of(root):
    """The patch file of the mod in this game, or None."""
    path = os.path.join(root, FILE)
    return path if brings(root) and os.path.isfile(path) else None


def brings(root):
    """The mod in this game comes with gameplay values, whether its file is still there or not."""
    now = mods.inside(root)
    return bool(now and now["whole"] and any(p.replace("/", "\\").lower() == FILE.replace("/", "\\") for p in now["files"]))


def mark(mod):
    """The SHA-256 of the mod's patch file, so two players can be compared; "" when the engine can't use the file."""
    try:
        with open(mod, "rb") as f:
            data = f.read()
        ET.fromstring(data)
    except (OSError, SyntaxError):
        return ""
    return hashlib.sha256(data).hexdigest()


def join(own, mod):
    """Write both into one file beside the engine's own; returns its path. Where both want the same place, the engine's own counts:
    those are fixes that keep the game running."""
    tree = ET.parse(own)
    ours = tree.getroot()
    taken = set().union(*map(_places, ours.iter("Metadata")))
    for block in ET.parse(mod).getroot().iter("Metadata"):
        if not _places(block) & taken:
            ours.append(block)
    path = os.path.join(os.path.dirname(own), BOTH)
    config.write_text(path, '<?xml version="1.0" encoding="utf-8"?>\n' + ET.tostring(ours, encoding="unicode") + "\n")
    return path
