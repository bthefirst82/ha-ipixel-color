"""Add pixel arrows (U+2191 up, U+2193 down) to the 3x5 bitmap TTF."""
import sys
from fontTools.ttLib import TTFont
from fontTools.pens.ttGlyphPen import TTGlyphPen
path = sys.argv[1]
f = TTFont(path)
P = 2048 / 6  # one pixel in font units (font rounds down: 341, 682, 1024, ...)
def u(v): return int(v * P)
UP = ["..#..", ".###.", "#####", "..#..", "..#.."]  # top row first
DOWN = list(reversed(UP))

def outline(rows):
    """Trace the boundary of a 4-connected pixel shape as one closed loop (unit steps)."""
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
    assert len(nxt) == len(edges), "shape must be a single simple outline"
    start = min(nxt); loop = [start]; p = nxt[start]
    while p != start:
        loop.append(p); p = nxt[p]
    assert len(loop) == len(edges), "shape has more than one outline"
    return loop

glyf = f["glyf"]; hmtx = f["hmtx"]; order = f.getGlyphOrder()
for name, cp, rows in (("uni2191", 0x2191, UP), ("uni2193", 0x2193, DOWN)):
    loop = outline(rows)
    pen = TTGlyphPen(None)
    pen.moveTo((u(loop[0][0]), u(loop[0][1])))
    for x, y in loop[1:]: pen.lineTo((u(x), u(y)))
    pen.closePath()
    g = pen.glyph(); g.recalcBounds(glyf)
    if name not in order: order.append(name)
    glyf[name] = g; hmtx[name] = (u(6), g.xMin)
    for t in f["cmap"].tables:
        if t.isUnicode(): t.cmap[cp] = name
f.setGlyphOrder(order); f["maxp"].numGlyphs = len(order)
f.save(path); print("saved")
