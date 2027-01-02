"""The game's lists (.toc): which group of items is where in the big .cas files. Read here, and written in the form the game ships them.

After a signed head of 556 bytes, all numbers big-endian and counted from the end of that head:
  a header of 15 numbers [0 hash map of the groups, 1 groups, 2 how many, 3 hash map of the loose items, 4 their ids, 5 how many,
  6 their places, 7 and 9 the same, 8 names, 10 numbers in the places, 11 flags, 12 numbers in the names, 13 numbers in the tree, 14 tree],
  then these tables in that order, then a block for each group with the places of its items. Names are Huffman-coded; with 12 numbers
  in the header (flag 4 off) they are plain text. A place is (update?, folder, file) in 3 bytes, offset and size.
Both hash maps are minimal perfect hashes: slot = H(key) % n; a negative value v there means index -1-v, else it is H(key, v) % n.
How the tables fit together was worked out by ICEHOUSE for its own tools."""
import struct

HEAD = 556
PRIME, BASIS = 0x01000193, 0x811C9DC5
TREE = 4                                    # flag: the names are coded


class Unknown(Exception):
    """This isn't a list as the game has them."""


def cas(place):
    """The file that a place of 3 bytes names, from the folder that holds `game`."""
    update, folder, file = place
    return ("game-UPDATE\\Patch" if update else "game\\Data") + f"\\Gen4b\\superbundlelayout\\nhl_installpackage_{folder:02}\\cas_{file:02}.cas"


def _hash(key, seed=BASIS):
    for b in key:
        seed = (seed * PRIME ^ (b if b < 128 else b | 0xFFFFFF00)) & 0xFFFFFFFF
    return seed % PRIME


def _find(table, key):
    v = table[_hash(key) % len(table)]
    return -1 - v if v < 0 else _hash(key, v) % len(table)


def _hash_map(keys):
    """(table, the index that each key gets)."""
    n, buckets = len(keys), {}
    table, index, used = [0] * n, [0] * n, bytearray(n)
    for i, key in enumerate(keys):
        buckets.setdefault(_hash(key) % n, []).append(i)
    for b, members in sorted(buckets.items(), key=lambda x: -len(x[1])):
        if len(members) == 1:
            break
        seed = 1
        while True:
            slots = []
            for i in members:
                s = _hash(keys[i], seed) % n
                if used[s] or s in slots:
                    break
                slots.append(s)
            else:
                break
            seed += 1
            if seed > 10_000_000:
                raise Unknown("no place for a name")
        table[b] = seed
        for i, s in zip(members, slots):
            used[s], index[i] = 1, s
    free = 0
    for b, members in buckets.items():
        if len(members) == 1:
            while used[free]:
                free += 1
            used[free], index[members[0]], table[b] = 1, free, -1 - free
    return table, index


def _decode(tree, data, bit):
    out, root = [], len(tree) // 2 - 1
    while True:
        node = root
        while node >= 0:
            node = tree[node * 2 + (data[bit >> 5] >> (bit & 31) & 1)]
            bit += 1
        if node == -1:
            return "".join(out)
        out.append(chr(-1 - node))


