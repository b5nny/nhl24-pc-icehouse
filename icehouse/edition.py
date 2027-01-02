"""A mod package for the US edition of NHL 24, put into another edition.

Both editions hold the same items (pictures, models, tables), at other places in their big .cas files, and a package is made of places. So
here everything that the package brings goes behind the game's own data, which stays as it is, and the game's lists (.toc) are written
anew: each group that the mod changes points at the new items, and at this edition's own places for the rest. Taking the mod out again
cuts the files back and puts the lists back.

Some items are not the same in both: EA built crowd, benches, arenas and cutscenes once more for Europe. Where the mod leaves such an item
alone, the game keeps its own, and the contents list of its group is corrected. Where the package only holds what differs from such an item,
the rest comes from a second file (<name> <version> <title>.xz).

What goes where is in a table that packaging/edition_table.py makes from the package and the US game. Nothing is written unless every file of
the game is known for its edition (editions\\<title>.json), and every item that the package counts on is there."""
import bisect
import hashlib
import json
import lzma
import os
import struct

from . import TITLE_IDS, lists, mods
from .install import Problem

FORM = 2
TABLES = os.path.join(os.path.dirname(os.path.abspath(__file__)), "editions")
LIMIT = 1 << 32                             # a place in a list has 32 bits


def _key(path):
    return path.replace("/", "\\")


def stamp(m):
    """The same for both forms of one package: what the game's files are afterwards."""
    return hashlib.sha256("\n".join(sorted(f"{_key(f['Path']).lower()} {f.get('ModSha256', '').upper()}" for f in m["Files"]
                                           if _key(f["Path"]).lower().startswith(("game\\", "game-update\\", "user\\patches\\")))).encode()).hexdigest()


def known(title):
    """{file: [size, SHA-256]} of this edition as it was sold, with update 1.60; None when ICEHOUSE doesn't have that list."""
    try:
        with open(os.path.join(TABLES, f"{title}.json"), encoding="utf-8") as f:
            return json.load(f)
    except (OSError, ValueError):
        return None


def _table_file(name, version):
    return os.path.join(TABLES, f"{name} {version}.xz")


def table(m):
    """What goes where for this package. Raises Problem when it is another package with the same name and version."""
    with open(_table_file(m.get("Name"), m.get("Version")), "rb") as f:
        t = json.loads(lzma.decompress(f.read(), memlimit=mods.UNPACK_MEMORY))
    if t["Form"] != FORM or t["Package"] != stamp(m):
        raise Problem("This is not the package that ICEHOUSE knows by this name and version, so it can't be fitted to your edition of the game.")
    return t


def _rest_file(name, version, title):
    return os.path.join(TABLES, f"{name} {version} {title}.xz")


def rest(m, title):
    """(items, data) of the second file: {item: [[from, size, place in data]]}. Nothing without one."""
    try:
        with open(_rest_file(m.get("Name"), m.get("Version"), title), "rb") as f:
            data = lzma.decompress(f.read(), memlimit=mods.UNPACK_MEMORY)
    except FileNotFoundError:
        return {}, b""
    size, = struct.unpack_from(">I", data)
    head = json.loads(data[4:4 + size])
    if head["Form"] != FORM or head["Package"] != stamp(m):
        raise Problem("ICEHOUSE's files for your edition of the game belong to another package.")
    return {int(k): v for k, v in head["Items"].items()}, memoryview(data)[4 + size:]


def can(title, name, version):
    """This package can be put into this edition although it is made for another."""
    return title in TITLE_IDS and known(title) is not None and os.path.isfile(_table_file(name, version))


def lay(held, order, at, data):
    """Put what the package writes at a place of the US file over the items that lie there. held: {(from, size): bytearray}, order: its keys."""
    end, longest = at + len(data), max((n for _, n in order), default=0)
    for a, n in order[bisect.bisect_left(order, (at - longest, 0)):bisect.bisect_left(order, (end, 0))]:
        x, y = max(a, at), min(a + n, end)
        if x < y:
            held[a, n][x - a:y - a] = data[x - at:y - at]


