"""A package made from the US game goes into another edition that holds the same things at other places: both are made up here."""
import hashlib
import importlib.util
import json
import os
import random
import struct
import threading

import pytest

pytest.importorskip("numpy")
from icehouse import edition, lists, mods  # noqa: E402
from test_mods import HERE, PUT, package, quiet, sfo, tree, write  # noqa: E402
from test_slim import slim, without_backup  # noqa: E402

US = "NHL24PC V3.2 with NHL 24 1.00 (CUSA37933) and the 1.60 update"
BASE, UPDATE = "game/Data/Gen4b/content.toc", "game-UPDATE/Patch/Gen4b/globals.toc"
PLACES = {BASE: [bytes([0, 5, 1]), bytes([0, 5, 2])], UPDATE: [bytes([1, 0, 1]), bytes([0, 5, 1])]}


def name_tree():
    rows = [(-1, -1 - ord("a"))]
    for c in "bcdefghijklmnopqrstuvwxyz0123456789_/":
        rows.append((len(rows) - 1, -1 - ord(c)))
    return [v for row in rows for v in row]


def listing(groups, loose, flags=4):
    one = lists.List.__new__(lists.List)
    one.head, one.h, one.coded, one.tree = b"\0\xd1\xce\x01".ljust(lists.HEAD, b"s"), [0] * 11 + [flags] + [0] * 3, True, name_tree()
    one.names, one.rows, one.order, one.slots, one.mark, one.maps, one.was = [], {}, list(groups), {}, 1, ([], []), ([], [])
    one.groups, one.loose = groups, loose
    return one.write()


def game(seed, content, title, more=None):
    """{file: bytes}: this content, at places that the seed decides. content: {list: (groups, loose)} of bytes."""
    rnd, files = random.Random(seed), {}
    for cas in {p for v in PLACES.values() for p in v}:
        files[lists.cas(cas).replace("\\", "/")] = bytearray(rnd.randbytes(rnd.randrange(500, 5000)))
    for toc, (groups, loose) in content.items():
        where, places = {}, PLACES[toc]
        things = sorted({x for v in groups.values() for x in v} | set(loose.values()))
        rnd.shuffle(things)
        for x in things:
            place = rnd.choice(places)
            f = files[lists.cas(place).replace("\\", "/")]
            where[x] = place, len(f), len(x)
            f += x + rnd.randbytes(rnd.randrange(0, 60))
        files[toc] = listing({g: [where[x] for x in v] for g, v in groups.items()}, {g: where[x] for g, x in loose.items()}, 4 if toc == BASE else 7)
    return {**{k: bytes(v) for k, v in files.items()}, "game/eboot.bin": b"\0" * 16, "game/sce_sys/param.sfo": sfo(title), **(more or {})}


def contents(things, about=b"about the pieces", mod=False):
    """The first item of a group: files, resources and pieces as (kind, name or id, data). mod: with the names last, as the mod's tools write it."""
    kinds = [[x for x in things if x[0] == k] for k in "erc"]
    names, at = b"", []
    for _, name, _ in kinds[0] + kinds[1]:
        at.append(len(names))
        names += name + b"\0"
    sums = b"".join(hashlib.sha1(x[2]).digest() for v in kinds for x in v)
    rows = b"".join(struct.pack("<II", o, 2 * len(x[2])) for o, x in zip(at, kinds[0] + kinds[1]))
    rows += b"type" * len(kinds[1]) + b"".join(hashlib.md5(x[2]).digest() for x in kinds[1]) + b"".join(hashlib.sha1(x[1]).digest()[:8] for x in kinds[1])
    rows += b"".join(x[1] + struct.pack("<II", 0, 3 * len(x[2])) for x in kinds[2])
    here = 32 + len(sums) + len(rows)
    places = (here + len(about), here) if mod else (here, here + len(names))
    body = struct.pack("<8I", lists.Contents.MARK, len(things), *map(len, kinds), *places, len(about)) + sums + rows + (about + names if mod else names + about)
    return struct.pack(">I", len(body)) + body


def holds(files):
    """What the lists of a game lead to."""
    out = {}
    for toc in (BASE, UPDATE):
        one = lists.List(files[toc], strict=False)
        get = lambda ref: files[lists.cas(ref[0]).replace("\\", "/")][ref[1]:ref[1] + ref[2]]
        out[toc] = {g: [get(r) for r in v] for g, v in one.groups.items()}, {g: get(r) for g, r in one.loose.items()}
    return out


