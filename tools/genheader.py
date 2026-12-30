#!/usr/bin/env python3
# Copyright (C) 2026 phaedra042
# SPDX-License-Identifier: GPL-3.0-or-later
"""What the C64 and the server must agree on, written as client/gen.h."""
import sys
import zlib
from pathlib import Path
ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "server"))
from logistica import wire as W, rules as R

h = ("/* Copyright (C) 2026 phaedra042\n * SPDX-License-Identifier: GPL-3.0-or-later\n * made by tools/genheader.py - do not edit */\n" +
     "".join(f"#define {k} {v}\n" for k, v in dict(MAX_STEPS=R.MAX_STEPS, LETTER=R.LETTER, SATCHEL_ROOM=R.SATCHEL_ROOM, SEAT_ROOM=R.SEAT_ROOM,
                                                   VERSION=W.VERSION, WORDS_ROOM=R.WORDS_ROOM).items()))
# The build number goes up by itself whenever the game would come out different.
# Players' machines report it, and the server sends the new game to the others.
sources = b"".join((ROOT / "client" / f).read_bytes() for f in ("main.c", "asm.s", "ascii.h")) + h.encode()
stamp, book = f"{zlib.crc32(sources):08x}", ROOT / "client/BUILD"
number, was = book.read_text().split() if book.exists() else (0, "")
if stamp != was:
    number = int(number) + 1
    book.write_text(f"{number} {stamp}\n")
h += f'#define BUILD {number}\n#define BUILD_NAME "build {number}"\n#define UPDATE_ROOM {R.UPDATE_ROOM}U\n'
(ROOT / "client/gen.h").write_text(h)
