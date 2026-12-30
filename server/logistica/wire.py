# Copyright (C) 2026 phaedra042
# SPDX-License-Identifier: GPL-3.0-or-later
"""The binary inside the envelope. See docs/PROTOCOL.md."""
import struct
from pathlib import Path
from . import rules as R

VERSION = 1                     # of orders, reports and the wordlist alike. Nothing reads any other: change it with the format
SEND, WORK, RECALL, AMBITION, SPREAD, DEAL, MAKE, STUDY = range(1, 9)
ACCEPT, END = 1, 2
F_HORSE, F_BOAT, F_RIDER, F_SHIP, F_LEAD = 1, 2, 4, 8, 16
PACK_SHIFT = 5                  # top three bits: days of food past two for the messenger who takes the order

PHRASES = (Path(__file__).resolve().parents[2] / "data/phrases.txt").read_text().split("\n")
PHRASES = [p for p in PHRASES if p][:128]
_BY_LEN = sorted(((p.encode(), 128 + i) for i, p in enumerate(PHRASES)), key=lambda t: -len(t[0]))


class BadOrder(ValueError):
    pass


def squeeze(text):
    b = text.encode("ascii", "replace")
    out, i = bytearray(), 0
    while i < len(b):
        for p, tok in _BY_LEN:
            if b.startswith(p, i):
                out.append(tok)
                i += len(p)
                break
        else:
            out.append(b[i] if b[i] in (1, 10) or 32 <= b[i] < 127 else 63)
            i += 1
    return bytes(out)


def unsqueeze(b):
    return "".join(PHRASES[c - 128] if c > 127 else chr(c) for c in b)


def u16(n):
    return struct.pack("<H", max(0, min(65535, int(n))))


def pstr(s, limit=14):
    s = s.encode("ascii", "replace")[:limit]
    return bytes([len(s)]) + s


class Reader:
    def __init__(self, b):
        self.b, self.i = b, 0

    def take(self, n):
        if self.i + n > len(self.b):
            raise BadOrder("orders end too soon")
        self.i += n
        return self.b[self.i - n:self.i]

    def num(self, n):
        return int.from_bytes(self.take(n), "little")


# --- orders: client to server ---------------------------------------------
# On the wire an order speaks the wordlist's language (book.py): items, steps
# and commands by code. In here it is a plain dict the engine understands.

_SEND, _BAND, _COMMAND = 1, 2, 3


def _items(items):
    return bytes([len(items)]) + b"".join(bytes([i]) + u16(n) for i, n in items)


def pack_orders(seq, orders, book=0, client=0):
    """Places are named by handle: the warlord's own number for them."""
    from . import book as B
    out = bytearray([VERSION]) + u16(client) + u16(seq) + u16(book) + bytes([len(orders)])
    for o in orders:
        op, fl = o["op"], o.get("flags", 0)
        items = [(i, 1) for f, i in ((F_RIDER, B.RIDER), (F_HORSE, B.HORSES), (F_BOAT, B.BOAT), (F_SHIP, B.SHIP), (F_LEAD, B.LEAD)) if fl & f]
        if fl >> PACK_SHIFT:
            items.append((B.PACK, 2 + (fl >> PACK_SHIFT)))
        steps_ = []
        for v, a, n in o.get("steps", ()):
            if v in (R.LEARN, R.TEACH):
                steps_.append(((B.LEARN if v == R.LEARN else B.TEACH) + a, 0, 0))
            elif v in (R.OFFER, R.FOR) and good(a):
                steps_.append((v, B.goods_item(*good(a)), n))
                every = a >> 8 or every if v == R.FOR else a >> 8
                if v == R.FOR and every:
                    steps_.append((B.EVERY, 0, every))
            else:
                steps_.append((v, a, n))
        steps_ = bytes([len(steps_)]) + b"".join(bytes([v]) + u16(a) + u16(n) for v, a, n in steps_)
        if op == SEND:
            make = o.get("make", 0)
            items += [(i, o[k]) for i, k in ((B.MEN, "men"), (B.ARMS, "arms"), (B.CARTS, "carts"), (B.FOOD, "cargo"), (B.WOOD, "wood"), (B.FEED, "feed"), (B.WAGONS, "wagons"), *B.KIT.items(),
                                             (B.GUNS_OF + make if make else B.ANY_GUNS, "guns"),
                                             (B.ROUNDS_OF + make if make else B.ANY_ROUNDS, "rounds")) if o.get(k)]
            items += [(B.EXTRA + int(i), n) for i, n in o.get("stores", {}).items()]
            out += bytes([_SEND]) + u16(o["origin"]) + _items(items) + pstr(o.get("text", ""), R.LETTER) + steps_
        elif op == RECALL:
            out += bytes([_BAND, o["num"]]) + _items(items) + steps_
        else:
            code, values, name = {WORK: (B.WORK, o.get("work"), ""), SPREAD: (B.TELL, (), ""), AMBITION: (B.WISH + o.get("kind", 0), (o.get("n", 0),), o.get("name", "")),
                                  STUDY: (B.STUDY + (o.get("what") or 0), (), ""), MAKE: (B.MAKE + (o.get("what") or 0), (), ""), DEAL: (B.ACCEPT if o.get("what") == ACCEPT else B.END, (o.get("id", 0),), "")}[op]
            out += bytes([_COMMAND, code]) + u16(o.get("origin", 0)) + _items(items) + bytes([len(values)]) + b"".join(map(u16, values)) + pstr(name)
    return bytes(out)


