"""Natural Earth 50m countries -> compact data/world.json (outer rings, simplified) for share_card.py.
Usage: python make_world.py ne_50m_admin_0_countries.geojson data/world.json
(download: github.com/nvkelso/natural-earth-vector, geojson/ne_50m_admin_0_countries.geojson)"""
import json, sys
src, dst = sys.argv[1], sys.argv[2]
EPS = 0.06     # degrees: Douglas-Peucker tolerance (~6 km), invisible on a 1080 px card
STEP = 0.02    # stored as ints in STEP units

def rdp(pts, eps):
    if len(pts) < 3: return pts
    (x1, y1), (x2, y2) = pts[0], pts[-1]
    dx, dy = x2 - x1, y2 - y1; norm = (dx * dx + dy * dy) ** 0.5 or 1e-12
    best, idx = 0, 0
    for i in range(1, len(pts) - 1):
        x, y = pts[i]
        dist = abs(dy * x - dx * y + x2 * y1 - y2 * x1) / norm if (dx or dy) else ((x-x1)**2+(y-y1)**2)**.5
        if dist > best: best, idx = dist, i
    if best <= eps: return [pts[0], pts[-1]]
    return rdp(pts[:idx + 1], eps)[:-1] + rdp(pts[idx:], eps)

def area(r): return abs(sum(x1*y2-x2*y1 for (x1,y1),(x2,y2) in zip(r, r[1:]+r[:1]))) / 2

import sys as _s; _s.setrecursionlimit(10000)
g = json.load(open(src, encoding="utf-8"))
out = {}
for f in g["features"]:
    p = f["properties"]
    code = p.get("ISO_A2_EH") if p.get("ISO_A2_EH", "-99") not in ("-99", None) else p.get("ISO_A2")
    if not code or code in ("-99", "AQ"):
        continue
    geom = f["geometry"]
    polys = geom["coordinates"] if geom["type"] == "MultiPolygon" else [geom["coordinates"]]
    rings = []
    for poly in polys:
        ring = rdp([tuple(pt) for pt in poly[0]], EPS)
        if len(ring) >= 4 and area(ring) > 0.02:   # drop islets under ~0.02 sq deg
            rings.append([[round(x / STEP), round(y / STEP)] for x, y in ring])
    if not rings:  # keep at least the biggest ring of a small country
        big = max(polys, key=lambda pl: area(pl[0]))[0]
        r = rdp([tuple(pt) for pt in big], EPS / 3)
        if len(r) >= 4: rings = [[[round(x / STEP), round(y / STEP)] for x, y in r]]
    if rings:
        out.setdefault(code, []).extend(rings)
json.dump({"step": STEP, "source": "Natural Earth 1:50m admin 0 countries (public domain), simplified",
           "countries": out}, open(dst, "w"), separators=(",", ":"))
print(len(out), "countries;", [c for c in ("XK","MT","AD","LI","FO","GI","MC","SM","VA","LU","CY") if c in out])
