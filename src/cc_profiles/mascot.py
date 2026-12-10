# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 Andrea Iannarone
"""cc-profiles: the mascot, the one drawing every logo and icon comes from.

A round sprout with two small leaves on a short stem, in blue: two of them, one behind the other, are the logo
(two profiles). The favicons (web.py), the Mac and Linux app icon (macapp.py) and, through
scripts/make_logo.py, the SVGs of the page header, the docs site and docs/assets, are all
drawn from DRAWING; the plugin's icon (the two c of the name, one behind the other) only takes its blues. A test
checks that the generated files match.
Imports nothing, so any module may use it.
"""

# 12 columns × 10 rows. "#" body, "o" eye (body-coloured underneath, so an eye that moves
# or closes never leaves a hole), "l" leaf (body-coloured, the part that wiggles).
DRAWING = ("....ll.ll...",
           "......l.....",
           "...######...",
           "..########..",
           ".##o####o##.",
           ".##o####o##.",
           ".##########.",
           ".##########.",
           "..########..",
           "..##....##..")
WIDTH, HEIGHT = len(DRAWING[0]), len(DRAWING)

FRONT = "#0969da"       # the mascot in front, the primary buttons (white text on it: 5.19:1)
BACK_LIGHT = "#9ecbff"  # the one behind, on a light background
BACK_DARK = "#1f4f8f"   # the one behind, on a dark background
EYE = "#ffffff"         # the eyes, and the text of the primary buttons

# The one behind is the same drawing moved 6 pixels right and 2 up; the pair fits 18 × 12.
BACK_SHIFT = (6, -2)
PAIR_WIDTH, PAIR_HEIGHT = WIDTH + BACK_SHIFT[0], HEIGHT - BACK_SHIFT[1]


def rgb(hex_color):
    return tuple(int(hex_color[i:i + 2], 16) for i in (1, 3, 5))


def favicon_grid():
    """One mascot in a 12 × 12 square, a row of margin above and below: "#" body, "o" eye."""
    blank = "." * WIDTH
    return (blank,) + tuple(row.replace("l", "#") for row in DRAWING) + (blank,)


def pair_grid():
    """The two mascots, 18 × 12, as one flat picture: "#" and "o" the one in front, "b" and "e"
    the one behind. A pixel of the one behind touching the one in front (corners too) is left
    out, so a 1-pixel gap of background parts them."""
    front_y = -BACK_SHIFT[1]
    cells = {}
    for y, row in enumerate(DRAWING):
        for x, c in enumerate(row):
            if c != ".":
                cells[(x, y + front_y)] = "o" if c == "o" else "#"
    front = set(cells)
    for y, row in enumerate(DRAWING):
        for x, c in enumerate(row):
            p = (x + BACK_SHIFT[0], y + front_y + BACK_SHIFT[1])
            if c == "." or any((p[0] + dx, p[1] + dy) in front for dx in (-1, 0, 1) for dy in (-1, 0, 1)):
                continue
            cells[p] = "e" if c == "o" else "b"
    return tuple("".join(cells.get((x, y), ".") for x in range(PAIR_WIDTH)) for y in range(PAIR_HEIGHT))


def runs(grid, chars):
    """(x, y, width) of each horizontal run of the given characters, row by row."""
    out = []
    for y, row in enumerate(grid):
        x = 0
        while x < len(row):
            if row[x] in chars:
                start = x
                while x < len(row) and row[x] in chars:
                    x += 1
                out.append((start, y, x - start))
            else:
                x += 1
    return out
