"""CrossCrease from the launcher, with a stand-in for their service."""
import hashlib
import hmac
import json
import os
import ssl
import threading
import time

import pytest

from icehouse import api, crosscrease, online



@pytest.fixture
def identity(tmp_path):
    path = tmp_path / "crosscrease-id.json"
    path.write_text(json.dumps({"id": "a" * 32, "secret": "b" * 64}))
    return path


def test_a_ticket_proves_who_the_player_is(identity):
    asked = []

    def service(url, body, token=None, ca=None):
        asked.append((url, body))
        return 200, {"ticket": "a" * 32 + ".nhl24-icehouse.rest"}
    assert crosscrease.ticket(identity, service) == ("a" * 32, "a" * 32 + ".nhl24-icehouse.rest")
    (url, body), = asked
    want = json.loads(body["payload"])
    assert url == crosscrease.ID_SERVICE and (want["op"], want["game"], want["account"]) == ("ticket", "nhl24-icehouse", hashlib.sha256(b"nhl24-icehouse:" + b"a" * 32).hexdigest()[:40])
    assert "b" * 64 not in json.dumps(body)                                       # the secret goes nowhere


@pytest.mark.parametrize("answer, says", [((200, {"ticket": "c" * 32 + ".x"}), "no sense"), ((200, {}), "no sense"), ((200, {"ticket": 5}), "no sense"),
                                          ((503, {"error": "x"}), "does not answer"), ((401, {"signedOut": True}), "Sign in"),
                                          ((401, {"clock": 5}), "clock"), ((429, {"error": "Slow down."}), "Slow down")])
def test_no_ticket(identity, answer, says):
    with pytest.raises(ValueError, match=says):
        crosscrease.ticket(identity, lambda *a: answer)


def test_without_an_id_on_this_pc(tmp_path):
    for text in (None, "no", "{}", json.dumps({"id": "x", "secret": "y"})):
        if text is not None:
            (tmp_path / "id").write_text(text)
        assert crosscrease.current(tmp_path / "id") is None
        with pytest.raises(ValueError):
            crosscrease.ticket(tmp_path / "id", None)


def test_friends_go_straight_to_crosscrease(identity):
    asked = []

    def service(url, body, token=None, ca_file=None):
        asked.append((url, body, token))
        return (503, {"error": "busy"}) if len(asked) == 1 else (200, {"ok": True})
    assert crosscrease.ask(identity, "send", {"peer": "c" * 32, "text": "Hi", "op": "ticket"}, transport=service) == (200, {"ok": True})
    one, two = (json.loads(body["payload"]) for _, body, _ in asked)
    assert {url for url, *_ in asked} == {crosscrease.ID_SERVICE} and {token for *_, token in asked} == {None}
    assert one["op"] == "send" and one["nonce"] == two["nonce"] and one["rid"] != two["rid"]           # sent once, however often it is tried
    assert "b" * 64 not in json.dumps([body for _, body, _ in asked])                                 # the secret goes nowhere
    body = asked[0][1]
    text = f"crosscrease-id-v1\n{body['time']}\n{body['payload']}".encode()
    assert body["signature"] == hmac.new(b"b" * 64, text, hashlib.sha256).hexdigest()


@pytest.mark.parametrize("answer, says", [((401, {"error": "x", "clock": 1800000000}), "clock"), ((401, {"error": "x", "signedOut": True}), "Sign in to CrossCreaseNet"),
                                          ((429, {"error": "Please wait a moment."}), "Please wait a moment."), ((400, {}), "did not take")])
def test_what_the_player_reads_when_it_fails(identity, answer, says):
    status, got = crosscrease.ask(identity, "state", transport=lambda *a, **k: answer)
    assert status == answer[0] and says in got["error"]


def test_only_friends_requests_and_only_with_an_id(identity, tmp_path):
    for op in ("ticket", "password", "signout", "challenge"):
        with pytest.raises(ValueError):
            crosscrease.ask(identity, op)
    assert crosscrease.ask(tmp_path / "none", "state", transport=None) == (401, {"error": crosscrease.NO_ID})


