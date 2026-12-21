"""Generate 1x pixel-art weather icons (max 12x10) and print them as rows."""
import math, json, sys
W, H = 12, 10
def blank(w=W, h=H): return [[0]*w for _ in range(h)]
def disk(g, cx, cy, r, v=1):
    for y in range(len(g)):
        for x in range(len(g[0])):
            if (x-cx)**2 + (y-cy)**2 <= r*r: g[y][x] = v
def put(g, pts, v=1):
    for x, y in pts:
        if 0 <= y < len(g) and 0 <= x < len(g[0]): g[y][x] = v
def cloud(g, ox, oy, big=True, clear=True):
    shape = (["....####....",
              "..########..",
              ".##########.",
              "############",
              "############",
              ".##########."] if big else
             [".####...",
              "######..",
              "########",
              ".######."])
    shape = [r.replace(".", " ") for r in shape]
    if clear:  # 1 px black border around the cloud so it separates from what is behind
        for y, r in enumerate(shape):
            for x, c in enumerate(r):
                if c == "#":
                    for dx in (-1, 0, 1):
                        for dy in (-1, 0, 1):
                            put(g, [(ox+x+dx, oy+y+dy)], 0)
    for y, r in enumerate(shape):
        for x, c in enumerate(r):
            if c == "#": put(g, [(ox+x, oy+y)])
def sun(g, cx, cy, core=1.6, ray=3.6):
    disk(g, cx, cy, core)
    for a in range(0, 360, 45):
        put(g, [(round(cx + ray*math.cos(math.radians(a))), round(cy + ray*math.sin(math.radians(a))))])
def rows(g):
    # crop empty columns on the right/left, keep height
    cols = [x for x in range(len(g[0])) if any(g[y][x] for y in range(len(g)))]
    x0, x1 = min(cols), max(cols)
    rws = [y for y in range(len(g)) if any(g[y])]
    y0, y1 = min(rws), max(rws)
    return ["".join("#" if g[y][x] else "." for x in range(x0, x1+1)) for y in range(y0, y1+1)]

icons = {}
g = blank(9, 9); sun(g, 4, 4, 1.9, 4); icons["sunny"] = rows(g)
icons["clear-night"] = ["..###....#.", ".###....###", "###......#.", "###........", "###........", "###........", "####...##..", ".########..", "..######..."]
g = blank(12, 6); cloud(g, 0, 0); icons["cloudy"] = rows(g)
icons["partlycloudy"] = [
    "........###.",
    ".......#####",
    ".......#####",
    "..........##",
    "....####....",
    "..########..",
    ".##########.",
    "############",
    "############",
    ".##########."]

def cloud_with(extra):
    g = blank(12, 10); cloud(g, 0, 0); put(g, extra); return rows(g)
icons["rainy"] = cloud_with([(2,7),(1,8),(6,7),(5,8),(10,7),(9,8)])
icons["pouring"] = cloud_with([(2,7),(1,8),(0,9),(5,7),(4,8),(3,9),(8,7),(7,8),(6,9),(11,7),(10,8),(9,9)])
icons["snowy"] = cloud_with([(2,7),(1,8),(3,8),(2,9),(8,7),(7,8),(9,8),(8,9),(5,8)])
icons["snowy-rainy"] = cloud_with([(2,7),(1,8),(3,8),(2,9),(8,7),(7,8),(6,9),(10,7),(9,8)])
icons["hail"] = cloud_with([(2,7),(3,7),(2,8),(3,8),(7,8),(8,8),(7,9),(8,9)])
BOLT = [(7,6),(6,7),(5,8),(6,8),(7,8),(6,9)]
icons["lightning"] = cloud_with(BOLT)
icons["lightning-rainy"] = cloud_with(BOLT + [(2,7),(1,8),(11,7),(10,8)])
icons["fog"] = ["##########..", "............", "..##########", "............", "##########..", "............", "..##########"]
icons["windy"] = ["......##....", ".......#....", "######.#....", "............", "#########...", "........#...", "......##...."]
icons["windy-variant"] = icons["windy"]
icons["exceptional"] = ["....##....", "...#..#...", "...#..#...", "..#.##.#..", "..#.##.#..", ".#..##..#.", ".#......#.", "#...##...#", "##########"]
# Energy screens (not weather conditions)
icons["grid"] = [  # power pylon
    "....#....",
    "...#.#...",
    "#########",
    "..#...#..",
    "..#####..",
    "...#.#...",
    "...###...",
    "..#...#..",
    "..#####..",
    ".#.....#."]
icons["solar"] = [  # solar panel on a stand
    "##########",
    "#..#..#..#",
    "#..#..#..#",
    "##########",
    "#..#..#..#",
    "#..#..#..#",
    "##########",
    "....##....",
    "....##....",
    "..######.."]
icons["printer-3d-nozzle"] = [  # hot end: filament, heater block, nozzle
    ".###.",
    ".###.",
    "#####",
    "#.#.#",
    "#####",
    "#####",
    ".###.",
    ".###.",
    "..#..",
    "..#.."]
# Battery with fill level: battery-0 ... battery-100 in steps of 10
for level in range(0, 101, 10):
    filled = round(level / 100 * 7)
    icons[f"battery-{level}"] = (["..###..", "#######"]
                                 + ["#" + ("#####" if 6 - r < filled else ".....") + "#" for r in range(7)]
                                 + ["#######"])
# General icons for custom text
icons["heart"] = [".##...##.", "####.####", "#########", "#########", ".#######.", "..#####..", "...###...", "....#...."]
icons["bell"] = ["....#....", "...###...", "..#####..", "..#####..", "..#####..", ".#######.", ".#######.", "#########", ".........", "...###..."]
icons["home"] = ["....#....", "...###...", "..#####..", ".#######.", "#########", ".#######.", ".##...##.", ".##...##.", ".##...##."]
icons["check"] = ["........#", ".......##", "#.....##.", "##...##..", ".##.##...", "..###....", "...#....."]
icons["cross"] = ["##...##", "###.###", ".#####.", "..###..", ".#####.", "###.###", "##...##"]
json.dump(icons, open(sys.argv[1], "w"), indent=1)
for k, v in icons.items():
    print(k, f"{len(v[0])}x{len(v)}")
    for r in v: print("   ", r.replace(".", " ").replace("#", "\u2588"))