@pytest.fixture(scope="module")
def made(tmp_path_factory):
    at = tmp_path_factory.mktemp("editions")
    rnd = random.Random(3)
    content = {toc: ({f"gen4b/{'content' if toc == BASE else 'sfx'}/group_{i}": [rnd.randbytes(rnd.randrange(300, 9000)) for _ in range(rnd.randrange(1, 7))] for i in range(60)},
                     {rnd.randbytes(16): rnd.randbytes(rnd.randrange(300, 9000)) for _ in range(30)}) for toc in (BASE, UPDATE)}
    groups = content[BASE][0]
    groups["gen4b/content/group_7"][1] = groups["gen4b/content/group_8"][0]                    # one thing in two groups
    us = game(1, content, "CUSA37933")
    only_here = {**content, BASE: ({**groups, "gen4b/fonts/only_in_europe": [b"euro" * 200]}, content[BASE][1])}
    eu = game(2, only_here, "CUSA37934")

    # the mod, made on the US game: over things in place, new things behind, a new group with plain names, moved and new loose things
    mod = {k: bytearray(v) for k, v in us.items()}
    base, update = lists.List(us[BASE]), lists.List(us[UPDATE])
    cas = lambda ref: mod[lists.cas(ref[0]).replace("\\", "/")]

    def over(ref, data, off=0):
        cas(ref)[ref[1] + off:ref[1] + off + len(data)] = data

    def behind(place, data):
        f = mod[lists.cas(place).replace("\\", "/")]
        f += data
        return place, len(f) - len(data), len(data)
    a, b = PLACES[BASE]
    shared = base.groups["gen4b/content/group_8"][0]
    over(shared, rnd.randbytes(shared[2] // 2), 40)
    whole = base.groups["gen4b/content/group_9"][0]
    over(whole, rnd.randbytes(whole[2]))
    loose = list(base.loose)
    over(base.loose[loose[0]], b"!" * 20, 5)
    new = {t: behind(t, rnd.randbytes(20_000)) for t in (a, b)}
    copied = bytes(us[lists.cas(a).replace("\\", "/")][-9000:-4000])
    k = next(g for g, v in base.groups.items() if len(v) > 3 and g[-2:] not in ("_7", "_8", "_9"))
    base.groups[k] = [behind(b, base_item + b"+") for base_item in [bytes(cas(base.groups[k][0])[base.groups[k][0][1]:][:base.groups[k][0][2]])]] + base.groups[k][1:]
    base.groups["gen4b/Content/NEW-group"] = [new[a], base.groups["gen4b/content/group_9"][0], base.groups["gen4b/content/group_11"][0],
                                              behind(a, bytes(cas(whole)[whole[1]:whole[1] + whole[2]]))]
    base.loose[loose[1]] = new[b]
    base.loose[b"n" * 16] = behind(b, groups["gen4b/content/group_12"][0] + copied[:10])
    update.groups["gen4b/sfx/group_3"] = [new[a], *update.groups["gen4b/sfx/group_3"]]
    update.loose[next(iter(update.loose))] = new[a]
    base.coded = False
    mod[BASE], mod[UPDATE] = base.write(), update.write()
    mod = {**{k: bytes(v) for k, v in mod.items()}, PUT: b"the mod's"}

    class Made:
        pass
    m = Made()
    m.at, m.us, m.eu, m.mod, m.content = at, us, eu, mod, content
    write(str(at / "us"), us)
    m.one = package(str(at / "one.cimspkg"), us, mod, Requires=US)
    m.two = slim(m.one, str(at / "us"), str(at / "two.cimspkg"))
    spec = importlib.util.spec_from_file_location("edition_table", os.path.join(os.path.dirname(HERE), "packaging", "edition_table.py"))
    tool = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(tool)
    m.tables = at / "editions"
    m.tables.mkdir()
    tool.main(m.one, m.two, str(at / "us"), str(m.tables / "Test mod 1.xz"))
    (m.tables / "CUSA37934.json").write_text(json.dumps({k.replace("/", "\\"): [len(v), hashlib.sha256(v).hexdigest()] for k, v in eu.items() if k.endswith((".cas", ".toc"))}))
    return m


@pytest.fixture
def eu(made, tmp_path, monkeypatch):
    monkeypatch.setattr(mods, "SPARE", 0)
    monkeypatch.setattr(edition, "TABLES", str(made.tables))
    root = str(tmp_path / "eu")
    write(root, {**made.eu, PUT: b"theirs"})
    return root


def go(root, path, stop=None, say=quiet):
    mods.install(root, path, None, say, stop or threading.Event())


@pytest.mark.parametrize("form", ("one", "two"))
def test_the_other_edition_holds_the_same_afterwards_and_comes_back(made, eu, form):
    go(eu, getattr(made, form))
    now = without_backup(eu)
    got, want = holds(now), holds(made.mod)
    only = got[BASE][0].pop("gen4b/fonts/only_in_europe")
    assert only == [b"euro" * 200]                         # what only this edition has stays
    assert got == want and want != holds(made.us)
    assert now[PUT] == b"the mod's" and mods.inside(eu)["whole"]
    for name, data in made.eu.items():
        if name.endswith(".cas"):
            assert now[name].startswith(data)              # the game's own data is not touched
    mods.remove(eu, None, quiet)
    assert tree(eu) == {**made.eu, PUT: b"theirs"}


def test_the_us_edition_gets_what_it_always_got(made, tmp_path, monkeypatch):
    monkeypatch.setattr(mods, "SPARE", 0)
    monkeypatch.setattr(edition, "TABLES", str(made.tables))
    monkeypatch.setattr(edition, "Plan", None)
    write(str(tmp_path), made.us)
    go(str(tmp_path), made.two)
    assert without_backup(str(tmp_path)) == made.mod


def test_a_game_that_something_changed_is_left_alone(made, eu):
    name = next(k for k in made.eu if k.endswith("cas_02.cas"))
    write(eu, {name: made.eu[name][:-1] + b"?"})
    before = tree(eu)
    with pytest.raises(mods.Problem, match="1 files were changed by something else.*cas_02.cas.*Nothing was changed"):
        go(eu, made.two)
    assert tree(eu) == before


def test_an_item_with_other_data_is_found_before_anything_is_written(made, eu, tmp_path, monkeypatch):
    content = {**made.content, BASE: ({**made.content[BASE][0], "gen4b/content/group_9": [b"x" * len(x) for x in made.content[BASE][0]["gen4b/content/group_9"]]},
                                      made.content[BASE][1])}
    other = game(5, content, "CUSA37934")
    monkeypatch.setattr(edition, "known", lambda title: {k.replace("/", "\\"): [len(v), hashlib.sha256(v).hexdigest()] for k, v in other.items() if k.endswith((".cas", ".toc"))})
    root = str(tmp_path / "other")
    write(root, other)
    with pytest.raises(mods.Problem, match="hold other data than in the US edition"):
        go(root, made.two)
    assert tree(root) == other


REAL = "gen4b/real/arena"


@pytest.mark.parametrize("form", ("one", "two"))
def test_items_that_are_not_the_same_in_europe_stay_as_the_game_has_them(tmp_path, monkeypatch, form):
    monkeypatch.setattr(mods, "SPARE", 0)
    rnd = random.Random(9)
    data = lambda n: rnd.randbytes(n)
    item = [("e", b"arena/one", data(700)), ("e", b"arena/two", data(6000)), ("r", b"arena/mesh", data(5000)), ("c", b"i" * 16, data(8000)), ("c", b"j" * 16, data(900))]
    theirs = list(item)
    theirs[1], theirs[2] = ("e", b"arena/two", data(6100)), ("r", b"arena/mesh", data(5000))
    ours = list(item)
    ours[0], ours[3] = ("e", b"arena/one", data(650)), ("c", b"i" * 16, item[2][2][1000:5000] + data(100))        # the piece copies from what is another in Europe
    ours[4] = ("c", b"k" * 16, item[2][2])                                                    # and this one is the same as it is in the US edition
    group = lambda v, **more: [contents(v, **more), *(x[2] for x in v)]
    plain = {f"gen4b/content/group_{i}": [data(400) for _ in range(3)] for i in range(9)}
    update = ({f"gen4b/sfx/group_{i}": [data(400)] for i in range(5)}, {data(16): data(300)})
    of = lambda real: {BASE: ({**plain, REAL: group(real), REAL + "_same": group(item[:1])}, {data(16): data(4000)}), UPDATE: update}
    us_content, eu_content = of(item), of(theirs)
    eu_content[BASE] = eu_content[BASE][0], us_content[BASE][1]
    us, other = game(11, us_content, "CUSA37933"), game(12, eu_content, "CUSA37934")
    mod, one = {k: bytearray(v) for k, v in us.items()}, lists.List(us[BASE])

    def behind(data):
        f = mod[lists.cas(PLACES[BASE][0]).replace("\\", "/")]
        f += data
        return PLACES[BASE][0], len(f) - len(data), len(data)
    own = one.groups[REAL]
    copy = [item[1], item[2], ("c", b"n" * 16, data(300))]                                    # a new group, with the game's own items in it
    one.groups["gen4b/real/new"] = [behind(contents(copy, mod=True)), own[2], own[3], behind(copy[2][2])]
    one.groups[REAL] = [behind(contents(ours, mod=True)), behind(ours[0][2]), own[2], own[3], behind(ours[3][2]), own[3]]
    mod[BASE] = one.write()
    mod = {k: bytes(v) for k, v in mod.items()}
    write(str(tmp_path / "us"), us)
    first = package(str(tmp_path / "one.cimspkg"), us, mod, Requires=US)
    second = slim(first, str(tmp_path / "us"), str(tmp_path / "two.cimspkg"))
    tables = tmp_path / "editions"
    tables.mkdir()
    monkeypatch.setattr(edition, "TABLES", str(tables))
    (tables / "CUSA37934.json").write_text(json.dumps({k.replace("/", "\\"): [len(v), hashlib.sha256(v).hexdigest()] for k, v in other.items() if k.endswith((".cas", ".toc"))}))
    spec = importlib.util.spec_from_file_location("edition_table", os.path.join(os.path.dirname(HERE), "packaging", "edition_table.py"))
    tool = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(tool)
    tool.main(first, second, str(tmp_path / "us"), str(tables / "Test mod 1.xz"), str(tables / "CUSA37934.json"))
    root = str(tmp_path / "eu")
    write(root, other)
    go(root, first if form == "one" else second)
    got = holds(without_backup(root))
    mixed = [ours[0], theirs[1], theirs[2], ours[3], ours[4]]
    want = {**plain, REAL: group(mixed, mod=True), REAL + "_same": group(item[:1]), "gen4b/real/new": group([theirs[1], theirs[2], copy[2]], mod=True)}
    assert got[BASE] == (want, us_content[BASE][1]) and got[UPDATE] == update and mods.inside(root)["whole"]
    mods.remove(root, None, quiet)
    assert tree(root) == other
    if form == "two":                                      # without the second file it is refused before anything is written
        os.remove(tables / "Test mod 1 CUSA37934.xz")
        with pytest.raises(mods.Problem, match="hold other data.*Nothing was changed"):
            go(root, second)
        assert tree(root) == other


def test_a_contents_list_is_read_in_both_forms_and_nothing_else():
    a = [("e", b"x", b"1"), ("r", b"y", b"2"), ("c", b"z" * 16, b"3")]
    for mod in (False, True):
        new, other = lists.Contents(contents(a, mod=mod)), lists.Contents(contents([("e", b"x", b"11"), ("r", b"q", b"22"), a[2]]))
        assert new.take(0, other, 0) and not new.take(1, other, 1) and new.take(2, other, 2) and not new.take(1, other, 0)
        assert bytes(new.data) == contents([("e", b"x", b"11"), *a[1:]], mod=mod)
    for wrong in (b"", b"no" * 50, contents(a)[:-1]):
        with pytest.raises(lists.Unknown):
            lists.Contents(wrong)


def test_stopped_or_broken_halfway_everything_is_put_back(made, eu, monkeypatch):
    stop = threading.Event()
    with pytest.raises(mods.Cancelled):
        go(eu, made.two, stop, lambda text, done, total: "Putting" in text and done > total // 2 and stop.set())
    assert tree(eu) == {**made.eu, PUT: b"theirs"}
    real = edition.Plan._ref
    monkeypatch.setattr(edition.Reader, "written", lambda self, name, at, n: bytes(n))
    plain = edition.table
    monkeypatch.setattr(edition, "table", lambda m: (lambda t: {**t, "Cas": [[*c[:4], "0" * 64] for c in t["Cas"]]})(plain(m)))
    with pytest.raises(mods.Problem, match="Your game's files were put back"):
        go(eu, made.two)
    assert tree(eu) == {**made.eu, PUT: b"theirs"} and real


def test_without_the_files_of_the_edition_it_is_refused(made, eu, monkeypatch):
    assert edition.can("CUSA37934", "Test mod", "1") and not edition.can("CUSA37934", "Test mod", "2")
    assert mods.wrong_edition("CUSA37934", US, "Test mod", "1") is None and mods.wrong_edition("CUSA37934", US, "Test mod", "2")
    os.rename(made.tables / "CUSA37934.json", made.tables / "off")
    try:
        with pytest.raises(mods.Problem, match="made for the US edition"):
            go(eu, made.two)
    finally:
        os.rename(made.tables / "off", made.tables / "CUSA37934.json")


def test_an_unchanged_list_comes_out_as_it_was(made):
    for files in (made.us, made.eu):
        for toc in (BASE, UPDATE):
            assert lists.List(files[toc]).write() == files[toc]
    with pytest.raises(lists.Unknown):
        lists.List(b"something else" * 50)