def test_the_friends_page_opens_with_the_server(launcher, identity, monkeypatch):
    asked, news = [], {"open": True, "text": ""}
    monkeypatch.setattr(online, "reach", lambda root: news is not None)
    monkeypatch.setattr(online, "news", lambda root: news)
    monkeypatch.setattr(api.crosscrease, "identity_file", lambda: identity)
    monkeypatch.setattr(api.crosscrease, "ask", lambda *a: asked.append(a) or (200, {"friends": []}))
    launcher.online_look()
    assert launcher.state()["friends"] == {"on": False, "id": True, "shown": False, "tell": True}
    assert "not open" in launcher.friends("state")["error"] and asked == []
    news = {**news, "crosscrease": True}
    launcher.online_look()
    assert launcher.state()["friends"]["on"] and launcher.friends("state", {"after": 3}) == {"friends": []}
    assert asked == [(identity, "state", {"after": 3})]
    news = None                                                            # friends don't need the Ice House server
    launcher.online_look()
    assert launcher.state()["friends"]["on"]
    monkeypatch.setattr(api.crosscrease, "ask", lambda *a: (429, {"error": "Please wait a moment."}))
    assert launcher.friends("state") == {"error": "Please wait a moment."}
    identity.unlink()
    assert launcher.state()["friends"]["id"] is False


def test_the_list_of_all_players_only_looks(identity):
    said = []

    def service(url, body, most=0):
        said.append((json.loads(body["payload"]), most))
        return 200, {"online": [], "players": [], "registered": 2, "linked": [{"game": "nhl17", "name": "A"}]}
    status, got = crosscrease.ask(identity, "players", {"offset": 50, "launcher": True, "games": {}}, transport=service)
    assert status == 200 and got == {"online": [], "players": [], "registered": 2}
    data, most = said[0]
    data.pop("rid")
    assert data == {"op": "players", "offset": 50} and most > 1 << 20


def test_their_live_matches():
    says = {"games": [
        {"game": "nhl20", "live": [{"id": "5", "mode": "Online Versus", "state": "playing", "startedAt": "2020-01-01T00:00:00Z",
                                    "sides": [{"team": "TOR", "players": ["Har-bor"], "score": 2}, {"team": "MTL", "players": ["Shore", 5, "Third"], "score": 1}]}]},
        {"game": "nhl17", "live": [{"mode": "EASHL", "state": "starting", "startedAt": "x", "sides": [{"team": "BOS"}]}]},
        {"game": "nhl24-icehouse", "live": [{}]}, {"game": "nhl27", "live": []}], "results": [1]}
    first, second = crosscrease.matches(lambda: says)
    assert first == {"game": "NHL 20", "period": "", "clock": "", "mode": "Online Versus", "home": "Har-bor", "home_team": "TOR", "away": "Shore, Third", "away_team": "MTL",
                     "score": [2, 1], "seconds": 86400}
    assert (second["game"], second["home_team"], second["away"], second["score"], second["seconds"]) == ("NHL 17", "BOS", "", None, 0)
    for wrong in ({}, [], {"games": 5}, {"games": [{"game": "nhl20", "live": [5]}]}, {"games": [{"game": 5, "live": []}]}):
        assert crosscrease.matches(lambda: wrong) is None

    def down():
        raise OSError
    assert crosscrease.matches(down) is None


def test_seen_online_says_nothing_but_that(identity, tmp_path):
    said = []

    def service(url, body, most=0):
        said.append((url, json.loads(body["payload"])))
        return 200, {"online": []}
    assert crosscrease.show(identity, True, service) == crosscrease.show(identity, False, service) == 200
    for (url, data), on in zip(said, (True, False)):
        data.pop("rid")
        assert url == crosscrease.ID_SERVICE and data == {"op": "players", "launcher": on, "offset": 1_000_000}
    assert crosscrease.show(tmp_path / "none", True, service) == 401 and len(said) == 2


