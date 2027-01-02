"""CrossCrease from the launcher: the ID on this PC proves who the player is, and friends and chat go straight to their service."""
import datetime
import hashlib
import hmac
import http.client
import json
import os
import re
import secrets
import ssl
import time
import urllib.error
import urllib.request
from pathlib import Path

ID_SERVICE = "https://net.crosscrease.com/v1"
GAME = "nhl24-icehouse"             # our game id there; "nhl24" is kept for a server of CrossCrease's own
PUBLIC = "https://crosscrease.com/dashboard/api/public/matches?page=0"      # the list on their website; no sign-in, nothing about this PC
FRIENDS = ("state", "search", "players", "request", "cancel_request", "respond", "remove", "block", "unblock", "send", "challenge_respond")
NO_CHECK_TIME = 0x200000            # X509_V_FLAG_NO_CHECK_TIME of OpenSSL; Python's ssl has no name for it
NO_ID = "Sign in to CrossCreaseNet on this PC first."


def identity_file():
    """The CrossCrease ID of this Windows user. Every CrossCrease game and launcher uses this one file."""
    folder = os.environ.get("APPDATA") if os.name == "nt" else os.environ.get("XDG_CONFIG_HOME") or Path.home() / ".config"
    return Path(folder or Path.home() / "AppData" / "Roaming") / "CrossCrease" / "crosscrease-id.json"


class _InDate(ssl.SSLSocket):
    """NO_CHECK_TIME leaves out the dates of every certificate. Those of the server's own are looked at here, before anything is sent."""
    def do_handshake(self, *args, **kwargs):
        super().do_handshake(*args, **kwargs)
        own = self.getpeercert()
        if not own or not ssl.cert_time_to_seconds(own["notBefore"]) <= time.time() <= ssl.cert_time_to_seconds(own["notAfter"]):
            raise ssl.SSLCertVerificationError("the server's certificate is out of date")


class _NoRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        return None


def post(url, body, token=None, ca=None, most=65536):
    """ca: the text of the only certificate to trust; without it, Windows' own."""
    context = ssl.create_default_context(cadata=ca or None)
    if ca:                              # it signs nothing but Ice House servers, and those have no name of their own: they are an address
        context.check_hostname = False
        context.verify_flags &= ~getattr(ssl, "VERIFY_X509_STRICT", 0)
        context.verify_flags |= NO_CHECK_TIME       # the game wants this authority as EA made it, and its dates ended in 2020. The signature still
        context.sslsocket_class = _InDate           # counts, and so do the dates of the server's own certificate
    opener = urllib.request.build_opener(
        urllib.request.ProxyHandler({}), _NoRedirect(),
        urllib.request.HTTPSHandler(context=context))
    headers = {"Content-Type": "application/json"}
    if token:
        headers["Authorization"] = "Bearer " + token
    request = urllib.request.Request(url, json.dumps(body).encode(), headers, method="POST")
    try:
        response = opener.open(request, timeout=5)
    except urllib.error.HTTPError as exc:
        response = exc
    except OSError:
        return 503, {"error": "The configured HTTPS service did not answer."}
    with response:
        try:
            data = response.read(most + 1)
            if len(data) > most:
                raise ValueError
            value = json.loads(data)
            if not isinstance(value, dict):
                raise ValueError
        except (ValueError, OSError):
            return 502, {"error": "Unexpected response from the configured service."}
        return response.code, value


def _identity(path):
    """(id, secret) of the CrossCrease ID on this PC, or None. The secret signs requests and is never sent."""
    try:
        with Path(path).open("rb") as file:
            raw = file.read(8193)
        if len(raw) > 8192:
            raise ValueError
        data = json.loads(raw)
        identity, secret = data["id"], data["secret"]
        if not re.fullmatch(r"[0-9a-f]{32}", identity) or not re.fullmatch(r"[0-9a-f]{64}", secret):
            raise ValueError
    except (OSError, ValueError, KeyError, TypeError):
        return None
    return identity, secret


def there(path):
    return _identity(path) is not None