def unpack_orders(b):
    """(number, the client's wordlist, [orders])"""
    r = Reader(b)
    if r.num(1) != VERSION:
        raise BadOrder("they are not from this game. If your next reports offer a newer one, install it and write them again")
    r.num(2)                                    # the engine, which client() tells
    seq, book, n = r.num(2), r.num(2), r.num(1)
    return seq, book, [_unpack(r) for _ in range(n)]


def client(b):
    """The build of the engine that wrote these orders."""
    return Reader(b[1:]).num(2)


def _unpack(r):
    from . import book as B
    shape = r.num(1)
    if shape == _SEND:
        o = dict(op=SEND, origin=r.num(2), men=1, arms=0, carts=0, cargo=0, wood=0, bows=0, shields=0, medium=0, heavy=0, metal=0, feed=0, wagons=0, iron={}, stores={})
    elif shape == _BAND:
        o = dict(op=RECALL, num=r.num(1))
    elif shape == _COMMAND:
        code = r.num(1)
        o = dict(origin=r.num(2))
    else:
        raise BadOrder(f"unknown order {shape}")
    o["flags"] = each = 0
    for _ in range(r.num(1)):
        i, n = r.num(1), r.num(2)
        flag = {B.RIDER: F_RIDER, B.HORSES: F_HORSE, B.BOAT: F_BOAT, B.SHIP: F_SHIP, B.LEAD: F_LEAD}.get(i)
        field = {B.MEN: "men", B.ARMS: "arms", B.CARTS: "carts", B.FOOD: "cargo", B.WOOD: "wood", B.FEED: "feed", B.WAGONS: "wagons", **B.KIT}.get(i)
        g = (R.GUNS, 0) if i == B.ANY_GUNS else (R.ROUNDS, 0) if i == B.ANY_ROUNDS else B.item_goods(i)
        if i == B.PACK:
            o["flags"] |= (min(max(n, 2), 9) - 2) << PACK_SHIFT
        elif flag:
            o["flags"] |= flag
        elif shape != _SEND:
            raise BadOrder("only a party setting out can take things")
        elif field:
            o[field] = min(n, 255) if field == "carts" else n
        elif i == B.RATIONS_EACH:
            each = min(n, R.BACK_MAX)
        elif g and g[0] in (R.GUNS, R.ROUNDS):      # make 0: whatever there is most of
            o["iron"].setdefault(str(g[1]), [0, 0])[g[0] - R.GUNS] = n
        elif g and g[0] >= R.FIRST_EXTRA:
            o["stores"][str(i - B.EXTRA)] = n
        else:
            raise BadOrder(f"nobody can take that ({i})")
    if shape == _COMMAND:
        values = [r.num(2) for _ in range(r.num(1))]
        name, one = text(r), (values or [0])[0]
        if code == B.WORK:
            if len(values) != len(R.JOBS) or sum(values) != 10:
                raise BadOrder("work shares must add up to ten")
            o.update(op=WORK, work=values)
        elif code in (B.ACCEPT, B.END):
            o.update(op=DEAL, id=one, what=ACCEPT if code == B.ACCEPT else END)
        elif code == B.TELL:
            o["op"] = SPREAD
        elif B.STUDY <= code < B.STUDY + len(R.SUBJECTS):
            o.update(op=STUDY, what=code - B.STUDY)
        elif B.MAKE <= code < B.MAKE + len(R.MAKING):
            o.update(op=MAKE, what=code - B.MAKE)
        elif B.WISH < code <= B.WISH + max(R.AMBITIONS):
            o.update(op=AMBITION, kind=code - B.WISH, n=one, name=name)
        else:
            raise BadOrder(f"unknown command {code}")
        return o
    if shape == _SEND:
        o["men"] = max(1, o["men"])
        if each > R.BACK_LOAD:
            o["cargo"] = min(65535, o["cargo"] + o["men"] * (each - R.BACK_LOAD))
        o["text"] = text(r)
    o["steps"] = steps(r)
    return o


