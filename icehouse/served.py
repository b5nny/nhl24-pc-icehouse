"""The roster that the server gives every game online: which one it is, the match rules, and the list of what was changed in it.
The server's page and the list are described in docs/ONLINE-ROSTER.md. Nothing here changes the player's own game."""
import csv
import hashlib
import io
import os
import re
import threading

from . import online

PAGE, PAGE_MAX = "/icehouse/roster", 16384
LIST_MAX, ROWS_MAX = 4 << 20, 60000
HEAD = ["id", "name", "team", "field", "old", "new"]
FLAGS = ("lines", "ratings", "xfactors", "sticks")
SHOWN = 40                              # players at a time
NAMES = {"team": "Team", "skill_overall": "Overall", "c_overall": "Overall (base)", "c_potential": "Potential", "skill_skate": "Skating", "skill_shoot": "Shooting",
         "skill_puck": "Hands", "skill_sense": "Senses", "skill_defense": "Defense", "skill_physical": "Physical", "skill_control": "Control",
         "skill_athletics": "Athletics", "skill_reflex": "Reflexes", "c_wristshotpower": "Wrist shot power", "c_wristaccuracy": "Wrist shot accuracy",
         "c_slapshotpower": "Slap shot power", "c_slapaccuracy": "Slap shot accuracy", "c_fightingskill": "Fighting skill", "c_fighting": "Fighting",
         "c_faceoffs": "Faceoffs", "c_handeye": "Hand-eye", "c_discipline": "Discipline", "c_offawareness": "Offensive awareness",
         "c_defawareness": "Defensive awareness", "c_balance": "Balance", "c_stickchecking": "Stick checking", "c_durability": "Durability",
         "c_endurance": "Endurance", "c_acceleration": "Acceleration", "c_aggression": "Aggressiveness", "c_poise": "Poise", "c_agility": "Agility",
         "c_strength": "Strength", "c_puckcontrol": "Puck control", "c_speed": "Speed", "c_deking": "Deking", "c_shotblocking": "Shot blocking",
         "c_passing": "Passing", "c_bodychecking": "Body checking", "c_ssh": "Stick side high", "c_ssl": "Stick side low", "c_gsh": "Glove side high",
         "c_gsl": "Glove side low", "c_paddledown": "Paddle down", "c_consistency": "Consistency", "c_puckplayfrequency": "Puck playing frequency",
         "c_5hole": "Five hole", "c_positioning": "Positioning", "c_reboundcontrol": "Rebound control", "c_pokecheck": "Poke check",
         "c_shotrecover": "Shot recovery", "c_breakaway": "Breakaway", "c_vision": "Vision"}
ABILITY = re.compile(r"xsa[1-5]|xza")


def about(root):
    """{"rosters": [...], "rules": ... or None}, or None when the server does not say. It comes from outside: only what we know is taken."""
    data = online._asked(root, "GET", PAGE, most=PAGE_MAX)
    if data.get("icehouse_roster") != 1 or not isinstance(data.get("rosters"), list):
        return None
    found = []
    for r in data["rosters"][:20]:
        mod = r.get("mod", 0) if isinstance(r, dict) else 0
        if mod is not None and not (isinstance(mod, dict) and all(isinstance(mod.get(k), str) for k in ("name", "version"))) \
                or any(type(r.get(k)) is not bool for k in FLAGS) or not re.fullmatch(r"\d{4}-\d\d-\d\d", str(r.get("made")), re.A):
            continue
        one = {"mod": mod and {k: online._line(mod[k]) for k in ("name", "version")}, "made": r["made"], **{k: r[k] for k in FLAGS}, "list": None, "changed": 0}
        if isinstance(r.get("list"), str) and re.fullmatch(r"[0-9a-f]{16}", r["list"]) and online._count(r.get("changed"), ROWS_MAX):
            one.update(list=r["list"], changed=r["changed"])
        found.append(one)
    rules = data.get("rules")
    if isinstance(rules, dict) and isinstance(rules.get("list"), list) and type(rules.get("choose")) is bool:
        pairs = [[online._line(t)[:40] for t in p] for p in rules["list"][:30] if isinstance(p, list) and len(p) == 2 and all(isinstance(t, str) for t in p)]
        rules = {"choose": rules["choose"], "list": pairs} if pairs else None
    else:
        rules = None
    return {"rosters": found, "rules": rules}


