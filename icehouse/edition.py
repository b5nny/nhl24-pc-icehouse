"""A mod package for the US edition of NHL 24, put into another edition.

Both editions hold the same items (pictures, models, tables), at other places in their big .cas files, and a package is made of places. So
here everything that the package brings goes behind the game's own data, which stays as it is, and the game's lists (.toc) are written
anew: each group that the mod changes points at the new items, and at this edition's own places for the rest. Taking the mod out again
cuts the files back and puts the lists back.

What goes where is in a table that packaging/edition_table.py makes from the package and the US game. Nothing is written unless every file of
the game is known for its edition (editions\\<title>.json), and every item that the package counts on holds the same data as the US one."""
import bisect
import hashlib
import json
import lzma
import os
import struct

from . import TITLE_IDS, lists, mods
from .install import Problem

FORM = 1
TABLES = os.path.join(os.path.dirname(os.path.abspath(__file__)), "editions")
LIMIT = 1 << 32                             # a place in a list has 32 bits


def _key(path):
    return path.replace("/", "\\")


def stamp(m):
    """The same for both forms of one package: what the game's files are afterwards."""
    return hashlib.sha256("\n".join(sorted(f"{_key(f['Path']).lower()} {f.get('ModSha256', '').upper()}" for f in m["Files"]
                                           if _key(f["Path"]).lower().startswith(("game\\", "game-update\\", "user\\patches\\")))).encode()).hexdigest()


def sizes(refs):
    return hashlib.sha1(b"".join(struct.pack(">I", ref[2]) for ref in refs)).hexdigest()[:16]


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

    def __init__(self, root, package, m, t, files, say, stop):
        self.root, self.package, self.m, self.t, self.files = root, package, m, t, files
        self.cas = {name: i for i, (name, *_) in enumerate(t["Cas"])}
        self.copies = {name: ([c[0] for c in rows], rows) for name, rows in ((name, sorted(rows)) for name, rows in t["Copies"].items())}
        self._check_files(say, stop)
        self.old = {name: lists.List(self._whole(name)) for name in t["Lists"]}
        self.places = self._find_items(say, stop)
        self.new = {name: self._list(name, change) for name, change in t["Changes"].items()}
        self.list = {**m, "Files": [self._file(f) for f in m["Files"]]}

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
        if big := [name for name, _, _, more, _ in self.t["Cas"] if self.files[name][0] + more > LIMIT]:
            raise self._no("These files would get too big", big)

    def _find_items(self, say, stop):
        """Where the items that the package copies, or leaves in a group it changes, are in this edition. Each has to hold the same data."""
        places, missing = [], []
        for i, who, k, size, _ in self.t["Items"]:
            own = self.old[self.t["Lists"][i]]
            refs = [own.loose[bytes.fromhex(who[1:])]] if who.startswith("#") and bytes.fromhex(who[1:]) in own.loose else own.groups.get(who, [])
            if k >= len(refs) or refs[k][2] != size:
                missing.append(who)
                places.append(None)
            else:
                places.append(refs[k])
        for name, change in self.t["Changes"].items():
            own = self.old[name]
            missing += [group for group, (want, _) in change["Was"].items() if group not in own.groups or sizes(own.groups[group]) != want]
            missing += [group for group in change["Groups"] if group not in change["Was"] and group in own.groups]
        if missing:
            raise self._no(f"{len(missing)} things in the game are not the same as in the US edition", missing)
        checks = [(ref, sha) for ref, (*_, sha) in zip(places, self.t["Items"])]
        checks += [(self.old[name].groups[group][0], sha) for name, change in self.t["Changes"].items() for group, (_, sha) in change["Was"].items()]
        count, jobs = mods._Count(say, "Comparing the two editions", sum(ref[2] for ref, _ in checks)), {}
        for ref, sha in checks:
            jobs.setdefault(lists.cas(ref[0]), []).append((ref[1], ref[2], sha))

        def look(name):
            bad = 0
            with open(self._path(name), "rb") as f:
                for at, n, sha in sorted(jobs[name]):
                    if stop.is_set():
                        raise mods.Cancelled
                    f.seek(at)
                    bad += hashlib.sha1(f.read(n)).hexdigest()[:16] != sha
                    count(n)
            return bad
        if bad := sum(mods._each([(name, lambda n=name: look(n)) for name in jobs], stop).values()):
            raise self._no(f"{bad} things in the game hold other data than in the US edition")
        return places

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

    def _list(self, name, change):
        """One of the game's lists with the mod in, read back and compared before it is used."""
        own, new = self.old[name], lists.List(self._whole(name))
        groups = {group: [self._ref(ref, own.groups.get(group)) for ref in refs] for group, refs in change["Groups"].items()}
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
            return {**f, "StockSize": size, "StockSha256": own, "ModSize": size + more, "Ranges": [[size, more]], "Parts": [[0, size, own], [size, more, sha]]}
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
            if item >= 0:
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
        self.held = {}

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
