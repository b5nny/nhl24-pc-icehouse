"""The player's account, with a stand-in for the server's account service."""
import hashlib
import json
import os
import time

import pytest

from conftest import wait
from icehouse import account, config, crosscrease, online
from test_online import _nothing_else_runs, kit, main, modded, ran  # noqa: F401  (fixtures)

WHERE, CA, ME = {"server": "192.0.2.9"}, "certificate", "a" * 32
NEWS = online.news                               # the real one: _nothing_else_runs replaces it


class Service:
    def __init__(self):
        self.asked, self.n, self.fail, self.lasts = [], 0, None, 6 * 3600

    def __call__(self, url, body, token=None, ca=None):
        if url == crosscrease.ID_SERVICE:
            return 200, {"ticket": body["id"] + ".nhl24-icehouse." + json.loads(body["payload"])["account"]}
        assert url.startswith("https://192.0.2.9:10443/account/v1/") and ca and token is None and body["client"] == 1
        what = url.rsplit("/", 1)[1]
        self.asked.append((what, body))
        if self.fail:
            return self.fail
        if what == "logout":
            return 200, {}
        self.n += 1
        now = int(time.time())
        return 200, {"username": "Har-bor", "account_id": 1, "psn_account_id": 2 ** 63 + 5, "refresh_token": f"r{self.n}" * 20,
                     "refresh_expires": now + 86400, "session_token": f"s{self.n}" * 12, "session_expires": now + self.lasts}


@pytest.fixture
def service(monkeypatch):
    s = Service()
    for work in (account.sign_in, account.sign_out, account.fresh):
        monkeypatch.setattr(work, "__defaults__", (*work.__defaults__[:-1], s))
    return s


@pytest.fixture
def me(tmp_path, monkeypatch):
    path = tmp_path / "crosscrease-id.json"
    path.write_text(json.dumps({"id": ME, "secret": "b" * 64, "name": "Har-bor"}))
    monkeypatch.setattr(crosscrease, "identity_file", lambda: path)
    return path


@pytest.fixture
def open_accounts(ready, root, main, service, me, monkeypatch):
    says = {"open": True, "text": "", "accounts": {"needed": False}}
    monkeypatch.setattr(online, "news", lambda root: says)
    monkeypatch.setattr(online, "tell", lambda root, mod: None)
    os.makedirs(os.path.join(root, "online"), exist_ok=True)
    with open(os.path.join(root, "online", "ca.crt"), "w") as f:
        f.write(CA)
    ready.online_look()
    return says


def signed(main):
    return config.read_json(os.path.join(main, "icehouse_online.json"))


def play(ready):
    assert ready.play() == {}
    wait(lambda: ready.state()["last_run"] and not ready.state()["running"])
    return ready._signed


def test_what_stays_on_this_pc(root, service, me):
    os.makedirs(root, exist_ok=True)
    account.sign_in(root, WHERE, CA, me)
    assert service.asked == [("crosscrease-login", {"ticket": ME + ".nhl24-icehouse." + crosscrease.here(ME), "name": "Har-bor", "client": 1})]
    text = open(os.path.join(root, "online", account.FILE)).read()
    assert not any(secret in text for secret in ("Har-bor", "r1r1", "s1s1", ME))
    assert account.load(root, "192.0.2.9")["username"] == "Har-bor" and account.load(root, "192.0.2.8") is None and account.load(root, "") is None
    with open(os.path.join(root, "online", account.FILE), "w") as f:
        f.write('{"locked": "AAAA"}')
    assert account.load(root, "192.0.2.9") is None


def test_nothing_is_asked_without_a_certificate_or_an_id(root, service, me, tmp_path):
    for ca, path in ((None, me), (CA, tmp_path / "no")):
        with pytest.raises(ValueError):
            account.sign_in(root, WHERE, ca, path)
    assert service.asked == []


def test_another_id_on_this_pc_is_another_player(root, service, me):
    os.makedirs(root, exist_ok=True)
    account.sign_in(root, WHERE, CA, me)
    me.rename(str(me) + ".away")                                                     # signed out of CrossCrease: this server still knows the player
    assert account.fresh(root, WHERE, CA, me)["id"] == ME
    me.write_text(json.dumps({"id": "c" * 32, "secret": "b" * 64}))
    with pytest.raises(account.Refused):
        account.fresh(root, WHERE, CA, me)
    assert account.load(root, "192.0.2.9") is None


