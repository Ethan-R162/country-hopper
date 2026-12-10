"""
"My country map" as a PNG card for posting: visited and planned countries on a map,
the counts ("31 countries · 16 more planned for €1,500") and the site's name.

Drawn on the server with Pillow (no browser, no storage): the image is made on request,
sent to the visitor's download button and forgotten.

Map data: Natural Earth 1:50m countries (public domain), simplified into data/world.json
by make_world.py. Countries too small to see (Malta, Monaco, ...) get a dot instead.
Font: Inter (SIL Open Font License, fonts/Inter-LICENSE.txt).
"""

import io
import json
import math
from functools import lru_cache
from pathlib import Path

from PIL import Image, ImageDraw, ImageFont

import brand

HERE = Path(__file__).parent
WORLD_FILE = HERE / "data" / "world.json"
FONT_FILE = HERE / "fonts" / "Inter.ttf"

W, H = 1080, 1350          # portrait: fills a phone feed (Instagram 4:5, X, Threads)
SS = 2                     # draw the map at 2x and shrink it: smooth edges without anti-aliasing
MAP_BOX = (40, 380, 1040, 1150)   # left, top, right, bottom
EUROPE = (-12.0, 34.0, 36.0, 71.0)  # lon/lat box the map always shows (west, south, east, north)

PALETTES = {
    "light": {"bg": "#FFFFFF", "sea": "#F1F5F9", "land": "#E2E8F0", "border": "#FFFFFF",
              "visited": "#64748B", "planned": "#0F766E", "ink": "#0F172A", "muted": "#475569",
              "accent": "#0F766E"},
    "dark": {"bg": "#0B1220", "sea": "#111A2E", "land": "#1E293B", "border": "#0B1220",
             "visited": "#64748B", "planned": "#2DD4BF", "ink": "#F1F5F9", "muted": "#94A3B8",
             "accent": "#2DD4BF"},
}


@lru_cache(maxsize=1)
def world():
    """{code: [ring, ...]} with each ring a list of (lon, lat), largest ring first."""
    raw = json.loads(WORLD_FILE.read_text(encoding="utf-8"))
    step = raw["step"]
    shapes = {}
    for code, rings in raw["countries"].items():
        pts = [[(x * step, y * step) for x, y in ring] for ring in rings]
        shapes[code] = sorted(pts, key=lambda r: -abs(_area(r)))
    return shapes


def _area(ring):
    return sum(x1 * y2 - x2 * y1 for (x1, y1), (x2, y2) in zip(ring, ring[1:] + ring[:1])) / 2