def _signed(mine, data):
    """A player request as docs/PROTOCOL.md of crosscrease-id has it. The rid is new each time: a request counts once."""
    payload = json.dumps({**data, "rid": secrets.token_hex(16)}, separators=(",", ":"))
    now = int(time.time())
    text = "\n".join(("crosscrease-id-v1", str(now), payload)).encode()
    return {"id": mine[0], "time": now, "payload": payload, "signature": hmac.new(mine[1].encode(), text, hashlib.sha256).hexdigest()}


def _why(status, answer, other):
    if answer.get("clock") is not None:
        return "The clock of this PC is wrong. Set it to the right time in Windows, then try again."
    if status == 401 and answer.get("signedOut"):
        return NO_ID
    return other


def ask(identity_file, op, fields=None, transport=post):
    """Friends and chat: from this PC straight to CrossCrease, signed with this PC's secret. The Ice House server never sees them, and
    this needs no Ice House account. Returns (status, answer)."""
    if op not in FRIENDS:
        raise ValueError("Not a friends request.")
    mine = _identity(identity_file)
    if not mine:
        return 401, {"error": NO_ID}
    data = {**(fields or {}), "op": op}
    if op == "send":
        data.setdefault("nonce", secrets.token_hex(16))
    if op == "players":                                 # only looking: never says that this launcher is open, nor which games are here
        data = {"op": op, "offset": data.get("offset", 0)}
        status, answer = transport(ID_SERVICE, _signed(mine, data), most=1 << 21)       # its first page also names every linked game account
        answer.pop("linked", None)
    else:
        status, answer = transport(ID_SERVICE, _signed(mine, data))
    if op == "send" and status == 503:                  # the same nonce: a message that did arrive is not stored twice
        status, answer = transport(ID_SERVICE, _signed(mine, data))
    if status != 200:
        answer = {**answer, "error": _why(status, answer, answer.get("error") or "CrossCrease did not take this request.")}
    return status, answer


SHOWN_S = 15                        # as their launcher does (docs/PROTOCOL.md); they forget a launcher after 45 seconds


def show(identity_file, on, transport=post):
    """Tell CrossCrease that this launcher is open, so that the player is seen online there, or that it is not any more. Says nothing about
    the game or this PC. Returns the status. The far offset leaves their list of all players out of the answer."""
    mine = _identity(identity_file)
    if not mine:
        return 401
    return transport(ID_SERVICE, _signed(mine, {"op": "players", "launcher": on, "offset": 1_000_000}), most=1 << 21)[0]


# A way back to the ID when this PC is lost: a password, or Discord. CrossCrease keeps it, and it goes there straight from this PC. Only what
# leaves the PC's secret as it is: changing a password gives it a new one, and that is for the CrossCrease launcher, whose file it is in.
HAS_ONE = "Your CrossCrease ID has a password already. You can change it in the CrossCrease launcher."


def _own(identity_file, data, transport):
    mine = _identity(identity_file)
    if not mine:
        raise ValueError(NO_ID)
    status, answer = transport(ID_SERVICE, _signed(mine, data))
    if status != 200:
        raise ValueError(_why(status, answer, "CrossCrease does not answer. Try again later." if status == 502 else answer.get("error") or "CrossCrease did not take this request."))
    return answer


def safety(identity_file, transport=post):
    """{"password": bool, "discord": the name there or ""}: what this ID has for getting back in."""
    me = _own(identity_file, {"op": "state"}, transport).get("self")
    if not isinstance(me, dict) or not isinstance(me.get("hasPassword"), bool):
        raise ValueError("CrossCrease's answer makes no sense.")
    return {"password": me["hasPassword"], "discord": _short(me.get("discord"))}


def first_password(identity_file, new, transport=post):
    """The first password of this ID. It is not kept, logged or sent anywhere else."""
    if not isinstance(new, str) or not 8 <= len(new) <= 128 or any(ord(c) < 32 or ord(c) == 127 for c in new):
        raise ValueError("A password has 8 to 128 characters.")
    if safety(identity_file, transport)["password"]:
        raise ValueError(HAS_ONE)
    _own(identity_file, {"op": "password", "old": "", "new": new}, transport)