def test_the_token_is_renewed_only_when_it_has_to_be(root, service, me, monkeypatch):
    os.makedirs(root, exist_ok=True)
    assert account.fresh(root, WHERE, CA, me) is None
    account.sign_in(root, WHERE, CA, me)
    assert account.fresh(root, WHERE, CA, me)["session_token"] == "s1" * 12 and len(service.asked) == 1
    real = time.time
    monkeypatch.setattr(account.time, "time", lambda: real() + 2 * 3600)
    assert account.fresh(root, WHERE, CA, me)["session_token"] == "s2" * 12 and service.asked[1][1]["refresh_token"] == "r1" * 20
    monkeypatch.setattr(account.time, "time", lambda: real() + 4 * 3600)
    service.fail = 503, {"error": "The configured HTTPS service did not answer."}
    assert account.fresh(root, WHERE, CA, me)["session_token"] == "s2" * 12            # still good for a while
    monkeypatch.setattr(account.time, "time", lambda: real() + 7 * 3600)
    with pytest.raises(ValueError):
        account.fresh(root, WHERE, CA, me)
    assert account.load(root, "192.0.2.9")                                           # no answer is no reason to sign out
    service.fail = 401, {"error": "session_expired"}
    with pytest.raises(account.Refused):
        account.fresh(root, WHERE, CA, me)
    assert account.load(root, "192.0.2.9") is None


def test_a_strange_answer_is_not_kept(root, service, me):
    os.makedirs(root, exist_ok=True)
    good = service("https://192.0.2.9:10443/account/v1/crosscrease-login", {"client": 1}, None, CA)[1]
    for change in ({"username": "<b>"}, {"session_token": "a b"}, {"psn_account_id": -1}, {"psn_account_id": "5"}, {"session_expires": None}):
        service.fail = 200, {**good, **change}
        with pytest.raises(ValueError):
            account.sign_in(root, WHERE, CA, me)
    assert account.load(root, "192.0.2.9") is None


def test_accounts_are_hidden_until_the_server_and_the_launcher_have_them(ready, root, main, service, monkeypatch):
    assert ready.state()["online"]["accounts"] is False
    assert "not open" in ready.account_sign_in()["error"]
    monkeypatch.setattr(online, "news", lambda root: {"open": True, "text": "", "accounts": {"needed": False}})
    ready.online_look()
    assert ready.state()["online"]["accounts"] is False and service.asked == []     # no certificate


def test_the_news_about_accounts(root, monkeypatch):
    for says, heard in (({}, None), ({"accounts": 1}, None), ({"accounts": True}, {"needed": False}),
                        ({"accounts": True, "account_needed": True}, {"needed": True})):
        monkeypatch.setattr(online, "_asked", lambda *a: {"icehouse_online": 1, "open": True, **says})
        assert NEWS(root).get("accounts") == heard


def test_the_game_signs_in_with_the_account(ready, root, main, open_accounts, service):
    assert play(ready)["on"] and signed(main)["session_token"] == ""                 # without an account as before
    assert ready.account_sign_in() == {}
    s = ready.state()["online"]
    assert (s["name"], s["account"], s["accounts"]) == ("Har-bor", True, True) and "Sign out first" in ready.online_name("Other")["error"]
    assert play(ready) == {"on": True, "why": None}
    now = signed(main)
    assert (now["username"], now["session_token"], now["account_id"]) == ("Har-bor", "s1" * 12, 2 ** 63 + 5) and "refresh_token" not in now
    assert "s1s1" not in json.dumps(ready.state())
    assert ready.account_sign_out() == {} and service.asked[-1][0] == "logout"
    assert not signed(main).get("session_token") and ready.state()["online"]["account"] is False
    assert play(ready)["on"] and signed(main)["session_token"] == "" and signed(main)["account_id"] == 0


def test_the_server_asks_for_a_name_or_an_invite(ready, root, main, open_accounts, service):
    for code, ask in (("username_taken", "name"), ("name_needed", "name"), ("invalid_username", "name"), ("invite_invalid", "invite"), ("ticket_invalid", None)):
        service.fail = 400, {"error": code}
        said = ready.account_sign_in()
        assert said["ask"] == ask and said["error"]
    service.fail = None
    assert ready.account_sign_in(" Other ", " AB-12 ") == {}
    assert (service.asked[-1][1]["name"], service.asked[-1][1]["invite"]) == ("Other", "AB-12")


