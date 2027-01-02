""""Ready to test?": what a tester can check on this PC before pressing Play online, and the one line that says which files they play with.

Two players only meet when the server sees the same mod, version and gameplay file from both (the server's matchmaking key). The game tells
them nothing when they don't, so this names the differences before the game starts. It reads this PC and the server's public answer
(GET /icehouse/online); nothing is sent. The server's address is never part of the result, so it can go into a report."""
import hashlib
import os
import re
import sys

HEX64 = re.compile(r"[0-9a-f]{64}")


def short(code):
    """The first 8 characters of a hash: enough for two players to read to each other."""
    return (code or "")[:8]


def sha256_of(path):
    try:
        with open(path, "rb") as f:
            return hashlib.file_digest(f, "sha256").hexdigest()
    except OSError:
        return None


def launcher_file():
    """This launcher's exe when it runs as one, else None."""
    return sys.executable if getattr(sys, "frozen", False) else None


def expected(news, mod):
    """The gameplay file code that the server says goes with this mod and version: a hash, or None when it does not say (older servers)."""
    for m in (news or {}).get("mods") or []:
        if mod and (m.get("name"), m.get("version")) == (mod["name"], mod["version"]) and HEX64.fullmatch(m.get("gameplay") or ""):
            return m["gameplay"]
    return None


def short_name(name):
    """"Center Ice mod" -> "Center Ice", as players say it."""
    return re.sub(r"\s+mod$", "", name or "", flags=re.I) or "the mod"


def unlike(news, mod, switch=True, brings=True):
    """How this game differs from what the server lets play with a mod: {"kind", "title", "text", "starts"}, or None when it doesn't.
    The server lists its mods, not who plays with which, so the text only says what is sure. starts: the game can still sign in.
    switch: the player has gameplay changes on. brings: the mod has gameplay values of its own."""
    listed = [m for m in (news or {}).get("mods") or [] if m.get("name") and m.get("version")]

    def said(kind, title, text, starts=True):
        return {"kind": kind, "title": title, "text": text, "starts": starts}

    searching = "The game won't tell you why: it just keeps searching."
    if not mod:
        if not listed:
            return None
        names = " or ".join(dict.fromkeys(short_name(m["name"]) for m in listed))
        return said("none", f"You're playing without {names}", f"You'll only meet players without it. {searching}")
    mine = short_name(mod["name"])
    if not any((m["name"], m["version"]) == (mod["name"], mod["version"]) for m in listed):
        if not listed:
            return said("closed", "No mods online right now", f"You have {mine} {mod['version']}, and the server takes no mods at the moment. Your game starts offline.", False)
        same = [m["version"] for m in listed if m["name"] == mod["name"]]
        if not same:
            return said("other", f"{mine} doesn't work online here",
                        f"Online play uses {' or '.join(short_name(m['name']) + ' ' + m['version'] for m in listed)}. With {mine} your game starts offline.", False)
        numbers = [[int(n) for n in re.findall(r"\d+", v)] for v in (mod["version"], *same)]
        older = numbers[0] < max(numbers[1:])
        return said("older" if older else "newer", f"Your {mine} is {'older' if older else 'newer'} than the server's",
                    f"You have {mod['version']}, and online play uses {' or '.join(same)}. With yours your game starts offline.", False)
    code, want = mod.get("gameplay") or "", expected(news, mod)
    if not code and (brings or want):
        if not switch:
            return said("off", f"{mine}'s gameplay changes are off", f"You'll only meet players who also switched them off. {searching}")
        return said("broken", f"{mine}'s gameplay file is missing or damaged", f"You won't meet players who have it. Put {mine} in again to get it back. {searching}")
    if want and want != code:
        return said("changed", "Your gameplay values are different",
                    f"Your gameplay file is {short(code)}, and the server expects {short(want)}. You won't meet players who have that one. Put {mine} in again to get it. {searching}")
    return None


GFX = re.compile(r"\[GFX-(\d{3})\][^\r\n]*")
FAULTS = {"101": "the graphics device was lost", "201": "the card ran out of graphics memory", "202": "the card can't use a picture format the game asked for",
          "301": "the texture cache was cleaning up heavily"}
MOST_GFX = 12


def gfx_lines(text):
    """The [GFX-nnn] lines an engine with the graphics codes writes to its log, first occurrence of each line, at most a dozen, newest kept.
    [] for an engine that writes none (every engine before change 275): nothing then says the run was fine or not."""
    seen = []
    for m in GFX.finditer(text or ""):
        line = " ".join(m.group(0).split())[:220]
        if line not in seen:
            seen.append(line)
    return seen[-MOST_GFX:]


def signature(f):
    """One line for a tester to read to the other player, and for the top of a report."""
    mod = f.get("mod")
    files = f"{mod['name']} {mod['version']}, gameplay {short(f.get('gameplay')) or 'none'}" if mod else "no mod"
    return (f"{files}; engine {f.get('engine_version') or '?'} {short(f.get('engine_hash'))}; launcher {f.get('launcher_version') or '?'} "
            f"{short(f.get('launcher_hash'))}; roster edits {'yes' if f.get('edited') else 'no'}; PS4 Pro mode {'on' if f.get('pro') else 'off'}")