class Plan:
    """The package for this game: the files to write, as mods.install wants them, and where the data comes from."""

    def __init__(self, root, package, m, t, files, say, stop, title=None):
        self.root, self.package, self.m, self.t, self.files, self.title = root, package, m, t, files, title
        self.cas = {name: i for i, (name, *_) in enumerate(t["Cas"])}
        self.copies = {name: ([c[0] for c in rows], rows) for name, rows in ((name, sorted(rows)) for name, rows in t["Copies"].items())}
        self._check_files(say, stop)
        self.old = {name: lists.List(self._whole(name)) for name in t["Lists"]}
        self.places = self._find_items(say, stop)
        self.later = [[] for _ in t["Cas"]]                # the contents lists to correct, by the file that they go into
        self.room = [0 for _ in t["Cas"]]
        self.new = {name: self._list(name, change) for name, change in t["Changes"].items()}
        self.list = {**m, "Files": [self._file(f) for f in m["Files"]]}
        self.checked = {_key(f["Path"]): f for f in self.list["Files"]}

    def _path(self, name):
        return os.path.join(self.root, mods._relative(name))

    def _whole(self, name):
        with open(self._path(name), "rb") as f:
            return f.read()

    def _no(self, why, names=()):
        names = sorted(names)
        listed = ": " + ", ".join(names[:4]) + (" and more" if len(names) > 4 else "") if names else ""
        return Problem(f"{self.m.get('Name')} can't be fitted to your edition of the game. {why}{listed}. Nothing was changed.")

    def _check_files(self, say, stop):
        """Every file is the one that this edition was sold with. Another mod, or a tool, may have changed one."""
        wrong = [name for name, (size, _) in self.files.items() if mods._size(self._path(name)) != size]
        if not wrong:
            count = mods._Count(say, "Checking your game's files", sum(size for size, _ in self.files.values()))
            found = mods._each([(name, lambda p=self._path(name): mods._hash(p, seen=count, stop=stop)) for name in self.files], stop)
            wrong = [name for name, (_, sha) in self.files.items() if found[name] != sha.upper()]
        if wrong:
            raise self._no(f"{len(wrong)} files were changed by something else, or are missing", wrong)
        if gone := [name for name in [*self.cas, *self.t["Lists"]] if name not in self.files]:
            raise self._no(f"{len(gone)} files are not in this edition", gone)

    def _find_items(self, say, stop):
        """Where the items that the package copies, or leaves in a group it changes, are in this edition. What it copies, or writes over in
        part, has to hold the same data, here or in the second file."""
        places, missing, other = [], [], set()
        exact = {row[2] for rows in self.t["Copies"].values() for row in rows} | {row[3] for rows in self.t["Spots"] for row in rows}
        exact |= {ref[1] for change in self.t["Changes"].values() for ref in change["Loose"].values() if ref[0] < 0}
        for i, who, k, size, _ in self.t["Items"]:
            own = self.old[self.t["Lists"][i]]
            refs = [own.loose[bytes.fromhex(who[1:])]] if who.startswith("#") and bytes.fromhex(who[1:]) in own.loose else own.groups.get(who, [])
            places.append(refs[k] if k < len(refs) else None)
            if k >= len(refs):
                missing.append(who)
            elif refs[k][2] != size:
                other.add(len(places) - 1)
        for name, change in self.t["Changes"].items():
            own = self.old[name]
            missing += [group for group, (want, _) in change["Was"].items() if len(own.groups.get(group, ())) != want]
            missing += [group for group in change["Groups"] if group not in change["Was"] and group in own.groups]
        if missing:
            raise self._no(f"{len(missing)} things in the game are not the same as in the US edition", missing)
        checks = [(places[i], self.t["Items"][i][-1], i) for i in sorted(exact - other - {-1})]
        heads = {**{(name, group): sha for name, change in self.t["Changes"].items() for group, (_, sha) in change["Was"].items()},
                 **{(self.t["Lists"][int(i)], group): sha for i, groups in self.t["Heads"].items() for group, sha in groups.items()}}
        checks += [(self.old[name].groups[group][0], sha, (name, group)) for (name, group), sha in heads.items()]
        count, jobs = mods._Count(say, "Comparing the two editions", sum(ref[2] for ref, *_ in checks)), {}
        for ref, sha, who in checks:
            jobs.setdefault(lists.cas(ref[0]), []).append((ref[1], ref[2], sha, who))

        def look(name):
            bad = []
            with open(self._path(name), "rb") as f:
                for at, n, sha, who in sorted(jobs[name], key=lambda x: x[:2]):
                    if stop.is_set():
                        raise mods.Cancelled
                    f.seek(at)
                    if hashlib.sha1(f.read(n)).hexdigest()[:16] != sha:
                        bad.append(who)
                    count(n)
            return bad
        bad = [who for found in mods._each([(name, lambda n=name: look(n)) for name in jobs], stop).values() for who in found]
        self.own_heads = {who for who in bad if isinstance(who, tuple)}        # groups whose contents list is not the US one
        other = other & exact | {who for who in bad if not isinstance(who, tuple)}
        have, self.data = rest(self.m, self.title) if other else ({}, b"")
        if bad := [self.t["Items"][i][1] for i in other if i not in have]:
            raise self._no(f"{len(bad)} things in the game hold other data than in the US edition", bad)
        self.swaps = {i: have[i] for i in other}
        return places

    def us(self, item, at, n):
        """A part of an item as the US edition has it, out of the second file."""
        out = bytearray()
        for a, size, place in self.swaps[item]:
            if a <= at < a + size and n:
                k = min(n, a + size - at)
                out += self.data[place + at - a:place + at - a + k]
                at, n = at + k, n - k
        if n:
            raise Problem(mods.INCOMPLETE)
        return bytes(out)

    def _ref(self, ref, own):
        """A place in the table, as a place in this game."""
        if isinstance(ref, int):
            return own[ref]
        i, at, size = ref
        if i < 0:
            return self.places[at]
        name = self.t["Cas"][i][0]
        update, folder, file = name.startswith("game-UPDATE"), name[-13:-11], name[-6:-4]
        return bytes([update, int(folder), int(file)]), self.files[name][0] + at, size

    def _group(self, name, group, refs):
        """The places of a group's items. When the game keeps an item that is not as in the US edition, the package's contents list for the
        group is not right for it: then a corrected one goes behind the rest of the file that the package's is in."""
        own = self.old[name].groups.get(group)
        out = [self._ref(ref, own) for ref in refs]
        kept = {}                                          # its item -> (list, group, item there)
        for i, ref in enumerate(refs):
            if isinstance(ref, int):
                kept[i] = name, group, ref
            elif ref[0] < 0:
                toc, who, k, *_ = self.t["Items"][ref[1]]
                kept[i] = self.t["Lists"][toc], who, k
        if not any(of[:2] in self.own_heads for of in kept.values()):
            return out
        if 0 in kept:
            if any(kept.get(i) != (*kept[0][:2], i) for i in range(len(refs))):
                raise self._no("A group is put together in a way that this edition can't have", [group])
            return out
        file, at, size = refs[0]
        name = self.t["Cas"][file][0]
        place = self.files[name][0] + self.t["Cas"][file][3] + self.room[file]
        self.later[file].append((self.files[name][0] + at, size, group, kept))
        self.room[file] += size
        return [(out[0][0], place, size), *out[1:]]

    def contents(self, data, group, kept):
        """The package's contents list for a group, with this edition's own items in it."""
        try:
            new, read = lists.Contents(data), {}
            for i, (name, of, k) in kept.items():
                if (name, of) not in self.own_heads:
                    continue
                if (name, of) not in read:
                    ref = self.old[name].groups[of][0]
                    with open(self._path(lists.cas(ref[0])), "rb") as f:
                        f.seek(ref[1])
                        read[name, of] = lists.Contents(f.read(ref[2]))
                if k < 1 or not new.take(i - 1, read[name, of], k - 1):
                    raise self._no("Something in a group is not the same thing as in the US edition", [group])
        except (lists.Unknown, IndexError) as e:
            raise self._no("The contents of a group can't be read", [group]) from e
        return bytes(new.data)

    def _list(self, name, change):
        """One of the game's lists with the mod in, read back and compared before it is used."""
        own, new = self.old[name], lists.List(self._whole(name))
        groups = {group: self._group(name, group, refs) for group, refs in change["Groups"].items()}
        loose = {bytes.fromhex(one): self._ref(ref, None) for one, ref in change["Loose"].items()}
        new.groups.update(groups)
        new.loose.update(loose)
        new.coded = new.coded and not change["Plain"]
        data = new.write()
        again = lists.List(data)
        if again.groups != {**own.groups, **groups} or again.loose != {**own.loose, **loose}:
            raise self._no("A list did not come out right", [name])
        return data

    def _file(self, f):
        name = _key(f["Path"])
        if name in self.cas:
            _, _, _, more, sha = self.t["Cas"][self.cas[name]]
            size, own = self.files[name]
            room = self.room[self.cas[name]]
            if size + more + room > LIMIT:
                raise self._no("This file would get too big", [name])
            # the last part gets its checksum when it is written (Reader._cas)
            return {**f, "StockSize": size, "StockSha256": own, "ModSize": size + more + room, "Ranges": [[size, more + room]],
                    "Parts": [[0, size, own], [size, more, sha], *([[size + more, room, ""]] if room else [])]}
        if name in self.new:
            size, own = self.files[name]
            data = self.new[name]
            return {**f, "StockSize": size, "StockSha256": own, "ModSize": len(data), "Ranges": [[0, len(data)]], "ModSha256": hashlib.sha256(data).hexdigest()}
        if f["Action"] == "put":
            return f
        raise self._no("The package changes a file that this table doesn't know", [name])

    def reader(self, entries, kept):
        return Reader(self)


