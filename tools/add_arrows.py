"""Add pixel symbols to the 3x5 bitmap TTF: arrows U+2191 up, U+2193 down, pause U+23F8,
thin space U+2009, hair space U+200A, punctuation space U+2008 (colon width), a clearer W (the 3 px wide one
looks like an H) and a 7 with a slanted stem."""
import sys
from fontTools.ttLib import TTFont
from fontTools.pens.ttGlyphPen import TTGlyphPen
path = sys.argv[1]
f = TTFont(path)
P = 2048 / 6  # one pixel in font units (font rounds down: 341, 682, 1024, ...)
def u(v): return int(v * P)
# Glyphs drawn on the LED grid: at size 12 one font pixel is 2x2 LEDs, so
# these use half pixels (10 rows = full 5 px height). "#" = lit LED, top row first.
UP = ["..#..",
      ".###.",
      "#####",
      "..#..",
      "..#..",
      "..#..",
      "..#..",
      "..#..",
      "..#..",
      "..#.."]
DOWN = list(reversed(UP))
W = ["##....##",
     "##....##",
     "##....##",
     "##....##",
     "##.##.##",
     "##.##.##",
     "##.##.##",
     "##.##.##",
     "########",
     "###..###"]  # notch in the bottom stroke makes the W read clearer
# 7 with a slanted stem (the original is a mirrored L that looks odd next to a 1)
SEVEN = ["######",
         "######",
         "....##",
         "....##",
         "...##.",
         "...##.",
         "..##..",
         "..##..",
         "..##..",
         "..##.."]
# Pause: drawn on a half-pixel grid so that at size 12 (2 LEDs per font
# pixel) it becomes two 3-LED bars with a 2-LED gap. Units are half pixels.
PAUSE_HALF = [(0, 3), (5, 8)]  # (x_start, x_end) of each bar, in half pixels

def outlines(rows):
    """Trace each 4-connected pixel shape as one closed loop (unit steps).

    FreeType renders a glyph crisply when every shape is a single outline;
    one contour per pixel or per row gets blurred by its auto-hinter.
    """
    h = len(rows)
    edges = set()
    for r, row in enumerate(rows):
        y = h - 1 - r
        for x, c in enumerate(row):
            if c != "#": continue
            sq = [(x, y), (x + 1, y), (x + 1, y + 1), (x, y + 1)]  # counter-clockwise
            for a, b in zip(sq, sq[1:] + sq[:1]):
                if (b, a) in edges: edges.remove((b, a))
                else: edges.add((a, b))
    nxt = {a: b for a, b in edges}
    assert len(nxt) == len(edges), "outlines may not touch at a corner only"
    loops = []
    while nxt:
        start = min(nxt); loop = [start]; p = nxt.pop(start)
        while p != start:
            loop.append(p); p = nxt.pop(p)
        loops.append(loop)
    return loops

glyf = f["glyf"]; hmtx = f["hmtx"]; order = f.getGlyphOrder()
w_name = f.getBestCmap()[ord("W")]
seven_name = f.getBestCmap()[ord("7")]
for name, cp, rows in (("uni2191", 0x2191, UP), ("uni2193", 0x2193, DOWN), (w_name, ord("W"), W), (seven_name, ord("7"), SEVEN)):
    pen = TTGlyphPen(None)
    for loop in outlines(rows):
        pen.moveTo((u(loop[0][0] / 2), u(loop[0][1] / 2)))
        for x, y in loop[1:]: pen.lineTo((u(x / 2), u(y / 2)))
        pen.closePath()
    g = pen.glyph(); g.recalcBounds(glyf)
    if name not in order: order.append(name)
    # advance: glyph width + 2 LEDs (one font pixel), like the other glyphs
    glyf[name] = g; hmtx[name] = (u((len(rows[0]) + 2) / 2), g.xMin)
    for t in f["cmap"].tables:
        if t.isUnicode(): t.cmap[cp] = name
# Pause glyph (U+23F8), one rectangle per bar, full 5 px height
pen = TTGlyphPen(None)
for x0, x1 in PAUSE_HALF:
    pts = [(x0 / 2, 0), (x1 / 2, 0), (x1 / 2, 5), (x0 / 2, 5)]
    pen.moveTo((u(pts[0][0]), u(pts[0][1])))
    for x, y in pts[1:]: pen.lineTo((u(x), u(y)))
    pen.closePath()
g = pen.glyph(); g.recalcBounds(glyf)
if "uni23F8" not in order: order.append("uni23F8")
glyf["uni23F8"] = g; hmtx["uni23F8"] = (u(5), g.xMin)
for t in f["cmap"].tables:
    if t.isUnicode(): t.cmap[0x23F8] = "uni23F8"
# Thin space (U+2009): empty glyph, 1 px advance
pen = TTGlyphPen(None)
g = pen.glyph()
if "uni2009" not in order: order.append("uni2009")
glyf["uni2009"] = g; hmtx["uni2009"] = (u(1), 0)
for t in f["cmap"].tables:
    if t.isUnicode(): t.cmap[0x2009] = "uni2009"
# Hair space (U+200A): empty glyph, 1 LED advance at size 12 (half a pixel),
# to set a unit (W, %, °C) slightly apart from the number
g = TTGlyphPen(None).glyph()
if "uni200A" not in order: order.append("uni200A")
glyf["uni200A"] = g; hmtx["uni200A"] = (u(0.5), 0)
for t in f["cmap"].tables:
    if t.isUnicode(): t.cmap[0x200A] = "uni200A"
# Punctuation space (U+2008): empty glyph as wide as the colon, so a
# blinking colon can be "switched off" without moving the other characters
colon_name = f.getBestCmap()[ord(":")]
g = TTGlyphPen(None).glyph()
if "uni2008" not in order: order.append("uni2008")
glyf["uni2008"] = g; hmtx["uni2008"] = (hmtx[colon_name][0], 0)
for t in f["cmap"].tables:
    if t.isUnicode(): t.cmap[0x2008] = "uni2008"
f.setGlyphOrder(order); f["maxp"].numGlyphs = len(order)
f.save(path); print("saved")
