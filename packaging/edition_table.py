"""Make the table with which the launcher puts a mod package for the US edition of NHL 24 into another edition (icehouse/edition.py).
    python packaging/edition_table.py <package, format 1> <the same package, format 2> <folder that holds the unmodified US `game`> <new table> [<editions\\CUSA37934.json>]

The editions hold the same items at other places in their .cas files, and a package is made of places. The table names the items
instead: which groups of the game's lists get which items, and which items the package copies from. It holds names, sizes and checksums,
none of the game's data. Format 1 is read for what the lists look like with the mod in, format 2 for where it copies from; with - instead, the table is only
good for format 1. With the list of an edition's own files a second file is made beside the table, for that edition: the parts of items that the package
needs as they are in the US edition, from the files that are not the same in both. It does hold data, and never goes into git."""
import bisect
import collections
import hashlib
import json
import lzma
import os
import struct
import sys

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
from icehouse import edition, lists, mods  # noqa: E402

ELSEWHERE = -(1 << 40)                      # before the start of every file
GRAIN = 256                                 # what differs inside the game's own files is looked for in blocks of this size


def say(*a):
    print(*a, flush=True)


def full(source, n):
    out = bytearray()
    while len(out) < n:
        data = source.read(n - len(out))
        if not data:
            sys.exit("The package is incomplete.")
        out += data
    return bytes(out)


def differs(a, b):
    """(from, to) of what is not the same: an item that only lies beside it is not written over."""
    x = int.from_bytes(a, "big") ^ int.from_bytes(b, "big")
    return len(a) - (x.bit_length() + 7) // 8, len(a) - ((x & -x).bit_length() - 1) // 8