def mine(said, mod):
    """The server's roster for this game: with exactly this mod and version, or without one. None when there is none."""
    want = mod and {"name": mod["name"], "version": mod["version"]}
    return next((r for r in (said or {}).get("rosters", ()) if r["mod"] == want), None)


def read(data):
    """The list of changes as [{"id", "name", "team", "changes": [(field, old, new)]}]. ValueError when it is not one."""
    lines = csv.reader(io.StringIO(data.decode("utf-8"), newline=""), strict=True)
    players, count = {}, 0
    try:
        if next(lines, None) != HEAD:
            raise ValueError("not a list of roster changes")
        for row in lines:
            count += 1
            if len(row) != len(HEAD) or count > ROWS_MAX:
                raise ValueError("not a list of roster changes")
            who, name, team, field, old, new = row
            good = r"[A-Za-z0-9 .-]{0,24}" if field == "team" else r"\d{1,6}"
            if not re.fullmatch(r"\d{1,9}", who, re.A) or not re.fullmatch(r"\w{1,40}", field, re.A) or not all(re.fullmatch(good, v, re.A) for v in (old, new)):
                raise ValueError("not a list of roster changes")
            p = players.setdefault(int(who), {"id": int(who), "name": online._line(name)[:60], "team": online._line(team)[:24], "changes": []})
            p["changes"].append((field, old, new) if field == "team" else (field, int(old), int(new)))
    except csv.Error as e:
        raise ValueError("not a list of roster changes") from e
    return list(players.values())


def values(players):
    """The list as the roster tools take it: the new values of every player. Moves are not in it, they need more than a number."""
    men = [{"id": p["id"], "name": p["name"], "set": {f: new for f, _, new in p["changes"] if f != "team"}} for p in players]
    return [m for m in men if m["set"]]


def _weight(p):
    of = {f: (a, b) for f, a, b in p["changes"]}
    a, b = of.get("skill_overall", (0, 0))
    return -abs(b - a), "team" not in of, -len(p["changes"]), p["name"], p["id"]


def shown(p):
    """One player as the page has it: the overall first, then the move, then the rest by name; X-Factors as one line."""
    of = {f: (a, b) for f, a, b in p["changes"]}
    items = [[NAMES[f], *map(str, of.pop(f))] for f in ("skill_overall", "team") if f in of]
    out = [f for f in of if ABILITY.fullmatch(f)]
    lost, got = sum(of[f][0] != 0 and of[f][1] == 0 for f in out), sum(of[f][1] != 0 for f in out)
    items += sorted([NAMES.get(f, f), *map(str, v)] for f, v in of.items() if f not in out)
    if out:
        items.append(["X-Factors", "", "changed" if got else f"{lost} off"])
    return {"id": p["id"], "name": p["name"] or f"Player {p['id']}", "team": p["team"], "items": items}


class Lists:
    """The lists of changes, each fetched once and kept in the launcher's online folder by the name the server gave it."""
    def __init__(self, root):
        self._root, self._lock, self._name, self._players = root, threading.Lock(), None, []

    def players(self, name):
        with self._lock:
            if name != self._name:
                folder = os.path.join(self._root, "online", "rosters")
                path = os.path.join(folder, name + ".csv")
                data = None
                if os.path.isfile(path) and os.path.getsize(path) <= LIST_MAX:
                    with open(path, "rb") as f:
                        data = f.read()
                if data is None or hashlib.sha256(data).hexdigest()[:16] != name:
                    data = online._body(self._root, "GET", f"{PAGE}/{name}", most=LIST_MAX)
                    if data is None or hashlib.sha256(data).hexdigest()[:16] != name:
                        raise ValueError("The list did not come through. Try again in a moment.")
                    players = read(data)
                    os.makedirs(folder, exist_ok=True)
                    for old in os.listdir(folder):
                        if re.fullmatch(r"[0-9a-f]{16}\.csv", old):
                            os.remove(os.path.join(folder, old))
                    with open(path, "wb") as f:                # half a file is noticed by its name, and fetched again
                        f.write(data)
                else:
                    players = read(data)
                self._name, self._players = name, sorted(players, key=_weight)
            return self._players

    def page(self, name, find="", most=SHOWN):
        words = str(find).casefold().split()[:6]
        hits = [p for p in self.players(name) if all(w in f"{p['name']} {p['team']}".casefold() for w in words)]
        most = min(max(int(most), 1), 2000)
        return {"total": len(hits), "players": [shown(p) for p in hits[:most]]}
