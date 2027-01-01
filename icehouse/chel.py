"""Switches for Ones Now and World of CHEL: patches of the running game that the player turns on, on the Multiplayer tab. They are not in
the source: they come from a file beside the launcher or in our exe, and without it there are no switches. All are off at first."""
import os
import sys
import xml.etree.ElementTree as ET

from . import config

FILE, OUT = "chel-patches.xml", "nhl24-with-chel.xml"
SWITCHES = {                        # the name in the settings -> the ones in the file, all or none
    "ones_now": ("Ice House: Unlock Ones Now arenas", "Ice House: Unlock Ones Now players"),
    "chel_tutorials": ("Ice House: Skip World of CHEL tutorials",),
    "hut_cpu": ("Ice House: HUT Rivals and Champions against the computer",)}
LOCAL = {"hut_cpu"}                 # for tests with a server on this PC: real two-player Rivals needs the game as it is


def _blocks(root, local):
    """The patches in the file, a list for each name in the settings. `local`: the launcher's server is on this PC."""
    for path in (os.path.join(root, "mods", FILE), os.path.join(getattr(sys, "_MEIPASS", None) or root, FILE)):
        try:
            found = {block.get("Name"): block for block in ET.parse(path).getroot().iter("Metadata")}
        except (OSError, SyntaxError):
            continue
        return {name: [found[t] for t in titles] for name, titles in SWITCHES.items()
                if (local or name not in LOCAL) and all(t in found for t in titles)}
    return {}


def there(root, local=False):
    return list(_blocks(root, local))


def _writes(block):
    """(version of the game, first byte, the one after the last) of everything it writes."""
    for line in block.iter("Line"):
        kind, value = line.get("Type"), (line.get("Value") or "").removeprefix("0x")
        size = 1 if kind == "byte" else len(value.replace(" ", "")) // 2 if kind == "bytes" else 8
        at = int(line.get("Address") or "0", 16)
        yield block.get("AppVer"), at, at + max(size, 1)


def _clash(one, others):
    return any((v is None or w is None or v == w) and a < d and c < b for v, a, b in one for w, c, d in others)


def add(root, prefs, patch, local=False):
    """The patch file for this start with the player's switches in it, and the switches that are left out. `patch` itself is not changed.
    A switch that wants a place that is already taken, by a fix or by the mod, is left out."""
    chosen = {name: blocks for name, blocks in _blocks(root, local).items() if prefs.get(name)}
    if not chosen or not patch:
        return patch, list(chosen)
    try:
        tree = ET.parse(patch).getroot()
        taken = [w for block in tree.iter("Metadata") if block.get("isEnabled") != "false" for w in _writes(block)]
        out = []
        for name, blocks in chosen.items():
            if _clash([w for block in blocks for w in _writes(block)], taken):
                out.append(name)
                continue
            for block in blocks:
                block.set("isEnabled", "true")
                tree.append(block)
        path = os.path.join(os.path.dirname(patch), OUT)
        config.write_text(path, '<?xml version="1.0" encoding="utf-8"?>\n' + ET.tostring(tree, encoding="unicode") + "\n")
    except (OSError, SyntaxError, ValueError):             # a file that can't be read is no reason not to play
        return patch, list(chosen)
    return path, out
