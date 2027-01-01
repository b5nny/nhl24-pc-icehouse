import hashlib
import json

import pytest

from icehouse import api, online, served
from test_online import says  # noqa: F401

CI = {"name": "Center Ice mod", "version": "2026.12.22"}
ONE = {"mod": CI, "made": "2026-12-31", "lines": True, "ratings": True, "xfactors": False, "sticks": False}
ROWS = (b"id,name,team,field,old,new\n7,Made Up,TOR,c_speed,85,86\n7,Made Up,TOR,skill_overall,80,81\n9,\"Else, Some\xc3\xb8ne\",BOS,skill_overall,90,85\n"
        b"9,\"Else, Some\xc3\xb8ne\",BOS,team,MTL,BOS\n9,\"Else, Some\xc3\xb8ne\",BOS,xsa1,12,0\n9,\"Else, Some\xc3\xb8ne\",BOS,xza,3,0\n")
NAME = hashlib.sha256(ROWS).hexdigest()[:16]


def page(**more):
    return json.dumps({"icehouse_roster": 1, "rosters": [ONE], **more}).encode()


def test_only_what_we_know_is_taken(root, says):
    says["body"] = page(rosters=[{**ONE, "list": NAME, "changed": 2, "code": "x"}, {**ONE, "mod": None}, {**ONE, "xfactors": 1}, {**ONE, "made": "today"},
                                 {**ONE, "mod": "x"}, {k: v for k, v in ONE.items() if k != "mod"}, 5],
                        rules={"choose": True, "list": [["Period length", "3 minutes"], ["x"], 4]})
    said = served.about(root)
    assert said["rosters"] == [{**ONE, "list": NAME, "changed": 2}, {**ONE, "mod": None, "list": None, "changed": 0}]
    assert said["rules"] == {"choose": True, "list": [["Period length", "3 minutes"]]}
    assert served.mine(said, {**CI, "gameplay": "x"})["list"] == NAME and served.mine(said, None)["mod"] is None
    assert served.mine(said, {**CI, "version": "2027.1.5"}) is None and served.mine(None, None) is None
    for list_ in ({"list": "../../x", "changed": 2}, {"list": NAME}, {"list": NAME, "changed": True}):
        says["body"] = page(rosters=[{**ONE, **list_}])
        assert served.about(root)["rosters"][0]["list"] is None
    for other in (b"", b"[1]", b'{"rosters": []}', b'{"icehouse_roster": 1}'):
        says["body"] = other
        assert served.about(root) is None


def test_the_list():
    two = served.read(ROWS)
    assert [p["id"] for p in two] == [7, 9] and two[0]["changes"] == [("c_speed", 85, 86), ("skill_overall", 80, 81)]
    assert served.shown(two[1]) == {"id": 9, "name": "Else, Some\xf8ne", "team": "BOS", "items": [["Overall", "90", "85"], ["Team", "MTL", "BOS"], ["X-Factors", "", "2 off"]]}
    assert served.shown(two[0])["items"] == [["Overall", "80", "81"], ["Speed", "85", "86"]]
    for bad in (b"", b"<html>", b"id,name,team,field,old,new\n7,a,b,c_speed,85\n", b"id,name,team,field,old,new\n7,a,b,c_speed,85,x\n",
                b"id,name,team,field,old,new\nx,a,b,c_speed,85,86\n", b"id,name,team,field,old,new\n7,a,b,c speed,85,86\n", b"\xff\xfe"):
        with pytest.raises(ValueError):
            served.read(bad)


def test_the_list_is_fetched_once_and_checked(root, monkeypatch):
    asked, body = [], {"is": ROWS}
    monkeypatch.setattr(online, "_body", lambda root, method, path, says=None, most=0: asked.append(path) or body["is"])
    lists = served.Lists(root)
    assert [p["id"] for p in lists.page(NAME)["players"]] == [9, 7]             # the largest change of the overall first
    assert lists.page(NAME, "tor")["total"] == 1 and lists.page(NAME, "some bos")["players"][0]["id"] == 9 and lists.page(NAME, "nobody")["total"] == 0
    assert lists.page(NAME, "", 1)["total"] == 2 and len(lists.page(NAME, "", 1)["players"]) == 1
    assert served.Lists(root).page(NAME)["total"] == 2 and asked == ["/icehouse/roster/" + NAME]
    for wrong in (None, ROWS + b"7,a,b,c_poise,1,2\n"):
        body["is"] = wrong
        with pytest.raises(ValueError, match="did not come through"):
            lists.page("0" * 16)


def test_the_page_gets_the_roster_of_this_game(ready, monkeypatch):
    news = {"open": True, "text": "", "roster_info": True}
    monkeypatch.setattr(online, "reach", lambda root: True)
    monkeypatch.setattr(online, "news", lambda root: dict(news))
    monkeypatch.setattr(served, "about", lambda root: {"rosters": [{**ONE, "list": NAME, "changed": 2}], "rules": None})
    monkeypatch.setattr(api.mods, "inside", lambda root: {**CI, "gameplay": "", "whole": True})
    ready.online_look()
    here = ready._served_here()
    assert here["one"]["made"] == "2026-12-31" and here["mod"] == "Center Ice mod 2026.12.22"
    monkeypatch.setattr(online, "_body", lambda *a, **k: ROWS)
    assert ready.online_changes()["total"] == 2
    monkeypatch.setattr(api.mods, "inside", lambda root: None)
    assert ready._served_here() == {"one": None, "mod": None, "rules": None, "taken": None} and "no list" in ready.online_changes()["error"]
    del news["roster_info"]
    ready.online_look()
    assert ready._served_here() is None and ready.state()["online"]["roster"] is None
