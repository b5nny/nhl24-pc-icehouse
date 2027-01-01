"""How far this PC is from the server and from its relays, so that the server can pick the best way for a match. It is measured in the
background while the launcher is open; starting the game never waits for it. The relays' addresses are never shown, kept or logged."""
import ctypes
import ipaddress
import re
import threading
import time

TRIES, WAIT_MS, APART_S = 5, 1000, .2
FRESH_S = 600                           # measured again when older
SITES = 15                              # and the server itself: it takes 16


def sites(value):
    """The server's list as {name: address}; what makes no sense is left out."""
    found = {}
    for r in value if isinstance(value, list) else ():
        if isinstance(r, dict) and isinstance(r.get("name"), str) and re.fullmatch(r"[A-Za-z0-9]{1,20}", r["name"]) and r["name"] != "home" \
                and ipv4(r.get("host")) and len(found) < SITES:
            found[r["name"]] = r["host"]
    return found


def ipv4(host):
    try:
        return isinstance(host, str) and bool(ipaddress.IPv4Address(host))
    except ValueError:
        return False


class _Reply(ctypes.Structure):         # the start of Windows' ICMP_ECHO_REPLY
    _fields_ = [("address", ctypes.c_uint32), ("status", ctypes.c_uint32), ("ms", ctypes.c_uint32)]


def echo(host, wait_ms=WAIT_MS):
    """One ping by Windows itself, which needs no administrator rights. Milliseconds, or None without an answer."""
    icmp = ctypes.WinDLL("iphlpapi")
    icmp.IcmpCreateFile.restype = ctypes.c_void_p
    icmp.IcmpCloseHandle.argtypes = (ctypes.c_void_p,)
    icmp.IcmpSendEcho.argtypes = (ctypes.c_void_p, ctypes.c_uint32, ctypes.c_char_p, ctypes.c_uint16, ctypes.c_void_p,
                                  ctypes.c_void_p, ctypes.c_uint32, ctypes.c_uint32)
    handle = icmp.IcmpCreateFile()
    if handle in (None, ctypes.c_void_p(-1).value):
        return None
    try:
        data, answer = b"ICEHOUSE" * 4, ctypes.create_string_buffer(256)
        where = int.from_bytes(ipaddress.IPv4Address(host).packed, "little")
        if not icmp.IcmpSendEcho(handle, where, data, len(data), None, answer, len(answer), wait_ms):
            return None
        reply = _Reply.from_buffer(answer)
        return reply.ms if reply.status == 0 else None
    finally:
        icmp.IcmpCloseHandle(handle)


def lowest(host, send=None):
    """The best of a few tries as the server takes it: a whole number from 1 to 1000. None without an answer."""
    got = []
    for i in range(TRIES):
        if i:
            time.sleep(APART_S)
        try:
            ms = (send or echo)(host)
        except (OSError, AttributeError, ValueError):
            ms = None
        if ms is not None and ms <= 1000:
            got.append(max(1, int(ms)))
    return min(got, default=None)


class Pings:
    def __init__(self):
        self._lock, self._busy, self._of, self._at, self._ms = threading.Lock(), False, None, 0, {}

    def look(self, home, relays):
        """Measure in the background, all sites at once, when there are relays and the last numbers are old or of other sites."""
        targets = {"home": home, **relays} if relays and ipv4(home) else None
        with self._lock:
            if targets != self._of:
                was = self._of or {}                   # a relay came or went: what is known of the others still counts
                self._ms = {name: ms for name, ms in self._ms.items() if targets and targets.get(name) == was.get(name)}
                self._of, self._at = targets, 0
            if not targets or self._busy or self._at and time.monotonic() - self._at < FRESH_S:
                return
            self._busy = True
        threading.Thread(target=self._measure, args=(targets,), daemon=True).start()

    def _measure(self, targets):
        found = {}

        def one(name, host):
            ms = lowest(host)
            if ms is not None:
                found[name] = ms
        try:
            each = [threading.Thread(target=one, args=t, daemon=True) for t in targets.items()]
            for t in each:
                t.start()
            for t in each:
                t.join()
        finally:
            with self._lock:
                self._busy = False
                if targets == self._of:
                    self._ms, self._at = found, time.monotonic()

    def known(self):
        """{site: milliseconds} as far as it is known now; empty without relays."""
        with self._lock:
            return dict(self._ms)
