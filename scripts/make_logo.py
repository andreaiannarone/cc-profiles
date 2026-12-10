#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 Andrea Iannarone
"""Draw every logo file from the mascot in src/cc_profiles/mascot.py, and the plugin's icon.

    python scripts/make_logo.py           # write the files
    python scripts/make_logo.py --check   # exit 1 if one of them differs (a test runs this)

Writes the animated logo of the page header (inside src/cc_profiles/static/index.html) and
of the docs site (docs/_includes/logo.svg); the still SVGs of docs/assets (logo-mark, logo
with its name, logo-light and logo-dark for the README, favicon); and the plugin's icon,
plugin/.claude-plugin/icon.png, two profile cards in the mascot's colours but without the
mascot: the Claude plugin directory refused both mascots (the orange and the blue one) as
Claude's logo. The favicons served by the app and the Mac and Linux icon
are drawn at run time from the same module (web.py, macapp.py). Standard library only.
"""
import os
import re
import struct
import sys
import zlib

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, "src"))
from cc_profiles import mascot as m  # noqa: E402

U = 7  # one pixel of the drawing, in SVG units: the pair is 126 × 84
FRONT_Y = -m.BACK_SHIFT[1]  # the one in front starts 2 rows down, the one behind at the top

INDEX = os.path.join(ROOT, "src", "cc_profiles", "static", "index.html")
INCLUDE = os.path.join(ROOT, "docs", "_includes", "logo.svg")
ASSETS = os.path.join(ROOT, "docs", "assets")
ICON = os.path.join(ROOT, "plugin", ".claude-plugin", "icon.png")


def rect(x, y, w, cls=None, h=1, unit=U, dy=0):
    c = f'class="{cls}" ' if cls else ""
    return f'<rect {c}x="{x * unit}" y="{(y + dy) * unit}" width="{w * unit}" height="{h * unit}"/>'


def animated_mascot(side):
    """One mascot of the header logo: a 1-pixel border of background colour under it (g.lg-e,
    the gap between the two when they move), the body, its eyes. Leaves are .lg-leaf."""
    def body(cls):
        out = []
        for x, y, w in m.runs(m.DRAWING, "l#o"):
            leaf = m.DRAWING[y][x] == "l"
            out.append(rect(x, y, w, " ".join(c for c in (cls, "lg-leaf" if leaf else "") if c) or None, dy=FRONT_Y))
        return "".join(out)
    eyes = "".join(rect(x, y, w, "lg-eye", dy=FRONT_Y) for x, y, w in m.runs(m.DRAWING, "o"))
    return f'<g class="lg-e">{body(None)}</g>{body(side)}{eyes}'


def animated_logo(attrs):
    dx, dy = m.BACK_SHIFT[0] * U, m.BACK_SHIFT[1] * U
    return (f'<svg class="logo" {attrs} viewBox="0 0 {m.PAIR_WIDTH * U} {m.PAIR_HEIGHT * U}" shape-rendering="crispEdges">'
            f'<g class="m-back"><g transform="translate({dx} {dy})">{animated_mascot("lg-back")}</g></g>'
            f'<g class="m-front">{animated_mascot("lg-front")}</g></svg>')


def pair_rects():
    grid = m.pair_grid()
    lines = [rect(x, y, w, "back") for x, y, w in m.runs(grid, "be")]
    lines += [rect(x, y, w, "front") for x, y, w in m.runs(grid, "#o")]
    lines += [rect(x, y, w, "eye") for x, y, w in m.runs(grid, "oe")]
    return "".join(f"  {line}\n" for line in lines)


WORD_STYLE = ('    text { font-family: ui-monospace, "SF Mono", Menlo, Consolas, "DejaVu Sans Mono", monospace; '
              'font-size: 44px; font-weight: 600; letter-spacing: -1px; }\n')
CC_DARK = "#4493f8"  # "cc-" on a dark background: the dark theme's link blue (6.1:1), the mascot's is too dark
WORD = '  <text x="148" y="57"><tspan class="cc">cc-</tspan><tspan class="word">profiles</tspan></text>\n'


def still_logo(word, theme):
    """theme: "auto" (follows the system), "light" or "dark"."""
    width = 456 if word else m.PAIR_WIDTH * U
    height = m.PAIR_HEIGHT * U
    back = m.BACK_DARK if theme == "dark" else m.BACK_LIGHT
    ink = "#f0f6fc" if theme == "dark" else "#1f2328"
    style = f"    .back {{ fill: {back}; }}\n    .front {{ fill: {m.FRONT}; }}\n    .eye {{ fill: {m.EYE}; }}\n"
    if word:
        cc = CC_DARK if theme == "dark" else m.FRONT
        style += f"    .word {{ fill: {ink}; }}\n    .cc {{ fill: {cc}; }}\n" + WORD_STYLE
    if theme == "auto":
        dark = f"      .back {{ fill: {m.BACK_DARK}; }}\n" + (f"      .word {{ fill: #f0f6fc; }}\n      .cc {{ fill: {CC_DARK}; }}\n" if word else "")
        style += f"    @media (prefers-color-scheme: dark) {{\n{dark}    }}\n"
    return (f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 {width} {height}" width="{width}" height="{height}" '
            f'role="img" aria-label="cc-profiles" shape-rendering="crispEdges">\n  <style>\n{style}  </style>\n'
            + pair_rects() + (WORD if word else "") + "</svg>\n")


