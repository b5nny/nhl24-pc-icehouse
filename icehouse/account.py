"""The player's account on the Ice House server. It is their CrossCrease ID: the launcher gets a ticket from CrossCrease, the server has it
checked there, and gives back its own tokens. So there is no password here, and later starts don't need CrossCrease.
What stays on this PC (online\\account.json) is the server's token to stay signed in, locked to this Windows user."""
import base64
import ctypes
import json
import os
import re
import time

from . import config, crosscrease

FILE, CLIENT = "account.json", 1
NAME = re.compile(r"[A-Za-z0-9_-]{3,16}")
NO_CA = "This launcher has no certificate for the server, so it can't sign you in safely."
TOKEN = re.compile(r"[A-Za-z0-9_-]{20,128}")
FRESH = 5 * 3600                    # a token that lasts this long is good for the next game: the server gives six hours
WHY = {"session_expired": "You are signed out. Sign in again.", "account_disabled": "This account is closed. Ask the person who runs the server.",
       "username_taken": "Another player here has this name. Choose another one.",
       "invalid_username": "A player name has 3 to 16 letters, digits, _ or -.", "name_needed": "Choose a player name for this server.",
       "invite_invalid": "This server needs an invite code. Ask the person who runs it.",
       "ticket_invalid": "CrossCrease did not confirm your sign-in. Try again.", "crosscrease_down": "CrossCrease does not answer. Try again later.",
       "update_required": "Update the launcher first.", "rate_limited": "Too many tries. Wait five minutes."}


ASK = {"username_taken": "name", "invalid_username": "name", "name_needed": "name", "invite_invalid": "invite"}      # what the player can type then


class Refused(ValueError):
    """The server answered, and it said no."""
    ask = None


class _Blob(ctypes.Structure):
    _fields_ = [("size", ctypes.c_uint32), ("data", ctypes.c_void_p)]


def _windows(work, data):
    """CryptProtectData or CryptUnprotectData: only this Windows user on this PC can undo the first."""
    crypt, kernel = ctypes.WinDLL("crypt32", use_last_error=True), ctypes.WinDLL("kernel32")
    kernel.LocalFree.argtypes = (ctypes.c_void_p,)
    raw, out = ctypes.create_string_buffer(data, len(data)), _Blob()
    if not getattr(crypt, work)(ctypes.byref(_Blob(len(data), ctypes.cast(raw, ctypes.c_void_p))), None, None, None, None, 1, ctypes.byref(out)):
        raise OSError(ctypes.get_last_error(), "Windows could not lock or unlock your sign-in")
    try:
        return ctypes.string_at(out.data, out.size)
    finally:
        kernel.LocalFree(out.data)


def _path(root):
    return os.path.join(root, "online", FILE)


def load(root, address):
    """The account that is signed in on this server, or None. The sign-in of one server is never used for another."""
    try:
        with open(_path(root), encoding="utf-8") as f:
            kept = json.load(f)
        data = json.loads(_windows("CryptUnprotectData", base64.b64decode(kept["locked"])))
    except (OSError, ValueError, KeyError, TypeError):
        return None
    return data if isinstance(data, dict) and address and data.get("server") == address else None


def _keep(root, address, answer, identity):
    names = ("username", "psn_account_id", "refresh_token", "refresh_expires", "session_token", "session_expires")
    data = {"server": address, "id": identity, **{n: answer.get(n) for n in names}}
    if (not NAME.fullmatch(str(data["username"])) or not all(TOKEN.fullmatch(str(data[n])) for n in ("refresh_token", "session_token"))
            or not all(type(data[n]) is int and 0 < data[n] < 2 ** 64 for n in ("psn_account_id", "refresh_expires", "session_expires"))):
        raise ValueError("The server's answer makes no sense.")
    os.makedirs(os.path.dirname(_path(root)), exist_ok=True)
    config.write_json(_path(root), {"locked": base64.b64encode(_windows("CryptProtectData", json.dumps(data).encode())).decode()})
    return data


def forget(root):
    if os.path.exists(_path(root)):
        os.remove(_path(root))


def _ask(server, ca, endpoint, fields, transport):
    if not ca:
        raise ValueError(NO_CA)
    status, answer = transport(f"https://{server['server']}:{int(server.get('account_port', 10443))}/account/v1/{endpoint}",
                               {**fields, "client": CLIENT}, None, ca)
    if status == 200:
        return answer
    if answer.get("error") in WHY:
        no = Refused(WHY[answer["error"]])
        no.ask = ASK.get(answer["error"])
        raise no
    raise ValueError("The server's accounts don't answer. Try again later.")


def sign_in(root, server, ca, identity_file, name="", invite="", transport=crosscrease.post):
    """name is for a player who is new on this server. For one it knows, it keeps the name from before."""
    if not ca:
        raise ValueError(NO_CA)                 # before CrossCrease is asked for anything
    identity, ticket = crosscrease.ticket(identity_file, transport)
    _keep(root, server["server"], _ask(server, ca, "crosscrease-login", {"ticket": ticket, "name": name or crosscrease.name(identity_file), **({"invite": invite} if invite else {})}, transport), identity)


def sign_out(root, server, ca, transport=crosscrease.post):
    mine = load(root, server["server"])
    forget(root)                                # signed out here, whatever the server says
    if mine:
        try:
            _ask(server, ca, "logout", {"refresh_token": mine["refresh_token"]}, transport)
        except ValueError:
            pass


def fresh(root, server, ca, identity_file, transport=crosscrease.post):
    """The account with a token that lasts for the next game; None when nobody is signed in. The server swaps the token to stay signed in
    each time, so it is only asked when it has to be."""
    mine, now = load(root, server["server"]), time.time()
    if mine and crosscrease.current(identity_file) not in (None, mine["id"]):
        forget(root)
        raise Refused("There is another CrossCrease ID on this PC now. Sign in again.")
    if not mine or mine["session_expires"] - now > FRESH:
        return mine
    try:
        return _keep(root, server["server"], _ask(server, ca, "refresh", {"refresh_token": mine["refresh_token"]}, transport), mine["id"])
    except Refused:
        forget(root)
        raise
    except ValueError:
        if mine["session_expires"] - now > 3600:       # no answer: what we have is still good for a while
            return mine
        raise
