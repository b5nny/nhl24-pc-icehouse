import json
import threading

import pytest

from conftest import wait
from icehouse import config, online, pings
from test_online import says  # noqa: F401

NEWS = online.news                               # the real one: _nothing_else_runs replaces it

WEST, EAST = {"name": "west", "host": "192.0.2.10"}, {"name": "east", "host": "192.0.2.11"}


def test_only_relays_that_make_sense(root, says):
    def news(relays):
        says["body"] = json.dumps({"icehouse_online": 1, "open": True, **relays}).encode()
        return NEWS(root)
    assert news({"relays": [WEST, EAST]})["relays"] == {"west": "192.0.2.10", "east": "192.0.2.11"}
    for wrong in ({}, {"relays": []}, {"relays": "west"}, {"relays": {"west": "192.0.2.10"}}, {"relays": [5, {}, {"name": "west"}]},
                  {"relays": [{**WEST, "host": "relay.example"}, {**WEST, "host": 7}, {**WEST, "name": "a b"}, {**WEST, "name": "home"}, {**WEST, "name": "x" * 21}]}):
        assert "relays" not in news(wrong)
    assert len(news({"relays": [{**WEST, "name": f"r{i}"} for i in range(40)]})["relays"]) == 15


@pytest.mark.parametrize("answers, ms", [([62, 60, 71, 60, 90], 60), ([None, None, 81, None, None], 81), ([0, 0, 0, 0, 0], 1), ([None] * 5, None),
                                         ([1400] * 5, None), ([OSError()] * 5, None)])
def test_the_lowest_of_five(monkeypatch, answers, ms):
    monkeypatch.setattr(pings, "APART_S", 0)
    left = list(answers)

    def send(host):
        a = left.pop(0)
        if isinstance(a, Exception):
            raise a
        return a
    assert pings.lowest("192.0.2.10", send) == ms and not left


def test_nothing_is_measured_without_relays_and_nothing_waits(monkeypatch):
    go, asked = threading.Event(), []
    monkeypatch.setattr(pings, "lowest", lambda host: asked.append(host) or go.wait(5) and {"192.0.2.9": 62, "192.0.2.10": 28}.get(host))
    p = pings.Pings()
    p.look("192.0.2.9", {})
    p.look("server.example", {"west": "192.0.2.10"})
    assert not asked
    both = {"west": "192.0.2.10", "east": "192.0.2.11"}
    p.look("192.0.2.9", both)
    assert p.known() == {}                                 # still measuring: nobody waits for it
    p.look("192.0.2.9", both)
    go.set()
    wait(lambda: p.known())
    assert p.known() == {"home": 62, "west": 28} and sorted(asked) == ["192.0.2.10", "192.0.2.11", "192.0.2.9"]     # east does not answer
    p.look("192.0.2.9", both)
    assert len(asked) == 3                                 # not again so soon
    p.look("192.0.2.9", {})
    assert p.known() == {}                                 # the relays were switched off


def test_relays_come_and_go(monkeypatch):
    go, answers = threading.Event(), {"192.0.2.9": 62, "192.0.2.10": 28, "192.0.2.12": 75, "192.0.2.13": 30}
    go.set()
    monkeypatch.setattr(pings, "lowest", lambda host: go.wait(5) and answers.get(host))
    p = pings.Pings()
    p.look("192.0.2.9", {"west": "192.0.2.10", "east": "192.0.2.11"})
    wait(lambda: p.known() == {"home": 62, "west": 28})            # east froze
    go.clear()
    p.look("192.0.2.9", {"west": "192.0.2.10", "east2": "192.0.2.12"})
    assert p.known() == {"home": 62, "west": 28}                   # a Play meanwhile still tells these
    go.set()
    wait(lambda: p.known() == {"home": 62, "west": 28, "east2": 75})
    go.clear()
    p.look("192.0.2.9", {"west": "192.0.2.13"})                    # another machine under the old name; east2 is switched off
    assert p.known() == {"home": 62}
    go.set()
    wait(lambda: p.known() == {"home": 62, "west": 30})


def test_the_server_hears_the_pings_and_the_page_no_address(ready, root, says, monkeypatch):
    monkeypatch.setattr(pings, "lowest", lambda host: 28 if host == "192.0.2.10" else 62)
    monkeypatch.setattr(online, "_server", lambda root: {**online.SERVER, "server": "192.0.2.9"})
    monkeypatch.setattr(online, "reach", lambda root: True)
    monkeypatch.setattr(online, "news", lambda root: {"open": True, "text": "", "mods": [], "relays": {"west": "192.0.2.10"}})
    told = []
    monkeypatch.setattr(online, "tell", lambda root, mod, **more: told.append(more))
    ready.online_look()
    wait(lambda: ready._pings.known())
    ready._tell(None)
    assert told == [{"ms": {"home": 62, "west": 28}}]
    assert "192.0.2.10" not in json.dumps(ready.state())


def test_what_is_sent(root, says):
    config.update(root, online_name="Har-bor")
    says["body"] = b'{"icehouse_game": 1, "ok": true}'
    assert online.tell(root, None, ms={"home": 62, "west": 28}) is None and says["told"][1]["pings"] == {"home": 62, "west": 28}
    assert online.tell(root, None, ms={}) is None and "pings" not in says["told"][1]


def test_windows_answers_itself():
    assert pings.echo("127.0.0.1") in range(0, 50)
