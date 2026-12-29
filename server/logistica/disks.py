# Copyright (C) 2026 phaedra042
# SPDX-License-Identifier: GPL-3.0-or-later
"""What goes between the server and a player: a .d64 disk, or its files.

  the first disk   the game, CODEBOOK and INBOX. LOAD"*",8 and RUN.
  a report disk    INBOX: reports, and the rulebook if his C64 needs it.
                   UPDATE 1, 2...: the current game, if his is older
  an order disk    the player's own disk, with the OUTBOX his machine wrote

Somebody with a real C64 cannot do much with an image. His first disk is made
for him; after that he gets the files of the report disk as they are, for his
machine to save, and may send his OUTBOX the same way.

Text on a disk is PETSCII. Everything the server writes there is in capitals
and digits, which PETSCII and ASCII share, with a carriage return ending each
line. What comes back is read whichever way it was saved.
"""
import re
from pathlib import Path
from . import book, cipher, rules as R
from .d64 import D64

GAME = Path(__file__).resolve().parents[2] / "build/logistica.d64"
SIZES = (174848, 175531, 196608, 197376)        # 35 or 40 tracks, with or without error bytes
PROGRAMS = ("LOGISTICA", "POST FINEM")           # the splash that loads the game, and the game
ROOM = 370 * 254                                # for INBOX, beside the game and a campaign
CATCH_UP = 8                                    # satchels repeated for somebody who may have missed a disk


def to_petscii(text):
    return bytes(13 if c == "\n" else ord(c) for c in text.upper() if c == "\n" or " " <= c <= "Z")


def from_petscii(data):
    """Capitals whether the file holds PETSCII, shifted PETSCII or ASCII."""
    out = []
    for c in data:
        if 0x61 <= c <= 0x7A:
            c -= 0x20
        elif 0xC1 <= c <= 0xDA:
            c -= 0x80
        elif c == 0xA0:
            c = 0x20
        out.append("\n" if c in (10, 13) else chr(c) if 0x20 <= c <= 0x5F else " ")
    return "".join(out)


def looks_like(name, data):
    return (name or "").lower().endswith(".d64") or len(data) in SIZES


def is_outbox(data):
    return len(data) < 100_000 and "+++ LOGISTICA" in from_petscii(data)


def outbox(data):
    """The coded orders on a player's disk, or in the OUTBOX itself, as text."""
    if is_outbox(data):
        return from_petscii(data)
    try:
        got = D64(data[:174848]).read("OUTBOX")
    except (ValueError, IndexError) as e:
        raise cipher.Garbled(f"that disk cannot be read ({e})")
    if not got:
        raise cipher.Garbled("there is no OUTBOX on that disk. Write your orders, then press S to seal them")
    return from_petscii(got)


def _mark(n):
    """A different disk ID every time: a 1541 tells disks apart by nothing else."""
    a = "ABCDEFGHJKLMNPQRSTUVWXYZ0123456789"
    return a[n // len(a) % len(a)] + a[n % len(a)]


def game():
    """(build, file name, program): the game as players should have it."""
    if not GAME.exists():
        raise FileNotFoundError(f"{GAME} is missing: run make")
    disk = D64(GAME.read_bytes())
    name = [n for n in PROGRAMS if disk.read(n)][-1]
    program = disk.read(name)
    return int(re.search(rb"build (\d{1,5})\0", program)[1]), name, program


def updates(w):
    """The current game in parts that an old one can check and install. The
    layout is for ever: any game, however old, must be able to read it."""
    build, name, program = game()
    size = R.UPDATE_ROOM - 40
    parts = [program[i:i + size] for i in range(0, len(program), size)]
    return [cipher.sign(bytes(w["key"]), cipher.UPDATE, w["id"], b"\1" + build.to_bytes(2, "little") + bytes([n, len(parts), len(name)]) +
                        name.encode() + part) for n, part in enumerate(parts, 1)]


def files(db, w, first, last, starter=False):
    """[(name, bytes)]: what a C64 will read, holding satchels first..last."""
    rows = db.execute("SELECT * FROM payload WHERE warlord=%s AND serial BETWEEN %s AND %s ORDER BY serial", (w["id"], first, last)).fetchall()
    texts, size = [], 0
    rules = b""
    if starter or w["book"] != book.number():   # his C64 has not shown that it knows the current rules
        rules = to_petscii(cipher.armour(cipher.seal(bytes(w["key"]), cipher.RULEBOOK, w["id"], book.message())))
        size = len(rules)
    for r in reversed(rows):                    # if they will not all fit, the oldest go
        t = to_petscii(cipher.wrap(w, r["plain"]))
        size += len(t)
        if size > ROOM:
            break
        texts.insert(0, t)
    out = [("INBOX", rules + b"".join(texts))] if texts else []
    if not starter and (w["client"] or 0) < game()[0]:
        out += [(f"UPDATE {n}", part) for n, part in enumerate(updates(w), 1)]
    return out


def make(db, w, first, last, starter=False):
    """The same on a disk. starter: with the game and the codebook."""
    r = db.execute("SELECT day FROM payload WHERE warlord=%s AND serial=%s", (w["id"], last)).fetchone()
    day = r["day"] if r else 0
    d = D64(name=f"LU {w['name']}"[:16] if starter else f"REPORTS DAY {day}", did=_mark(w["id"] * 37 + last * 5 + starter))
    if starter:
        game()
        ours = D64(GAME.read_bytes())
        for name in PROGRAMS:
            program = ours.read(name)
            if program:                         # built without the splash, there is only the one
                d.write(name, program, "prg")
        d.write("CODEBOOK", to_petscii(cipher.codebook(w["id"], bytes(w["key"])) + "\n"))
    for name, data in files(db, w, first, last, starter):
        d.write(name, data)
    return bytes(d.d)


def due(db, w):
    """(first, last, starter): what to put on the disk he should get now. The
    very first carries the game. Later ones repeat what he may not have seen."""
    rows = db.execute("SELECT serial, day FROM payload WHERE warlord=%s ORDER BY serial DESC", (w["id"],)).fetchall()
    if not rows:
        return None
    last, today = rows[0]["serial"], rows[0]["day"]
    if rows[-1]["day"] == today:
        return rows[-1]["serial"], last, True
    new = [r["serial"] for r in rows if r["day"] == today]
    old = [r["serial"] for r in rows if w["last_order_day"] < r["day"] < today][:CATCH_UP]
    return min(new + old), last, False