def check(f):
    """f: plain facts from api._ready_facts. Returns {"ready", "items": [{"level": ok|warn|bad, "title", "text"}], "code"}.
    bad: online play will not pair or start; warn: worth knowing, does not stop a match."""
    items = []

    def add(level, title, text):
        items.append({"level": level, "title": title, "text": text})

    news, mod = f.get("news"), f.get("mod")
    if not f.get("game_ready"):
        add("bad", "Game", "NHL 24 1.60 is not installed yet.")
    elif f.get("running"):
        add("warn", "Game", "NHL 24 is running now. Close it and check again before the next match.")
    else:
        add("ok", "Game", "NHL 24 1.60 is installed and closed.")
    if not f.get("engine_ok"):
        add("bad", "Engine", "The online engine (nhl24pc) is not there or too old. See the About tab.")
    else:
        add("ok", "Engine", f"nhl24pc {f.get('engine_version')} ({short(f.get('engine_hash'))}).")
    if not f.get("server"):
        add("bad", "Server", "This launcher has no server in it. Use the test package you were sent.")
    elif f.get("up") is False:
        add("bad", "Server", "The server does not answer. It may be restarting. Wait a minute and check again, or your internet or firewall blocks it.")
    elif news and news.get("open") is False:
        add("bad", "Server", "Online play is closed for now." + (f" The server says: {news['text']}" if news.get("text") else ""))
    elif f.get("up") is None:
        add("warn", "Server", "Not asked yet. Press Check again.")
    else:
        add("ok", "Server", "Answers and is open." + (f" It says: {news['text']}" if news and news.get("text") else ""))
    if not f.get("name") and not f.get("account"):
        add("bad", "Player name", "Save your player name on this tab first.")
    else:
        add("ok", "Player name", "Set.")
    if f.get("offline_pref"):
        add("bad", "Offline switch", 'Turn off "Always start offline" on this tab, or Play will not sign in.')
    if mod:
        code, want = f.get("gameplay") or "", expected(news, mod)
        if f.get("mod_problem"):
            add("bad", "Game files", f"{f['mod_problem'][:1].upper()}{f['mod_problem'][1:]}. See the Mods tab.")
        elif not mod.get("whole"):
            add("bad", "Game files", "The mod package is only half installed. Finish or remove it on the Mods tab.")
        elif not f.get("gameplay_switch") or not code:
            add("bad", "Game files", f"{mod['name']} {mod['version']} is in, but its gameplay file is not used. Players with the file never meet players without it. "
                                    "Switch gameplay changes on on the Mods tab, or remove the mod.")
        elif want and want != code:
            add("bad", "Game files", f"Your gameplay file ({short(code)}) is not the one the server expects ({short(want)}). "
                                    "You will not be paired with other testers. Put the mod in again from the Mods tab.")
        elif want:
            add("ok", "Game files", f"{mod['name']} {mod['version']}, gameplay file {short(code)}: the server expects exactly this one.")
        else:
            add("ok", "Game files", f"{mod['name']} {mod['version']}, gameplay file {short(code)}. The server does not say which file it expects, "
                                    "so read this code to the other player: the two must be the same.")
    else:
        none = unlike(news, None)
        add("warn" if none else "ok", "Game files", f"{none['title']}. {none['text']}" if none else "No mod. The other player must not have one either.")
    if f.get("edited") and not (news or {}).get("own_rosters"):
        add("bad", "Roster", "Your game has roster edits. Put back the game's roster on the Roster tab: both players need the same one.")
    elif f.get("edited"):
        add("warn", "Roster", "You have roster edits. Online the game takes the server's roster, and yours is back afterwards.")
    else:
        add("ok", "Roster", "The game's own roster, no edits.")
    if f.get("pro"):
        add("warn", "PS4 Pro mode", "On. It was tested online, but both players should use the same setting, and it lowers the frame rate in a match.")
    faults = sorted({c for line in f.get("gfx") or [] for c in [line[5:8]] if c in FAULTS})
    if faults:
        add("warn", "Graphics codes", "Your last run logged: " + "; ".join(f"GFX-{c} ({FAULTS[c]})" for c in faults)
            + ". Send a report if it happens again. The Graphics tab has recommended settings for your card.")
    elif f.get("gfx"):
        add("ok", "Graphics codes", f"Your last run logged {len(f['gfx'])} graphics line(s), none of them a fault.")
    if f.get("driver_error"):
        add("warn", "Graphics driver", f"Windows logged graphics driver errors in your last run ({f['driver_error']}). "
                                        "Update the driver, and include a report if the game closes again.")
    else:
        add("ok", "Graphics", f"{f.get('gpu') or 'Graphics card not read'}" + (f", driver {f['driver']}" if f.get("driver") else "") + ".")
    return {"ready": not any(i["level"] == "bad" for i in items), "items": items, "code": signature(f)}