def favicon_svg():
    grid = m.favicon_grid()
    lines = [rect(x, y, w, "body", unit=1) for x, y, w in m.runs(grid, "#o")]
    lines += [rect(x, y, w, "eye", unit=1) for x, y, w in m.runs(grid, "o")]
    return (f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 {m.WIDTH} {m.WIDTH}" width="32" height="32" '
            f'shape-rendering="crispEdges">\n  <style>.body {{ fill: {m.FRONT}; }} .eye {{ fill: {m.EYE}; }}</style>\n'
            + "".join(f"  {line}\n" for line in lines) + "</svg>\n")


# The plugin's icon: a profile card (a picture and two lines of text, in white) in front of
# another, moved CARD_SHIFT right and up, with a gap of background between them.
CARD = (".#######.",
        "#########",
        "#oo######",
        "#oo######",
        "#########",
        "#ooooo###",
        "#########",
        "#oooo####",
        ".#######.")
CARD_SHIFT = (4, -4)


def cards_grid():
    """The two cards, 13 × 13: "#" and "o" the one in front, "b" the one behind. A pixel of
    the one behind touching the one in front (corners too) is left out, as in pair_grid()."""
    dx, dy = CARD_SHIFT
    cells = {}
    for y, row in enumerate(CARD):
        for x, c in enumerate(row):
            if c != ".":
                cells[(x, y - dy)] = c
    front = set(cells)
    for y, row in enumerate(CARD):
        for x, c in enumerate(row):
            p = (x + dx, y)
            if c != "." and not any((p[0] + i, p[1] + j) in front for i in (-1, 0, 1) for j in (-1, 0, 1)):
                cells[p] = "b"
    return tuple("".join(cells.get((x, y), ".") for x in range(len(CARD[0]) + dx))
                 for y in range(len(CARD) - dy))


def icon_png(cell=64, side=1024):
    """The plugin's icon: the two cards, centred on the dark background, 1024 × 1024."""
    grid = cards_grid()
    colors = {"#": m.rgb(m.FRONT), "o": m.rgb(m.EYE), "b": m.rgb(m.BACK_DARK)}
    bg = m.rgb("#06080b")
    left, top = (side - len(grid[0]) * cell) // 2, (side - len(grid) * cell) // 2
    blank = bytes(bg) * side
    rows = []
    for py in range(side):
        gy = (py - top) // cell
        if py < top or gy >= len(grid):
            rows.append(b"\0" + blank)
            continue
        row = b"".join(bytes(colors.get(c, bg)) * cell for c in grid[gy])
        rows.append(b"\0" + bytes(bg) * left + row + bytes(bg) * (side - left - len(row) // 3))

    def chunk(kind, data):
        return struct.pack(">I", len(data)) + kind + data + struct.pack(">I", zlib.crc32(kind + data))
    return (b"\x89PNG\r\n\x1a\n" + chunk(b"IHDR", struct.pack(">IIBBBBB", side, side, 8, 2, 0, 0, 0))
            + chunk(b"IDAT", zlib.compress(b"".join(rows), 9)) + chunk(b"IEND", b""))


HEADER_LOGO = re.compile(r'<svg class="logo"[^>]*aria-hidden="true".*?</svg>', re.S)
INLINE_FAVICON = re.compile(r'(<link rel="icon" type="image/svg\+xml" href=")data:image/svg\+xml,[^"]*"')


def data_uri(svg):
    """favicon.svg on one line, escaped as the page's <link rel="icon"> holds it."""
    s = " ".join(line.strip() for line in svg.strip().splitlines())
    for a, b in (("%", "%25"), ("<", "%3C"), (">", "%3E"), ('"', "%22"), ("{", "%7B"), ("}", "%7D"), ("#", "%23")):
        s = s.replace(a, b)
    return "data:image/svg+xml," + s


def outputs():
    """{path: content} for every file this script writes."""
    with open(INDEX, encoding="utf-8") as f:
        index = f.read()
    header = animated_logo('aria-hidden="true"')
    if not HEADER_LOGO.search(index) or not INLINE_FAVICON.search(index):
        sys.exit(f"No header logo (<svg class=\"logo\" … aria-hidden=\"true\">) or inline favicon in {INDEX}")
    index = HEADER_LOGO.sub(lambda _: header, index, count=1)
    index = INLINE_FAVICON.sub(lambda mt: mt.group(1) + data_uri(favicon_svg()) + '"', index, count=1)
    return {
        INDEX: index,
        INCLUDE: animated_logo('role="img" aria-label="cc-profiles"') + "\n",
        os.path.join(ASSETS, "logo-mark.svg"): still_logo(False, "auto"),
        os.path.join(ASSETS, "logo.svg"): still_logo(True, "auto"),
        os.path.join(ASSETS, "logo-light.svg"): still_logo(True, "light"),
        os.path.join(ASSETS, "logo-dark.svg"): still_logo(True, "dark"),
        os.path.join(ASSETS, "favicon.svg"): favicon_svg(),
        ICON: icon_png(),
    }


def main():
    check = "--check" in sys.argv[1:]
    stale = []
    for path, content in outputs().items():
        data = content if isinstance(content, bytes) else content.encode("utf-8")
        try:
            with open(path, "rb") as f:
                current = f.read()
        except OSError:
            current = None
        if current == data:
            continue
        stale.append(os.path.relpath(path, ROOT))
        if not check:
            with open(path, "wb") as f:
                f.write(data)
    if check and stale:
        print("Out of date, run scripts/make_logo.py: " + ", ".join(stale))
        sys.exit(1)
    for name in stale:
        print("wrote", name)


if __name__ == "__main__":
    main()
