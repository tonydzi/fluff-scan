#!/usr/bin/env python3
"""Draw assets/icon.png (512x512 RGBA "marked-up page" glyph) with the Python standard library only.

What it does: paints a rounded dark page with six grey text lines; three pieces of the lines are painted
amber (flagged filler) and one green tick block sits in the corner. The pixel buffer is written as a PNG
through zlib (IHDR + IDAT + IEND chunks).
Why stdlib: the repo has no dependencies, and the icon must be reproducible by anyone with Python 3.9+.
Usage: python tools/make_icon.py [out.png]   (default: assets/icon.png next to this repo)
Does NOT: anti-alias, read fonts, or need Pillow.
"""
import os
import struct
import sys
import zlib

W = H = 512
BG = (0, 0, 0, 0)
PAGE = (24, 32, 48, 255)
LINE = (148, 163, 184, 255)
FLAG = (245, 158, 11, 255)
OK = (34, 197, 94, 255)

# Text lines: (y, x0, x1). Flags: (line index, x0, x1) painted over the line in amber.
LINES = [(112, 96, 416), (168, 96, 384), (224, 96, 416), (280, 96, 336), (336, 96, 416), (392, 96, 288)]
FLAGS = [(0, 232, 336), (2, 96, 184), (4, 296, 416)]
BAR = 24  # line thickness in pixels


def inside_round_rect(x, y, x0, y0, x1, y1, r):
    """True if pixel (x, y) is inside the rectangle [x0, x1) x [y0, y1) with corner radius r."""
    if not (x0 <= x < x1 and y0 <= y < y1):
        return False
    cx = min(max(x, x0 + r), x1 - 1 - r)
    cy = min(max(y, y0 + r), y1 - 1 - r)
    return (x - cx) ** 2 + (y - cy) ** 2 <= r * r


def pixel(x, y):
    """Colour of one pixel of the glyph (layers from top to bottom: flags, tick block, lines, page)."""
    if not inside_round_rect(x, y, 40, 40, 472, 472, 56):
        return BG
    for idx, x0, x1 in FLAGS:
        ly = LINES[idx][0]
        if inside_round_rect(x, y, x0, ly, x1, ly + BAR, 10):
            return FLAG
    if inside_round_rect(x, y, 336, 384, 416, 424, 12):  # "clean" marker in the bottom right corner
        return OK
    for ly, x0, x1 in LINES:
        if inside_round_rect(x, y, x0, ly, x1, ly + BAR, 10):
            return LINE
    return PAGE


def png(width, height, rows):
    """Encode RGBA rows (lists of 4-tuples) as PNG bytes."""
    raw = b"".join(b"\x00" + bytes(c for px in r for c in px) for r in rows)  # filter type 0 per row

    def chunk(kind, data):
        return struct.pack(">I", len(data)) + kind + data + struct.pack(">I", zlib.crc32(kind + data) & 0xFFFFFFFF)
    ihdr = struct.pack(">IIBBBBB", width, height, 8, 6, 0, 0, 0)  # 8-bit RGBA
    return b"\x89PNG\r\n\x1a\n" + chunk(b"IHDR", ihdr) + chunk(b"IDAT", zlib.compress(raw, 9)) + chunk(b"IEND", b"")


def main():
    """Write the icon to the path given as the first argument, or to assets/icon.png in this repo."""
    out = sys.argv[1] if len(sys.argv) > 1 else os.path.join(os.path.dirname(os.path.dirname(
        os.path.abspath(__file__))), "assets", "icon.png")
    with open(out, "wb") as f:
        f.write(png(W, H, [[pixel(x, y) for x in range(W)] for y in range(H)]))
    print(out)


if __name__ == "__main__":
    main()