class _From(mods._Slim):
    """A format 2 package that finds what it copies in this edition. Its own places are all those of the US files."""

    def __init__(self, plan, reader):
        super().__init__(plan.root, plan.package, plan.m, (), None)
        self.plan, self.reader = plan, reader

    def _stock(self, name, at, n):
        if self.reader.skips:
            return bytes(n)
        starts, rows = self.plan.copies.get(_key(name), ((), ()))
        i = bisect.bisect_right(starts, at) - 1
        if i < 0 or at >= rows[i][0] + rows[i][1]:
            raise Problem(mods.INCOMPLETE)
        start, size, item, off = rows[i]
        if item < 0:                                       # lies between the items of the US file, and nothing uses it
            return bytes(min(n, start + size - at))
        if item in self.plan.swaps:
            return self.plan.us(item, off + at - start, min(n, start + size - at))
        ref = self.plan.places[item]
        return super()._live(lists.cas(ref[0]), ref[1] + off + at - start, min(n, start + size - at))

    def _live(self, name, at, n):
        if self.reader.skips:
            return bytes(n)
        return self.reader.written(_key(name), at, n)


class Reader:
    """Gives mods._write the bytes of each file, in the order of the package."""

    def __init__(self, plan):
        self.plan, self.flush, self.skips, self.held = plan, lambda: None, False, {}
        self.slim = _From(plan, self) if plan.m["Format"] == 2 else None
        self.file = None if self.slim else open(plan.package, "rb")
        self.open = {}
        self.of = {_key(f["Path"]): f for f in plan.m["Files"]}

    def close(self):
        for f in [*self.open.values(), self.slim or self.file]:
            f.close()
        self.open = {}

    def begin(self, f):
        name = self.name = _key(f["Path"])
        if name in self.open:
            self.open.pop(name).close()
        f = self.of[name]
        if self.slim:
            self.slim.begin(f)
            self.slim.flush = lambda: self.flush()
        self.flush = lambda: None
        source = self.slim or mods._Blob(self.file, f["BlobOffset"], f["BlobLength"])
        self.skips = name in self.plan.new
        if self.skips:
            self._through(source, sum(n for _, n in f["Ranges"]))
            self.parts = iter([self.plan.new[name]])
        elif name in self.plan.cas:
            self.parts = self._cas(name, source, f)
        else:
            self.parts = iter(lambda: source.read(mods.PIECE), b"")
        self.rest = b""

    @staticmethod
    def _through(source, n):
        while n:
            data = source.read(min(mods.PIECE, n))
            if not data:
                raise Problem(mods.INCOMPLETE)
            n -= len(data)

    def _cas(self, name, source, f):
        """What the package adds to a file, then the items that it writes over in the US one, each whole."""
        i = self.plan.cas[name]
        _, stock, *_ = self.plan.t["Cas"][i]
        self.held = {}
        for a, n, _, item in self.plan.t["Spots"][i]:
            self.held[a, n] = bytearray(n)
            if item in self.plan.swaps:
                self.held[a, n][:] = self.plan.us(item, 0, n)
            elif item >= 0:
                place, at, _ = self.plan.places[item]
                self.held[a, n][:] = self._read(lists.cas(place), at, n)
        order = sorted(self.held)
        for at, n in f["Ranges"]:
            while n:
                data = source.read(min(mods.PIECE, n, *([stock - at] if at < stock else [])))
                if not data:
                    raise Problem(mods.INCOMPLETE)
                if at < stock:
                    lay(self.held, order, at, data)
                else:
                    yield data
                at, n = at + len(data), n - len(data)
        for a, n, *_ in self.plan.t["Spots"][i]:
            yield bytes(self.held[a, n])
        self.held, total = {}, hashlib.sha256()
        for at, n, group, kept in self.plan.later[i]:
            self.flush()
            data = self.plan.contents(self._read(name, at, n), group, kept)
            total.update(data)
            self.plan.checked[name]["Parts"][2][2] = total.hexdigest()
            yield data

    def _read(self, name, at, n):
        if name not in self.open:
            self.open[name] = open(self.plan._path(name), "rb", buffering=0)
        self.open[name].seek(at)
        out = b""
        while len(out) < n and (data := self.open[name].read(n - len(out))):
            out += data
        return out

    def written(self, name, at, n):
        """Bytes that the package has written already, by their place in the US file."""
        i = self.plan.cas[name]
        _, stock, *_ = self.plan.t["Cas"][i]
        if at >= stock:
            return self._read(name, self.plan.files[name][0] + at - stock, n)
        n = min(n, stock - at)
        for a, size, to, _ in self.plan.t["Spots"][i]:
            if a <= at < a + size:
                n = min(n, a + size - at)
                if name == self.name:
                    return bytes(self.held[a, size][at - a:at - a + n])
                return self._read(name, self.plan.files[name][0] + to + at - a, n)
        raise Problem(mods.INCOMPLETE)

    def read(self, n):
        if not self.rest:
            self.rest = next(self.parts, b"")
        data, self.rest = self.rest[:n], self.rest[n:]
        return data
