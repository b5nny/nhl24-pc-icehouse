import os
import xml.etree.ElementTree as ET

import pytest

from conftest import wait
from icehouse import chel, config, online
from test_online import _nothing_else_runs, kit, main, modded, ran  # noqa: F401  (fixtures)

ONES, SKIP, HUT = map(set, chel.SWITCHES.values())
AT = dict(zip(sorted(ONES) + sorted(SKIP) + sorted(HUT), (0x100, 0x200, 0x300, 0x400)))
EVERYWHERE = [n for n in chel.SWITCHES if n not in chel.LOCAL]


@pytest.fixture
def switches(root):
    path = os.path.join(root, "mods", chel.FILE)
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, "w") as f:
        f.write("<Patch>" + "".join(f'<Metadata Name="{title}" isEnabled="false" AppVer="01.60"><PatchList><Line Type="byte" Address="0x{at:08X}" '
                                    'Value="0x01"/></PatchList></Metadata>' for title, at in AT.items()) + "</Patch>")
    return path


def on(path):
    return {b.get("Name") for b in ET.parse(path).getroot().iter("Metadata") if b.get("isEnabled") == "true"}


def played(ready, main):
    assert ready.play() == {}
    wait(lambda: ready.state()["last_run"] and not ready.state()["running"])
    return ran(main)[3]


def test_there_are_no_switches_without_the_file(ready, root):
    assert ready.state()["chel"]["on"] == {}
    config.update(root, ones_now=True)
    assert chel.add(root, config.load(root), "own.xml") == ("own.xml", [])


def test_all_are_off_at_first_and_can_be_undone(ready, root, main, switches):
    assert ready.state()["chel"] == {"on": dict.fromkeys(EVERYWHERE, False), "fits": True, "out": []}
    before = played(ready, main)
    text = open(before).read()
    for name, titles in [(n, chel.SWITCHES[n]) for n in EVERYWHERE]:              # each one alone
        assert ready.set_pref(name, True) == {} and ready.state()["chel"]["on"][name]
        path = played(ready, main)
        assert os.path.basename(path) == chel.OUT and on(path) & set(AT) == set(titles)
        assert ready.set_pref(name, False) == {}
    assert played(ready, main) == before and open(before).read() == text


def test_the_server_hears_the_same_with_the_switches_on(ready, root, main, modded, switches):
    assert played(ready, main).endswith("nhl24-with-mod.xml")
    for name in EVERYWHERE:
        ready.set_pref(name, True)
    config.update(root, hut_cpu=True)                                            # left from a test with a server on this PC
    path = played(ready, main)
    assert on(path) >= {"Shots", *ONES, *SKIP} and not HUT & on(path) and ready._signed == {"on": True, "why": None}
    assert len(modded) == 2 and modded[0] == modded[1] and modded[0]["gameplay"]


@pytest.mark.parametrize("line, clash", [('Type="byte" Address="0x100" Value="01"', True), ('Type="bytes" Address="0xFE" Value="909090"', True),
                                         ('Type="bytes" Address="0xFE" Value="9090"', False), ('Type="byte" Address="0x101" Value="01"', False)])
def test_a_place_that_is_taken_leaves_the_switch_out(root, switches, tmp_path, line, clash):
    own = tmp_path / "own.xml"
    own.write_text(f'<Patch><Metadata Name="Fix" isEnabled="true" AppVer="01.60"><PatchList><Line {line}/></PatchList></Metadata></Patch>')
    before = own.read_bytes()
    path, out = chel.add(root, {"ones_now": True, "chel_tutorials": True}, str(own))
    assert out == (["ones_now"] if clash else []) and SKIP <= on(path)
    assert ONES & on(path) == (set() if clash else ONES) and own.read_bytes() == before


def test_a_patch_file_that_cant_be_read_is_used_as_it_is(root, switches, tmp_path):
    own = tmp_path / "own.xml"
    own.write_text("no xml")
    assert chel.add(root, {"ones_now": True}, str(own)) == (str(own), ["ones_now"])
    assert chel.add(root, {"ones_now": True}, None) == (None, ["ones_now"])          # an engine without patches


@pytest.mark.parametrize("server, here", [("127.0.0.1", True), ("::1", True), ("192.168.0.9", False), ("203.0.113.5", False), ("localhost.example", False), ("", False)])
def test_the_hut_switch_is_only_for_a_server_on_this_pc(ready, root, switches, tmp_path, monkeypatch, server, here):
    monkeypatch.setattr(online, "_server", lambda root: {**online.SERVER, "server": server})
    assert online.local(root) is here and ("hut_cpu" in ready.state()["chel"]["on"]) is here
    assert ("error" in ready.set_pref("hut_cpu", True)) is not here and ready.set_pref("hut_cpu", False) == {}
    own = tmp_path / "own.xml"
    own.write_text("<Patch></Patch>")
    assert (HUT <= on(chel.add(root, {"hut_cpu": True}, str(own), online.local(root))[0])) is here