def main(package, slim, root, target, files_of=None):
    m = mods.read(package)
    s = mods.read(slim) if slim != "-" else {"Format": 2, "Files": [], "Sources": []}
    if (m["Format"], s["Format"]) != (1, 2) or s["Files"] and edition.stamp(m) != edition.stamp(s):
        sys.exit("These are not the two forms of one package.")
    key = lambda path: path.replace("/", "\\")
    path_of = lambda name: os.path.join(root, *key(name).split("\\"))
    files = {key(f["Path"]): f for f in m["Files"] if f["Action"] == "patch"}
    if any(f["Action"] == "delete" for f in m["Files"]) or any(not name.endswith((".cas", ".toc")) for name in files):
        sys.exit("The package changes files that are neither .cas nor .toc.")
    for name, f in files.items():
        if mods._hash(path_of(name)) != f["StockSha256"].upper():
            sys.exit(f"{name} is not the game's own file.")
    say("the game's own files are right")
    cas = [key(f["Path"]) for f in m["Files"] if f["Action"] == "patch" and f["Path"].endswith(".cas")]
    number = {name: i for i, name in enumerate(cas)}
    stock = [files[name]["StockSize"] for name in cas]

    # where the package writes over the game's own data
    dirty = {}
    with open(package, "rb") as p:
        for name in cas:
            f, spots = files[name], []
            blob = mods._Blob(p, f["BlobOffset"], f["BlobLength"])
            with open(path_of(name), "rb") as game:
                for at, n in f["Ranges"]:
                    while n and at < f["StockSize"]:
                        k = min(1 << 20, n, f["StockSize"] - at)
                        new = full(blob, k)
                        game.seek(at)
                        old = game.read(k)
                        if new != old:
                            spots += [(at + i + a, at + i + b) for i in range(0, k, GRAIN) if new[i:i + GRAIN] != old[i:i + GRAIN]
                                      for a, b in [differs(new[i:i + GRAIN], old[i:i + GRAIN])]]
                        at, n = at + k, n - k
                    if at >= f["StockSize"]:
                        break
            dirty[name] = mods.joined(spots)
    say("written over inside the game's own files:", f"{sum(b - a for v in dirty.values() for a, b in v):,} bytes")

    def touched(ref):
        v = dirty.get(lists.cas(ref[0])) or []
        i = bisect.bisect_left(v, [ref[1] + ref[2]]) - 1
        return i >= 0 and v[i][1] > ref[1]

    # the lists without and with the mod
    own, after, items, holds = {}, {}, {}, collections.defaultdict(list)
    for at, _, names in sorted(os.walk(os.path.join(root))):
        for name in sorted(names):
            if name.endswith(".toc") and name != "layout.toc" and "Gen4b" in at:
                rel = os.path.relpath(os.path.join(at, name), root).replace(os.sep, "\\")
                own[rel] = lists.List(open(os.path.join(at, name), "rb").read())
    tocs = sorted(own)
    with open(package, "rb") as p:
        for i, toc in enumerate(tocs):
            places = {}
            for group, refs in own[toc].groups.items():
                for k, ref in enumerate(refs):
                    places.setdefault(ref, (i, group, k))
            for one, ref in own[toc].loose.items():
                places.setdefault(ref, (i, "#" + one.hex(), 0))
            for ref, who in places.items():
                items.setdefault(ref, who)
            if toc in files:
                f = files[toc]
                data = bytearray(open(path_of(toc), "rb").read())
                data = data[:f["ModSize"]] + bytes(max(0, f["ModSize"] - len(data)))
                blob = mods._Blob(p, f["BlobOffset"], f["BlobLength"])
                for at, n in f["Ranges"]:
                    data[at:at + n] = full(blob, n)
                if hashlib.sha256(data).hexdigest().upper() != f["ModSha256"].upper():
                    sys.exit(f"{toc} does not come out right.")
                after[toc] = lists.List(bytes(data), strict=False)
            else:
                after[toc] = own[toc]
    for ref in items:
        holds[lists.cas(ref[0])].append((ref[1], ref[1] + ref[2], ref))
    for v in holds.values():
        v.sort()
    say(f"{len(items):,} places in the game's own lists")

    numbered, listed = {}, []

    def item(ref):
        if ref not in numbered:
            i, who, k = items[ref]
            numbered[ref] = len(listed)
            listed.append([i, who, k, ref[2], mods._hash(path_of(lists.cas(ref[0])), "sha1", ref[1], ref[2])[:16].lower()])
        return numbered[ref]

    def cover(name, a, b):
        """[(from, to, item)] for a part of one of the game's own files; None for what belongs to no item."""
        v, out = holds.get(name, []), []
        while a < b:
            i = bisect.bisect_right(v, (a, 1 << 62)) - 1
            best = None
            for j in range(i, max(-1, i - 400), -1):       # items can lie inside others
                if v[j][1] > a and (best is None or v[j][1] > best[1]):
                    best = v[j]
                    if best[1] >= b:
                        break
            if best is None:
                to = min(b, v[i + 1][0]) if i + 1 < len(v) else b
                out.append((a, to, None))
            else:
                to = min(b, best[1])
                out.append((a, to, best[2]))
            a = to
        return out

    # the items that the package writes over get a new place, like all its others: a spot after what it adds to the same file
    spots = [dict() for _ in cas]                          # {(from, size): [place after the added part, item]}
    added = [files[name]["ModSize"] - size for name, size in zip(cas, stock)]
    ends = list(added)

    def spot(i, a, n, of):
        if (a, n) not in spots[i]:
            spots[i][a, n] = [ends[i], of]
            ends[i] += n
        return spots[i][a, n][0]

    def new(ref, own_refs=(), k=0):
        """A place for item k of a group, or for a loose item (without own_refs)."""
        name = lists.cas(ref[0])
        i = number.get(name)
        if i is not None and ref[1] >= stock[i]:
            return [i, ref[1] - stock[i], ref[2]]
        if ref not in items:
            sys.exit(f"A place that is neither new nor the game's own: {ref}")
        if touched(ref):
            return [i, spot(i, ref[1], ref[2], item(ref)), ref[2]]
        if k < len(own_refs) and own_refs[k] == ref:
            return k
        if ref in own_refs:                                # the mod's own item, which happens to be the same data as another one of the group
            if i is None:                                  # from a file that the mod leaves alone: into another, as from nowhere in it
                return [0, spot(0, ELSEWHERE - item(ref), ref[2], item(ref)), ref[2]]
            return [i, spot(i, ref[1], ref[2], item(ref)), ref[2]]
        return [-1, item(ref), ref[2]]

    changes = {}
    for toc in tocs:
        a, b, groups, loose, was = own[toc], after[toc], {}, {}, {}
        for group, refs in b.groups.items():
            before = a.groups.get(group, [])
            if refs != before or any(map(touched, refs)):
                groups[group] = [new(ref, before, k) for k, ref in enumerate(refs)]
                if before:
                    first = before[0]
                    was[group] = [len(before), mods._hash(path_of(lists.cas(first[0])), "sha1", first[1], first[2])[:16].lower()]
        for one, ref in b.loose.items():
            if ref != a.loose.get(one) or touched(ref):
                loose[one.hex()] = new(ref)
        if set(a.groups) - set(b.groups) or set(a.loose) - set(b.loose):
            sys.exit(f"The mod takes something out of {toc}. This table can't say that.")
        if groups or loose:
            changes[toc] = {"Plain": not b.coded, "Groups": groups, "Was": was, "Loose": loose}
            say(toc, f"{len(groups):,} groups, {len(loose):,} loose items")

    # what format 2 copies from the game, and from what it wrote itself inside the game's own files
    sources, copies, lost, kept = [key(x["Path"]) for x in s["Sources"]], collections.defaultdict(list), collections.Counter(), 0
    ops, wants = mods.OP.iter_unpack(mods._op_list(slim, s) if s["Files"] else b""), collections.defaultdict(list)
    needed = collections.defaultdict(list)                 # the same, without what only lands between items in the US file
    for f in s["Files"]:
        to, mine = iter(f["Ranges"]), number.get(key(f["Path"]))
        where, left = 0, 0
        for _ in range(f["Ops"]):
            kind, which, at, n = next(ops)
            if key(f["Path"]).endswith(".toc"):
                continue                                   # lists are made anew, not copied
            if kind == mods.DONE:
                name = key(s["Files"][which]["Path"])
                i = number.get(name)
                if i is None:
                    lost[f"copied from {name}"] += n
                elif at < stock[i]:
                    wanted = min(n, stock[i] - at)
                    if not any(a <= at and at + wanted <= a + size for a, size in spots[i]):
                        spot(i, at, wanted, None)
                        kept += wanted
            elif kind == mods.STOCK:
                wants[sources[which]].append((at, at + n))
            while n:
                if not left:
                    where, left = next(to)
                k = min(n, left)
                if kind == mods.STOCK:
                    if mine is None or where + k > stock[mine]:
                        needed[sources[which]].append((at, at + k))
                    else:
                        needed[sources[which]] += [(at + max(a, where) - where, at + min(a + size, where + k) - where)
                                                   for a, size in spots[mine] if a < where + k and where < a + size]
                where, left, at, n = where + k, left - k, at + k, n - k
    for name, places in wants.items():
        must = mods.joined(needed[name])
        for a, b in mods.joined(places):
            for x, y, ref in cover(name, a, b):
                if ref is None:
                    lost["belongs to no item: " + name] += sum(max(0, min(y, d) - max(x, c)) for c, d in must[max(0, bisect.bisect_right(must, [x]) - 1):bisect.bisect_left(must, [y])])
                    copies[name].append([x, y - x, -1, 0])
                else:
                    copies[name].append([x, y - x, item(ref), x - ref[1]])
    lost = {k: v for k, v in lost.items() if v}
    say("not covered:", lost or "nothing", f"- kept for later copies: {kept:,} bytes")
    if lost:
        sys.exit("The package copies data that no item holds. This table can't say that.")
    say(f"{len(listed):,} items of the game are needed, {sum(map(len, copies.values())):,} copies; "
        f"{sum(e - a for e, a in zip(ends, added)):,} bytes written over get a new place")

    # the checksum of what every file grows by: the same in every edition
    sums, refs_of = [], {i: ref for ref, i in numbered.items()}
    with open(package, "rb") as p:
        for i, name in enumerate(cas):
            f, h = files[name], hashlib.sha256()
            blob, held = mods._Blob(p, f["BlobOffset"], f["BlobLength"]), {}
            with open(path_of(name), "rb") as game:
                for a, n in spots[i]:
                    if a < 0:
                        place, at, _ = refs_of[ELSEWHERE - a]
                        with open(path_of(lists.cas(place)), "rb") as other:
                            other.seek(at)
                            held[a, n] = bytearray(other.read(n))
                        continue
                    game.seek(a)
                    held[a, n] = bytearray(game.read(n))
            order = sorted(held)
            for at, n in f["Ranges"]:
                while n:
                    k = min(mods.PIECE, n, *([stock[i] - at] if at < stock[i] else []))
                    data = full(blob, k)
                    if at < stock[i]:
                        edition.lay(held, order, at, data)
                    else:
                        h.update(data)
                    at, n = at + k, n - k
            for a_n in spots[i]:
                h.update(held[a_n])
            sums.append(h.hexdigest())
    heads = {}                                             # the contents lists of the groups that others take items from
    for change in changes.values():
        for refs in change["Groups"].values():
            for ref in refs:
                if not isinstance(ref, int) and ref[0] < 0:
                    i, who, *_ = listed[ref[1]]
                    if who.startswith("#"):
                        sys.exit("A group of the mod holds a loose item of the game. This table can't say that.")
                    if who not in heads.setdefault(str(i), {}):
                        place, at, size = own[tocs[i]].groups[who][0]
                        heads[str(i)][who] = mods._hash(path_of(lists.cas(place)), "sha1", at, size)[:16].lower()
    table = {"Form": edition.FORM, "Name": m["Name"], "Version": m["Version"], "Package": edition.stamp(m), "Lists": tocs,
             "Cas": [[name, stock[i], added[i], ends[i], sums[i]] for i, name in enumerate(cas)], "Items": listed, "Changes": changes, "Heads": heads,
             "Spots": [[[a, n, at, -1 if of is None else of] for (a, n), (at, of) in v.items()] for v in spots], "Copies": copies}
    data = lzma.compress(json.dumps(table, separators=(",", ":")).encode(), preset=9)
    with open(target, "wb") as out:
        out.write(data)
    say(f"{target}: {len(data):,} bytes")
    if files_of:
        rest(table, own, path_of, files_of, target)


