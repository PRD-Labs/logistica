#!/usr/bin/env python3
# Copyright (C) 2026 phaedra042
# SPDX-License-Identifier: GPL-3.0-or-later
"""This program is GPL, but the logo it converts is not: client/art/LICENSE.logo.

Turn client/art/prdlabs.png into the boot splash, client/splash.bin.

A high resolution C64 bitmap, packed: 8000 bytes of picture, then 1000 of
colour. Each is run-length coded as (count, byte) pairs and ends with a zero.

  makesplash.py [--preview FILE]
"""
import sys
from pathlib import Path
import numpy as np
from PIL import Image
ROOT = Path(__file__).resolve().parent.parent
#          background      white            red          green        blue
INKS = [(33, 37, 37), (240, 240, 234), (139, 0, 0), (0, 80, 0), (0, 69, 168)]
C64 = [0, 1, 2, 5, 6]                                     # the same, as C64 colours
SHOW = [(0, 0, 0), (255, 255, 255), (159, 78, 68), (92, 171, 94), (80, 69, 155)]
BOX = (128, 212, 896, 772)                                # the logo in the picture


def layers(tall):
    """How much of each ink lies under every C64 pixel of the logo, `tall` lines high."""
    im = np.asarray(Image.open(ROOT / "client/art/prdlabs.png").convert("RGB").crop(BOX)).astype(int)
    ink = ((im[:, :, None, :] - np.array(INKS)) ** 2).sum(3).argmin(2)
    w = round((BOX[2] - BOX[0]) * tall / (BOX[3] - BOX[1]))
    return np.stack([np.asarray(Image.fromarray(((ink == k) * 255).astype(np.uint8)).resize((w, tall), Image.BOX)) / 255
                     for k in range(5)], 2)


def place(art, y0, x0):
    """The logo on a 320 x 200 screen, one ink to each 8 x 8 cell as high
    resolution demands. Pixels of a second ink go dark rather than turn the
    wrong colour. Returns (picture as ink numbers, pixels lost)."""
    full = np.zeros((200, 320), int)
    full[y0:y0 + art.shape[0], x0:x0 + art.shape[1]] = art.argmax(2)
    cells = full.reshape(25, 8, 40, 8).transpose(0, 2, 1, 3)
    count = np.stack([(cells == k).sum((2, 3)) for k in range(1, 5)], 2)
    ink = np.where(count.any(2), count.argmax(2) + 1, 0)
    lost = (cells != 0) & (cells != ink[:, :, None, None])
    kept = np.where(lost, 0, cells)
    return kept.transpose(0, 2, 1, 3).reshape(200, 320), ink, int(lost.sum())


def convert():
    """Try every nearby size and position; keep the one that loses least."""
    best = None
    for tall in range(168, 185):
        art = layers(tall)
        cy, cx = (200 - tall) // 2, (320 - art.shape[1]) // 2
        for y in range(cy - 4, cy + 4):
            for x in range(cx - 4, cx + 4):
                got = place(art, y, x)
                if best is None or got[2] < best[2]:
                    best = (*got, tall, y, x)
    pic, ink, lost, *where = best
    print("size and place", where, "pixels lost", lost)
    bitmap = np.packbits((pic != 0).reshape(25, 8, 40, 8).transpose(0, 2, 1, 3).reshape(-1, 8), axis=1).tobytes()
    return bitmap, bytes(C64[k] << 4 for k in ink.flatten()), pic


def pack(data):
    out, i = bytearray(), 0
    while i < len(data):
        n = 1
        while n < 255 and i + n < len(data) and data[i + n] == data[i]:
            n += 1
        out += bytes([n, data[i]])
        i += n
    return bytes(out) + b"\0"


def preview(pic, path):
    im = Image.fromarray(np.array(SHOW, np.uint8)[pic])
    im.resize((960, 600), Image.NEAREST).save(path)


if __name__ == "__main__":
    bitmap, colours, pic = convert()
    data = pack(bitmap) + pack(colours)
    (ROOT / "client/splash.bin").write_bytes(data)
    print("splash", len(data), "bytes")
    if "--preview" in sys.argv:
        preview(pic, sys.argv[sys.argv.index("--preview") + 1])