def discord(identity_file, show, wait, transport=post):
    """Connects Discord to this ID. show(url) opens the page in the browser; wait(seconds) is True when the player gives up. Returns the
    name there, or None. Only this PC has the secret that collects the answer; CrossCrease tells us nothing but the name."""
    poll = secrets.token_hex(32)
    said = _own(identity_file, {"op": "discord_connect", "poll": hashlib.sha256(poll.encode()).hexdigest()}, transport)
    state, url = said.get("state"), said.get("url")
    if not isinstance(state, str) or not isinstance(url, str) or not url.startswith("https://discord.com/oauth2/authorize?"):
        raise ValueError("CrossCrease's answer makes no sense.")
    show(url)
    until = time.monotonic() + 600
    while time.monotonic() < until:
        if wait(2):
            return None
        status, answer = transport(ID_SERVICE, {"op": "discord_poll", "state": state, "poll": poll})
        if status == 200 and isinstance(answer.get("connected"), str):
            return _short(answer["connected"]) or "Discord"
        if status not in (200, 429, 502, 503):               # a moment without an answer is no reason to stop
            raise ValueError(answer.get("error") or "Discord was not connected.")
    raise ValueError("That took too long. Start again.")


def _public():
    request = urllib.request.Request(PUBLIC, headers={"Accept": "application/json", "User-Agent": "NHL24-Icehouse-launcher"})
    with urllib.request.urlopen(request, timeout=8) as answer:
        raw = answer.read(1 << 20)
    return json.loads(raw)


def matches(get=_public):
    """The matches that are played on CrossCrease's servers now, as their website shows them (the shape is online.live's). None: no answer."""
    try:
        data, found = get(), []
        for g in data["games"]:
            game = re.fullmatch(r"nhl(\d\d)", g["game"])
            for m in g["live"] if game else ():
                one = {"game": f"NHL {game[1]}", "period": "", "clock": "", "mode": _short(m.get("mode"))}
                for side, s in zip(("home", "away"), [*(m.get("sides") or []), {}, {}]):
                    names = [_short(p) for p in s.get("players") or [] if isinstance(p, str)][:6]
                    one[side], one[side + "_team"], one[side + "_score"] = ", ".join(names), _short(s.get("team")), s.get("score")
                score = one.pop("home_score"), one.pop("away_score")
                one["score"] = list(score) if all(type(n) is int and 0 <= n <= 99 for n in score) else None
                one["seconds"] = _since(m.get("startedAt")) if m.get("state") != "starting" else 0
                found.append(one)
    except (OSError, ValueError, KeyError, TypeError, AttributeError, RecursionError, http.client.HTTPException):
        return None
    return sorted(found, key=lambda m: -m["seconds"])[:50]


def _short(text):
    return " ".join("".join(c if c.isprintable() else " " for c in text).split())[:24] if isinstance(text, str) else ""


def _since(text):
    try:
        t = datetime.datetime.fromisoformat(text)
        return min(86400, max(0, int(time.time() - (t if t.tzinfo else t.replace(tzinfo=datetime.timezone.utc)).timestamp())))
    except (TypeError, ValueError):
        return 0


def here(identity):
    """What our server calls this player. It makes the same from the ticket, and never keeps the ID."""
    return hashlib.sha256(f"{GAME}:{identity}".encode()).hexdigest()[:40]


def name(identity_file):
    """The player's CrossCrease name as this PC has it, or ""."""
    try:
        said = json.loads(Path(identity_file).read_bytes()[:8193])["name"]
    except (OSError, ValueError, KeyError, TypeError):
        return ""
    return said if isinstance(said, str) else ""


def ticket(identity_file, transport=post):
    """(the ID on this PC, a ticket for our server). CrossCrease signs it, it works once and for two minutes, and only our server can use it.
    The account in it is made from the ID, so the same player has the same account on every PC. The secret stays here."""
    mine = _identity(identity_file)
    if not mine:
        raise ValueError(NO_ID)
    status, answer = transport(ID_SERVICE, _signed(mine, {"op": "ticket", "game": GAME, "account": here(mine[0])}))
    value = answer.get("ticket")
    if status != 200:
        raise ValueError(_why(status, answer, "CrossCrease does not answer. Try again later." if status in (502, 503) else answer.get("error") or "CrossCrease did not sign you in."))
    if not isinstance(value, str) or not 1 <= len(value) <= 260 or not value.startswith(mine[0] + "."):
        raise ValueError("CrossCrease's answer makes no sense.")
    return mine[0], value


def current(identity_file):
    """The ID on this PC now, or None."""
    return (_identity(identity_file) or (None,))[0]