def rest(table, own, path_of, files_of, target):
    with open(files_of, encoding="utf-8") as f:
        theirs, same = json.load(f), {}
    parts = collections.defaultdict(list)
    for rows in table["Copies"].values():
        for _, n, i, off in rows:
            parts[i].append((off, off + n))
    for rows in table["Spots"]:
        for _, n, _, i in rows:
            parts[i].append((0, n))
    parts.pop(-1, None)
    out, where = bytearray(), {}
    # alike beside alike: it packs better
    for i in sorted(parts, key=lambda i: (table["Items"][i][2] > 0, table["Items"][i][1], table["Items"][i][2])):
        toc, who, k, *_ = table["Items"][i]
        if who.startswith("#"):
            continue                                       # the loose items are the same: the lists give them the same ids and sizes
        place, at, _ = own[table["Lists"][toc]].groups[who][k]
        name = lists.cas(place)
        if name not in same:
            same[name] = mods._hash(path_of(name)) == theirs.get(name, [0, ""])[1].upper()
        if same[name]:
            continue
        where[i] = []
        with open(path_of(name), "rb") as f:
            for a, b in mods.joined(parts[i]):
                f.seek(at + a)
                where[i].append([a, b - a, len(out)])
                out += f.read(b - a)
    head = json.dumps({"Form": edition.FORM, "Package": table["Package"], "Items": where}, separators=(",", ":")).encode()
    title = os.path.basename(files_of)[:-5]
    data = lzma.compress(struct.pack(">I", len(head)) + head + out, preset=9)
    with open(f"{target[:-3]} {title}.xz", "wb") as f:
        f.write(data)
    say(f"for {title}: {len(where):,} items, {len(out):,} bytes, packed {len(data):,}")


if __name__ == "__main__":
    if len(sys.argv) not in (5, 6):
        sys.exit(__doc__)
    main(*sys.argv[1:])