def _codes(tree):
    codes, todo = {}, [(len(tree) // 2 - 1, ())]
    while todo:
        node, path = todo.pop()
        for v in (0, 1):
            nxt = tree[node * 2 + v]
            if nxt < 0:
                codes[chr(-1 - nxt)] = path + (v,)
            else:
                todo.append((nxt, path + (v,)))
    return codes


class List:
    """groups: {name: [(place of 3 bytes, offset, size)]}, loose: {id of 16 bytes: (place, offset, size)}. Anything that isn't just as the game
    ships it is refused; not `strict` also reads what mod tools leave behind."""

    def __init__(self, data, strict=True):
        try:
            self._read(data, strict)
        except (struct.error, IndexError, ValueError):
            raise Unknown("not a list as the game has them") from None

    def _read(self, b, strict):
        self.head = b[:HEAD] if b[:4] == b"\0\xd1\xce\x01" else b""
        base = len(self.head)
        ints = lambda at, n: list(struct.unpack_from(f">{n}i", b, base + at))
        first = ints(0, 1)[0]
        if first not in (0x3C, 0x30):
            raise Unknown("another header")
        h = self.h = ints(0, first // 4) + [0] * (15 - first // 4)
        self.coded, n, m = bool(h[11] & TREE), h[2], h[5]
        if self.coded != (first == 0x3C) or min(h[:11]) < 0 or strict and h[10] != 3 * m:
            raise Unknown("another header")
        self.tree = ints(h[14], h[13]) if self.coded else []
        self.names = [x & 0xFFFFFFFF for x in ints(h[8], h[12])] if self.coded else b""
        self.groups, self.rows, blocks = {}, {}, []
        for i in range(n):
            name_at, size, at = struct.unpack_from(">iIq", b, base + h[1] + 16 * i)
            start = base + h[8] + name_at
            name = _decode(self.tree, self.names, name_at) if self.coded else b[start:b.index(0, start)].decode()
            block = base + at
            if name in self.groups or strict and size >> 24 != 0x40:
                raise Unknown("another kind of group")
            fixed = struct.unpack_from(">8i", b, block)
            flags, count, q = fixed[2], fixed[3], block + fixed[4]
            if strict and (fixed != (0, 0, flags, count, 32, 32, 32, 0) or size & 0xFFFFFF != flags + count):
                raise Unknown("another kind of group")
            refs, place = [], None
            for f in b[block + flags:block + flags + count]:
                if f == 1:
                    if b[q]:
                        raise Unknown("another kind of place")
                    place, q = b[q + 1:q + 4], q + 4
                elif f or place is None:
                    raise Unknown("another kind of place")
                refs.append((place, *struct.unpack_from(">II", b, q)))
                q += 8
            if strict and q != block + flags:
                raise Unknown("another kind of group")
            self.groups[name] = refs
            self.rows[name] = name_at
            blocks.append((at, name))
        self.order = [name for _, name in sorted(blocks)]  # as their blocks lie in the file
        self.loose, self.slots, self.mark = {}, {}, None       # a loose item has its own slot in the table of places
        for i in range(m):
            p = base + h[4] + 20 * i
            x = struct.unpack_from(">I", b, p + 16)[0]
            q = base + h[6] + 4 * (x & 0xFFFFFF)
            if b[q] or self.mark not in (None, x >> 24):
                raise Unknown("another kind of place")
            self.mark = x >> 24
            self.slots[b[p:p + 16][::-1]] = (x & 0xFFFFFF) // 3
            self.loose[b[p:p + 16][::-1]] = (b[q + 1:q + 4], *struct.unpack_from(">II", b, q + 4))
        if len(self.loose) != m or strict and sorted(self.slots.values()) != list(range(m)):
            raise Unknown("an item is there twice")
        self.maps = ints(h[0], n), ints(h[3], m)
        self.was = list(self.groups), list(self.loose)
        for table, keys in zip(self.maps, ([name.encode() for name in self.was[0]], self.was[1])):
            if any(_find(table, key) != i for i, key in enumerate(keys)):
                raise Unknown("its hash map doesn't find its own items")

    def _named(self, coded):
        """(the block of names, its tree, {name: where its name is})."""
        if not coded:
            out, at = bytearray(), {}
            for name in self.groups:
                at[name] = len(out)
                out += name.encode() + b"\0"
            return bytes(out), [], at
        names, at, bits = list(self.names), dict(self.rows), []
        codes = _codes(self.tree)
        for name in self.groups:
            if name not in at:
                at[name] = len(self.names) * 32 + len(bits)
                for c in name + "\0":
                    bits += codes[c]
        for i in range(0, len(bits), 32):
            names.append(sum(v << k for k, v in enumerate(bits[i:i + 32])))
        return struct.pack(f">{len(names)}I", *names), self.tree, at

    def write(self):
        """The whole file. Groups and items that are not new keep their order, so an unchanged list comes out as it was."""
        names, ids = list(self.groups), list(self.loose)
        maps = self.maps
        if names != self.was[0]:
            table, index = _hash_map([name.encode() for name in names])
            maps = table, maps[1]
            names = [name for _, name in sorted(zip(index, names))]
        if ids != self.was[1]:
            table, index = _hash_map(ids)
            maps = maps[0], table
            ids = [one for _, one in sorted(zip(index, ids))]
        slots = {one: self.slots.get(one) for one in self.loose}
        free = iter(sorted(set(range(len(slots))) - set(slots.values())))
        slots = {one: next(free) if at is None else at for one, at in slots.items()}
        coded = self.coded and set("".join(name for name in self.groups if name not in self.rows)) <= set(_codes(self.tree))
        named, tree, name_at = self._named(coded)
        n, m, top = len(names), len(ids), 15 * 4 if coded else 12 * 4
        h = [0] * 15
        h[0] = top
        h[1] = -(-(h[0] + 4 * n) // 8) * 8
        h[2], h[3] = n, h[1] + 16 * n
        h[4] = h[3] + 4 * m
        h[5], h[6] = m, h[4] + 20 * m
        h[7] = h[9] = h[6]
        h[8], h[10] = h[6] + 12 * m, 3 * m
        h[11] = self.h[11] if coded else self.h[11] & ~TREE
        h[12], h[13], h[14] = (len(named) // 4, len(tree), h[8] + len(named)) if coded else (0, 0, 0)
        start = at = h[8] + len(named) + 4 * len(tree)
        blocks, where = [], {}
        old = set(self.order)
        for name in [*self.order, *(name for name in names if name not in old)]:
            refs, body, flags, place = self.groups[name], bytearray(), bytearray(), None
            for p, offset, size in refs:
                flags.append(p != place)
                if p != place:
                    body += b"\0" + p
                    place = p
                body += struct.pack(">II", offset, size)
            block = struct.pack(">8i", 0, 0, 32 + len(body), len(refs), 32, 32, 32, 0) + body + flags
            where[name] = len(block), at
            blocks.append(block)
            at += len(blocks[-1])
        out = bytearray(self.head)
        base = len(out)

        def put(offset, data):
            out.extend(bytes(base + offset - len(out)) + data)

        put(0, struct.pack(f">{top // 4}i", *h[:top // 4]))
        put(h[0], struct.pack(f">{n}i", *maps[0]))
        put(h[1], b"".join(struct.pack(">iIq", name_at[name], 0x40000000 | where[name][0], where[name][1]) for name in names))
        put(h[3], struct.pack(f">{m}i", *maps[1]))
        put(h[4], b"".join(one[::-1] + struct.pack(">I", self.mark << 24 | 3 * slots[one]) for one in ids))
        place = sorted(ids, key=slots.get)
        put(h[6], b"".join(b"\0" + self.loose[one][0] + struct.pack(">II", *self.loose[one][1:]) for one in place))
        put(h[8], named)
        put(h[8] + len(named), struct.pack(f">{len(tree)}i", *tree))
        put(start, b"".join(blocks))
        return bytes(out)


class Contents:
    """The first item of a group says what the others are: for each a checksum, its size when unpacked and a name or id. A size of the
    whole (big-endian), then little-endian numbers: a mark, how many items, files, resources and pieces, where the names and the rest are."""
    MARK = 0x9D798ED6

    def __init__(self, data):
        self.data = data = bytearray(data)
        try:
            size, = struct.unpack_from(">I", data)
            mark, count, files, resources, pieces, names, rest, more = struct.unpack_from("<8I", data, 4)
            sums = 36
            one = sums + 20 * count
            two = one + 8 * files
            kinds = two + 8 * resources
            facts = kinds + 4 * resources
            ids = facts + 16 * resources
            three = ids + 8 * resources
            if (mark != self.MARK or size + 4 != len(data) or count != files + resources + pieces
                    or pieces and three + 24 * pieces != 4 + min(names, rest)):
                raise Unknown("not a contents list")
            # for each item: who it is, what may differ between the editions, what may not. All as (from, size) in the data
            self.items = []
            for i in range(count):
                total = (sums + 20 * i, 20)
                if i < files + resources:
                    at = one + 8 * i
                    begin = 4 + names + struct.unpack_from("<I", data, at)[0]
                    who, change, keep = (begin, data.index(0, begin) - begin), [total, (at + 4, 4)], []
                    if i >= files:
                        k = i - files
                        change, keep = [*change, (facts + 16 * k, 16)], [(kinds + 4 * k, 4), (ids + 8 * k, 8)]
                else:
                    at = three + 24 * (i - files - resources)
                    who, change, keep = (at, 16), [total, (at + 16, 8)], []
                self.items.append((who, change, keep))
        except (struct.error, ValueError) as e:
            raise Unknown("not a contents list") from e

    def __len__(self):
        return len(self.items)

    def _get(self, place):
        return bytes(self.data[place[0]:place[0] + place[1]])

    def take(self, i, other, k):
        """Item i is now item k of another group: what its contents say about it. False when the two are not the same thing."""
        (who, change, keep), (who2, change2, keep2) = self.items[i], other.items[k]
        if len(keep) != len(keep2) or len(change) != len(change2):
            return False
        if self._get(who) != other._get(who2):             # the mod lists the same data under another id
            return self._get(change[0]) == other._get(change2[0])
        if [self._get(x) for x in keep] != [other._get(x) for x in keep2]:
            return False
        for to, of in zip(change, change2):
            self.data[to[0]:to[0] + to[1]] = other._get(of)
        return True