def test_a_refused_account_starts_offline_and_says_why(ready, root, main, open_accounts, service):
    service.lasts = 60
    ready.account_sign_in()
    service.fail = 403, {"error": "account_disabled"}
    assert play(ready) == {"on": False, "why": "this account is closed. Ask the person who runs the server"}
    assert not os.path.exists(os.path.join(main, "icehouse_online.json")) and ready.state()["online"]["account"] is False


def test_a_server_that_needs_accounts(ready, root, main, open_accounts, service):
    open_accounts["accounts"]["needed"] = True
    assert "needs an account" in play(ready)["why"]
    ready.account_sign_in()
    assert play(ready)["on"]


class CrossCrease:
    """Their service, for a password and Discord."""
    def __init__(self):
        self.password, self.discord, self.asked, self.polls, self.says = False, "", [], 0, None

    def __call__(self, url, body, token=None, ca=None):
        assert url == crosscrease.ID_SERVICE and token is None and ca is None            # never our server
        data = json.loads(body["payload"]) if "payload" in body else body
        self.asked.append(data)
        if data["op"] == "state":
            return 200, {"self": {"hasPassword": self.password, "discord": self.discord}, "friends": []}
        if data["op"] == "password":
            assert data["old"] == ""
            self.password = True
            return 200, {"ok": True, "secret": "b" * 64}
        if data["op"] == "discord_connect":
            self.poll = data["poll"]
            return 200, {"state": "s" * 32, "url": self.says or "https://discord.com/oauth2/authorize?state=s", "expires": 1}
        assert data["op"] == "discord_poll" and hashlib.sha256(data["poll"].encode()).hexdigest() == self.poll and "id" not in body
        self.polls += 1
        return [(200, {"pending": True}), (503, {"error": "busy"}), (200, {"connected": "Har-bor"})][min(self.polls, 3) - 1]


@pytest.fixture
def theirs(monkeypatch):
    s = CrossCrease()
    for work in (crosscrease.safety, crosscrease.first_password, crosscrease.discord):
        monkeypatch.setattr(work, "__defaults__", (s,))
    return s


def test_a_first_password_goes_only_to_crosscrease(root, ready, open_accounts, theirs, me):
    assert "Sign in" in ready.account_safety()["error"] and "Sign in" in ready.account_password("long enough")["error"] and not theirs.asked     # not before accounts are open and in use
    assert ready.account_sign_in() == {} and ready.account_safety() == {"password": False, "discord": ""}
    before = me.read_bytes()
    for bad in ("short", "x" * 129, "with a\nline", None):
        assert "8 to 128" in ready.account_password(bad)["error"]
    assert ready.account_password("correct horse 9") == {} and ready.account_safety()["password"] is True and me.read_bytes() == before
    assert "has a password already" in ready.account_password("another one 9")["error"]
    assert sum(a["op"] == "password" for a in theirs.asked) == 1
    for folder, _, names in os.walk(root):
        for n in names:
            with open(os.path.join(folder, n), "rb") as f:
                assert b"correct horse" not in f.read(), n
    assert "correct horse" not in json.dumps(ready.state())
    me.write_text(json.dumps({"id": "c" * 32, "secret": "b" * 64}))
    assert "another CrossCrease ID" in ready.account_password("long enough")["error"]


def test_discord_is_connected_in_the_browser(theirs, me):
    shown = []
    assert crosscrease.discord(me, shown.append, lambda s: False) == "Har-bor" and theirs.polls == 3
    assert shown == ["https://discord.com/oauth2/authorize?state=s"] and theirs.poll not in json.dumps(shown)
    assert crosscrease.discord(me, shown.append, lambda s: True) is None                 # the player gave up
    theirs.says = "https://discord.com.example/oauth2/authorize?"
    with pytest.raises(ValueError, match="no sense"):
        crosscrease.discord(me, shown.append, lambda s: False)
    assert len(shown) == 2


def test_the_suggestion_is_made_once(ready, open_accounts):
    assert ready.state()["online"]["safety_asked"] is False
    assert ready.set_pref("safety_asked", True) == {} and ready.state()["online"]["safety_asked"] is True
