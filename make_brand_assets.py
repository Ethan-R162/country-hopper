"""Draw the favicon and the social preview image from brand.py (run after renaming).

    python make_brand_assets.py

Writes static/favicon.png (64 px), static/icon-180.png (phones' home screen) and
static/og-image.png (1200 x 630, shown when the link is shared). The mark is neutral:
three dots joined by a line, i.e. hopping between countries.
Text uses a system sans-serif font (Segoe UI on Windows, DejaVu Sans elsewhere).
"""
from pathlib import Path

from PIL import Image, ImageDraw, ImageFont

import brand

STATIC = Path(__file__).with_name("static")
TEAL, TEAL_DARK, WHITE, INK, MUTED = "#0F766E", "#115E59", "#FFFFFF", "#0F172A", "#475569"


def font(size, bold=False):
    names = (["segoeuib.ttf", "DejaVuSans-Bold.ttf"] if bold else ["segoeui.ttf", "DejaVuSans.ttf"])
    for name in names:
        for folder in ("C:/Windows/Fonts", "/usr/share/fonts/truetype/dejavu"):
            path = Path(folder) / name
            if path.exists():
                return ImageFont.truetype(str(path), size)
    return ImageFont.load_default(size)


def mark(size):
    """The square logo mark: teal rounded square, three white dots joined by a line."""
    scale = 4  # draw big, then shrink: smooth edges
    s = size * scale
    img = Image.new("RGBA", (s, s), (0, 0, 0, 0))
    d = ImageDraw.Draw(img)
    d.rounded_rectangle((0, 0, s - 1, s - 1), radius=int(s * 0.22), fill=TEAL)
    pts = [(0.24, 0.68), (0.50, 0.34), (0.76, 0.62)]
    pts = [(x * s, y * s) for x, y in pts]
    d.line(pts, fill=WHITE, width=int(s * 0.07), joint="curve")
    r = s * 0.085
    for x, y in pts:
        d.ellipse((x - r, y - r, x + r, y + r), fill=WHITE, outline=TEAL_DARK, width=int(s * 0.02))
    return img.resize((size, size), Image.LANCZOS)


def og_image():
    img = Image.new("RGB", (1200, 630), WHITE)
    d = ImageDraw.Draw(img)
    d.rectangle((0, 0, 1200, 12), fill=TEAL)
    img.paste(mark(120), (90, 120), mark(120))
    d.text((240, 128), brand.NAME, font=font(76, bold=True), fill=INK)
    d.text((92, 300), brand.HEADLINE, font=font(60, bold=True), fill=TEAL)
    # wrap the description to ~54 characters per line
    words, lines, line = brand.DESCRIPTION.split(), [], ""
    for w in words:
        if len(line) + len(w) + 1 > 54:
            lines.append(line)
            line = w
        else:
            line = f"{line} {w}".strip()
    lines.append(line)
    for i, text in enumerate(lines[:4]):
        d.text((92, 400 + i * 50), text, font=font(36), fill=MUTED)
    return img


def main():
    STATIC.mkdir(exist_ok=True)
    mark(64).save(STATIC / "favicon.png")
    mark(180).save(STATIC / "icon-180.png")
    og_image().save(STATIC / "og-image.png", optimize=True)
    print(f"Wrote favicon.png, icon-180.png and og-image.png in {STATIC}")


if __name__ == "__main__":
    main()
