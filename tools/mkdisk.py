#!/usr/bin/env python3
# Copyright (C) 2026 phaedra042
# SPDX-License-Identifier: GPL-3.0-or-later
"""mkdisk.py [BOOT] GAME D64 - the game on a disk. The server copies it onto
each new player's first disk. Without BOOT there is no splash, and the game
itself is the first program."""
import sys
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "server"))
from logistica.d64 import D64
d = D64(name="LOGISTICA ULTIMA")
*boot, game, disk = sys.argv[1:]
if boot:
    d.write("LOGISTICA", open(boot[0], "rb").read(), "prg")         # the splash, which loads
d.write("POST FINEM" if boot else "LOGISTICA", open(game, "rb").read(), "prg")
open(disk, "wb").write(d.d)
print(disk, d.free_blocks(), "blocks free")