def test_seen_online_only_after_the_player_was_told(launcher, monkeypatch):
    said, step = [], threading.Semaphore(0)
    monkeypatch.setattr(api.crosscrease, "show", lambda path, on: said.append(on) or step.release() or 200)
    monkeypatch.setattr(api.crosscrease, "SHOWN_S", 0.05)
    launcher._shows = threading.Thread(target=launcher._show_online, daemon=True)
    launcher._shows.start()
    time.sleep(0.2)
    friends = launcher.state()["friends"]
    assert said == [] and friends["shown"] is False and friends["tell"] is True          # on by default, but nobody was told yet
    assert launcher.set_pref("cc_online", True) == {} and all(step.acquire(timeout=5) for _ in range(3))
    assert launcher.set_pref("cc_online", False) == {}
    until = time.monotonic() + 5
    while said[-1] and time.monotonic() < until:
        time.sleep(0.01)
    count = len(said)
    time.sleep(0.2)
    assert said[-1] is False and said.count(False) == 1 and len(said) == count          # said once, then silence
    friends = launcher.state()["friends"]
    assert friends["shown"] is False and friends["tell"] is False                         # switched off stays off, and is not asked again
    launcher.set_pref("cc_online", True)
    while said[-1] is False and time.monotonic() < until:
        time.sleep(0.01)
    launcher._finish()
    assert said[-1] is False and not launcher._shows.is_alive()


AUTHORITY = """-----BEGIN CERTIFICATE-----
MIIBZjCCAQygAwIBAgIUWBXY/fHzJNY/GR6In4OUIDu6ejkwCgYIKoZIzj0EAwIw
GTEXMBUGA1UEAwwOdGVzdCBhdXRob3JpdHkwHhcNMjcwMTAyMDExMzUwWhcNMjcw
MTAzMDExMzUwWjAZMRcwFQYDVQQDDA50ZXN0IGF1dGhvcml0eTBZMBMGByqGSM49
AgEGCCqGSM49AwEHA0IABGUQFZFFbbUa4yiClCN+0qk/fvA5pLN7J/SxrNv6rp8i
UTF4rN2V/gv4u8GivD/Qp67RNWGDryud5sEV6hgJqBKjMjAwMB0GA1UdDgQWBBQK
mT2/aakgqz/S1ZhO/U338fDoKzAPBgNVHRMBAf8EBTADAQH/MAoGCCqGSM49BAMC
A0gAMEUCIG5KrH5B/JPljU1GMuWdAgQ3Mw0KS3Y4Vi7GV8m/qEZIAiEAn2lvnwK9
BISNFz3sRHhF/XSOYZiPOVBYIEHk8OjMK3c=
-----END CERTIFICATE-----
"""                 # made for this test, valid for one day; its key is gone


def test_the_servers_authority_may_be_old_but_has_to_be_the_right_one(monkeypatch):
    """The authority that NHL 24 wants ended in 2020. Without this no player can sign in on a real server."""
    seen = []

    class Caught(crosscrease.urllib.request.HTTPSHandler):
        def __init__(self, context=None):
            seen.append(context)
            super().__init__(context=context)

        def https_open(self, req):
            raise OSError("nothing leaves this PC")
    monkeypatch.setattr(crosscrease.urllib.request, "HTTPSHandler", Caught)
    assert crosscrease.post("https://192.0.2.1:10443/", {}, ca=AUTHORITY)[0] == 503 and crosscrease.post(crosscrease.ID_SERVICE, {})[0] == 503
    ours, theirs = seen
    assert ours.verify_flags & crosscrease.NO_CHECK_TIME and ours.verify_mode == ssl.CERT_REQUIRED and len(ours.get_ca_certs()) == 1 and ours.sslsocket_class is crosscrease._InDate
    assert not theirs.verify_flags & crosscrease.NO_CHECK_TIME and theirs.verify_mode == ssl.CERT_REQUIRED and theirs.check_hostname and theirs.sslsocket_class is ssl.SSLSocket       # CrossCrease: as Windows does it