def steps(r):
    from . import book as B
    out = []
    for _ in range(r.num(1)):
        v, a, n = r.num(1), r.num(2), r.num(2)
        if v == B.EVERY:
            if len(out) < 2 or out[-2][0] != R.OFFER or not 1 <= n <= 255:
                raise BadOrder("every how many days?")
            out[-2][1] |= n << 8
            continue
        for base, verb in ((B.LEARN, R.LEARN), (B.TEACH, R.TEACH)):
            if base <= v < base + len(R.SUBJECTS):
                v, a, n = verb, v - base, 0
        if v in (R.OFFER, R.FOR):
            g = B.item_goods(a)
            a = pack_good(*g) if g else 0
        out.append([v, a, n])
    if not 0 < len(out) <= R.MAX_STEPS:
        raise BadOrder(f"a slip holds 1 to {R.MAX_STEPS} steps")
    if any(not (R.GO <= v <= R.FOR or v in (R.CUT, R.LEARN, R.TEACH)) or v == R.HEAD and not 1 <= a <= 8 for v, a, n in out):
        raise BadOrder("a step makes no sense")
    for i, (v, a, n) in enumerate(out):
        pair = v == R.OFFER and i + 1 < len(out) and out[i + 1][0] == R.FOR or v == R.FOR and i and out[i - 1][0] == R.OFFER
        if v in (R.OFFER, R.FOR) and not (pair and good(a) and n):
            raise BadOrder("an offer is so much of this for so much of that")
    return out


def pack_good(kind, make=0, every=0):
    return kind | make << 5 | every << 8


def good(a):
    """(kind, make) or None. Guns and rounds have a make, nothing else does."""
    kind, make = a & 31, a >> 5 & 7
    if not (R.FOOD <= kind < R.FIRST_EXTRA + len(R.EXTRAS) or R.TEACHING <= kind < R.TEACHING + len(R.SUBJECTS)) or (kind in (R.GUNS, R.ROUNDS)) != (1 <= make < len(R.MAKES)):
        return None
    return kind, make


def text(r):
    return "".join(c for c in r.take(r.num(1)).decode("latin-1") if " " <= c <= "~")


# --- reports: server to client --------------------------------------------

GONE, OWN, FREE, RIVAL, DEPOT, BAND, COURIER, RUIN = range(8)


def pack_mark(m):
    return bytes([m["kind"], m.get("num", 0)]) + u16(m.get("h", 0)) + u16(m.get("day", 0)) + \
        u16(m.get("a", 0)) + u16(m.get("b", 0)) + pstr(m.get("name", ""))


PAIR, LINE = 1, 2               # the two things the seat's books are made of
SEATBOOKS, MARKS, TEXTS = b"BMT"


def _section(tag, data):
    return bytes([tag]) + u16(len(data)) + data


def pack_report(serial, day, ack, h, book, books, marks, texts):
    """books: what the warlord can see for himself, ready to be shown, as
    (label, number, alarm) or (line of text, colour). The client does not know
    what any of it means. It skips sections it has never heard of."""
    b = b""
    for e in books:
        e = bytes([PAIR]) + pstr(e[0], 9) + min(int(e[1]), 0xFFFFFF).to_bytes(3, "little") + bytes([e[2]]) if len(e) == 3 else \
            bytes([LINE, e[1]]) + squeeze(e[0]) + b"\0"
        if len(b) + len(e) <= R.SEAT_ROOM:
            b += e
    return bytes([VERSION]) + u16(serial) + u16(day) + u16(ack) + u16(h) + u16(book) + _section(SEATBOOKS, b) + \
        _section(MARKS, b"".join(pack_mark(m) for m in marks)) + _section(TEXTS, b"".join(squeeze(t) + b"\0" for t in texts))


def unpack_report(b):
    """The Python twin of the C64's reader; used by tests."""
    r = Reader(b)
    r.num(1)
    d = dict(serial=r.num(2), day=r.num(2), ack=r.num(2), h=r.num(2), book=r.num(2), books={}, lines=[], marks=[], texts=[])
    while r.i < len(b):
        tag = r.num(1)
        s = Reader(r.take(r.num(2)))
        while s.i < len(s.b):
            if tag == SEATBOOKS and s.num(1) == PAIR:
                label = s.take(s.num(1)).decode()
                d["books"][label] = s.num(3)
                s.num(1)
            elif tag == MARKS:
                d["marks"].append(dict(kind=s.num(1), num=s.num(1), h=s.num(2), day=s.num(2), a=s.num(2), b=s.num(2),
                                       name=s.take(s.num(1)).decode()))
            else:
                if tag == SEATBOOKS:
                    s.num(1)
                end = s.b.index(b"\0", s.i)
                d["lines" if tag == SEATBOOKS else "texts"].append(unsqueeze(s.take(end - s.i)))
                s.num(1)
    return d