def font(size, weight=400):
    f = ImageFont.truetype(str(FONT_FILE), size)
    try:
        f.set_variation_by_axes([min(32, max(14, size // 2)), weight])  # optical size, weight
    except OSError:  # a Pillow/FreeType without variable-font support: regular weight
        pass
    return f


def map_extent(codes, points):
    """(west, south, east, north): Europe, widened to show every coloured country."""
    w, s, e, n = EUROPE
    shapes = world()
    for code in codes:
        if code in shapes:
            ring = shapes[code][0]  # main land only (France's overseas parts don't widen the map)
            lons, lats = [p[0] for p in ring], [p[1] for p in ring]
            box = (min(lons), min(lats), max(lons), max(lats))
        elif code in points:
            lat, lon = points[code]
            box = (lon, lat, lon, lat)
        else:
            continue
        w, s, e, n = min(w, box[0]), min(s, box[1]), max(e, box[2]), max(n, box[3])
    pad_x, pad_y = (e - w) * 0.04 + 1, (n - s) * 0.05 + 1
    return max(-180, w - pad_x), max(-60, s - pad_y), min(180, e + pad_x), min(84, n + pad_y)


def projector(extent, box):
    """lon/lat -> pixel in `box`, equirectangular with longitudes shrunk by cos(mid latitude)
    (looks right for Europe), keeping the aspect ratio and centring the extent."""
    w, s, e, n = extent
    k = math.cos(math.radians((s + n) / 2))
    left, top, right, bottom = box
    scale = min((right - left) / ((e - w) * k), (bottom - top) / (n - s))
    x0 = left + ((right - left) - (e - w) * k * scale) / 2
    y0 = top + ((bottom - top) - (n - s) * scale) / 2
    return lambda lon, lat: (x0 + (lon - w) * k * scale, y0 + (n - lat) * scale)


def count_line(n_visited, n_planned, budget):
    """('31 countries', '16 more planned for €1,500') or (..., 'visited so far')."""
    head = f"{n_visited} {'country' if n_visited == 1 else 'countries'}"
    if n_planned:
        return head, f"{n_planned} more planned for €{budget:,.0f}"
    return head, "visited so far"


def make_card(visited, planned, points=None, budget=0, theme="light"):
    """PNG bytes. visited, planned: sets of 2-letter codes (planned = this plan's new countries).
    points: {code: (lat, lon)} for countries too small to draw (from site.db)."""
    points = points or {}
    c = PALETTES.get(theme, PALETTES["light"])
    planned = set(planned) - set(visited)
    img = Image.new("RGB", (W, H), c["bg"])
    d = ImageDraw.Draw(img)

    # Header: name, then the counts
    d.ellipse((60, 70, 84, 94), fill=c["accent"])
    d.text((98, 82), brand.NAME, font=font(34, 600), fill=c["ink"], anchor="lm")
    head, sub = count_line(len(visited), len(planned), budget)
    d.text((60, 150), head, font=font(104, 800), fill=c["ink"])
    d.text((60, 282), sub, font=font(46, 600), fill=c["accent"] if planned else c["muted"])

    # Map, drawn at SS x size then shrunk onto the card
    left, top, right, bottom = MAP_BOX
    mw, mh = (right - left) * SS, (bottom - top) * SS
    m = Image.new("RGB", (mw, mh), c["sea"])
    md = ImageDraw.Draw(m)
    proj = projector(map_extent(visited | planned, points), (0, 0, mw, mh))
    fill_of = {**{k: c["visited"] for k in visited}, **{k: c["planned"] for k in planned}}
    shapes = world()
    small = []
    for code, rings in shapes.items():
        fill = fill_of.get(code, c["land"])
        for ring in rings:
            xy = [proj(lon, lat) for lon, lat in ring]
            if max(x for x, _ in xy) < 0 or min(x for x, _ in xy) > mw:
                continue
            md.polygon(xy, fill=fill, outline=c["border"], width=SS)
        if code in fill_of:
            xy = [proj(lon, lat) for lon, lat in rings[0]]
            xs, ys = [p[0] for p in xy], [p[1] for p in xy]
            if (max(xs) - min(xs)) * (max(ys) - min(ys)) < (14 * SS) ** 2:  # hard to see
                small.append((code, ((min(xs) + max(xs)) / 2, (min(ys) + max(ys)) / 2)))
    for code in fill_of:  # too small for the map data at all (Monaco, Vatican, Gibraltar, ...)
        if code not in shapes and code in points:
            lat, lon = points[code]
            small.append((code, proj(lon, lat)))
    r = 9 * SS
    for code, (x, y) in small:
        md.ellipse((x - r, y - r, x + r, y + r), fill=fill_of[code], outline=c["bg"], width=2 * SS)
    m = m.resize((right - left, bottom - top), Image.LANCZOS)
    mask = Image.new("L", m.size, 0)
    ImageDraw.Draw(mask).rounded_rectangle((0, 0, *m.size), radius=24, fill=255)
    img.paste(m, (left, top), mask)

    # Legend and footer
    y = bottom + 48
    x = 60
    for label, colour in ((f"Visited ({len(visited)})", c["visited"]),
                          (f"Planned ({len(planned)})" if planned else None, c["planned"])):
        if not label:
            continue
        d.rounded_rectangle((x, y - 14, x + 28, y + 14), radius=6, fill=colour)
        d.text((x + 42, y), label, font=font(32, 500), fill=c["ink"], anchor="lm")
        x += 42 + d.textlength(label, font=font(32, 500)) + 56
    footer = f"Plan yours: {brand.SITE_URL.removeprefix('https://')}"
    d.text((60, H - 56), footer, font=font(28, 500), fill=c["muted"], anchor="ls")

    buf = io.BytesIO()
    img.save(buf, "PNG", optimize=True)
    return buf.getvalue()
