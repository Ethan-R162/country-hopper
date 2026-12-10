"""The website's look: CSS and small HTML pieces (hero, stats, trip cards, empty states).

Colours come in a light and a dark set; app.py picks one from the visitor's theme.
Everything that shows data goes through html.escape. Streamlit's own widgets (buttons,
inputs) are styled by .streamlit/config.toml, not here.
"""
import html

import brand

PALETTES = {
    "light": {"text": "#0F172A", "muted": "#475569", "faint": "#64748B", "border": "#E2E8F0",
              "card": "#FFFFFF", "soft": "#F4F6F8", "accent": "#0F766E", "accent_soft": "#E6F4F1",
              "warn_soft": "#FFF7E6", "warn": "#8A5A00"},
    "dark": {"text": "#E5E9F0", "muted": "#A7B1C2", "faint": "#8B95A7", "border": "#243049",
             "card": "#111A2B", "soft": "#131C2E", "accent": "#2DD4BF", "accent_soft": "#0F2E2D",
             "warn_soft": "#2A2112", "warn": "#F5C26B", "ink": "#0B1220"},
}


def on_accent_css(theme):
    """Dark mode's bright teal is too light for white text (1.9:1): use dark text on it (10:1)."""
    if theme != "dark":
        return ""
    ink = PALETTES["dark"]["ink"]
    return (f"[data-testid^='stBaseButton-primary'], [data-testid^='stBaseButton-primary'] p, "
            f"[data-baseweb='tag'], [data-baseweb='tag'] span, [data-baseweb='tag'] svg "
            f"{{color: {ink} !important; fill: {ink} !important;}}")


def css(theme="light"):
    c = PALETTES.get(theme, PALETTES["light"])
    return f"""<style>
.block-container {{padding-top: 1.25rem; padding-bottom: 3rem; max-width: 760px;}}
[data-testid='stHeaderActionElements'] {{display: none;}}
.ch-brand {{display: flex; align-items: center; gap: .55rem; font-weight: 700; font-size: 1.02rem;
  letter-spacing: -.01em; color: {c['text']};}}
.ch-brand img {{width: 28px; height: 28px; border-radius: 7px;}}
.ch-hero {{margin: .4rem 0 1.1rem;}}
.ch-hero h1 {{font-size: clamp(1.85rem, 5.5vw, 2.6rem); line-height: 1.12; letter-spacing: -.025em;
  margin: .9rem 0 .5rem; padding: 0; font-weight: 750; color: {c['text']};}}
.ch-hero .lead {{font-size: 1.05rem; line-height: 1.55; color: {c['muted']}; margin: 0 0 .9rem;}}
.ch-example {{display: inline-flex; flex-wrap: wrap; align-items: center; gap: .15rem .5rem;
  padding: .5rem .85rem; border-radius: .75rem; background: {c['accent_soft']}; color: {c['accent']};
  font-weight: 600; font-size: .95rem;}}
.ch-example .arrow {{opacity: .8;}}
.ch-example .sub {{font-weight: 500; font-size: .8rem; opacity: .85; width: 100%;}}
.ch-note {{font-size: .82rem; color: {c['faint']}; margin: .7rem 0 1rem; line-height: 1.5;}}
.ch-section {{font-size: 1.2rem; font-weight: 700; letter-spacing: -.01em; margin: 1.4rem 0 .4rem;
  color: {c['text']};}}
.ch-section.small {{font-size: .95rem; margin: 1rem 0 .35rem;}}
.ch-summary {{display: flex; flex-wrap: wrap; gap: .6rem; margin: .3rem 0 .8rem;}}
.ch-stat {{flex: 1 1 28%; min-width: 96px; border: 1px solid {c['border']}; border-radius: .75rem;
  padding: .7rem .85rem; background: {c['card']};}}
.ch-stat .n {{font-size: 1.55rem; font-weight: 750; line-height: 1.15; color: {c['text']};
  letter-spacing: -.02em;}}
.ch-stat .n.accent {{color: {c['accent']};}}
.ch-stat .l {{font-size: .82rem; color: {c['muted']}; margin-top: .15rem;}}
.ch-trip-head {{display: flex; justify-content: space-between; align-items: flex-start; gap: .75rem;}}
.ch-trip-title {{font-weight: 700; font-size: 1.12rem; line-height: 1.3; color: {c['text']};}}
.ch-price {{font-weight: 750; font-size: 1.15rem; white-space: nowrap; color: {c['text']};}}
.ch-price small {{display: block; font-weight: 500; font-size: .72rem; color: {c['faint']};
  text-align: right;}}
.ch-meta {{color: {c['muted']}; font-size: .92rem; margin: .2rem 0 .1rem; line-height: 1.5;}}
.ch-legs {{list-style: none; padding: 0; margin: .55rem 0 .3rem;}}
.ch-legs li {{display: flex; align-items: baseline; gap: .55rem; padding: .42rem 0;
  border-top: 1px solid {c['border']}; font-size: .93rem; line-height: 1.4; color: {c['text']};
  margin: 0;}}
.ch-legs .ico {{width: 1.3rem; flex: none; text-align: center;}}
.ch-legs .what {{flex: 1 1 auto; min-width: 0;}}
.ch-legs .when {{display: block; font-size: .8rem; color: {c['faint']};}}
.ch-legs .amt {{font-weight: 650; white-space: nowrap;}}
.ch-why {{font-size: .88rem; color: {c['muted']}; margin: .35rem 0 .2rem; line-height: 1.5;}}
.ch-empty {{text-align: center; padding: 1.6rem 1rem; border: 1px dashed {c['border']};
  border-radius: .75rem; color: {c['muted']}; margin: .6rem 0;}}
.ch-empty .big {{font-size: 1.8rem; line-height: 1;}}
.ch-empty .t {{font-weight: 650; color: {c['text']}; margin: .5rem 0 .25rem; font-size: 1.02rem;}}
.ch-legend {{font-size: .85rem; color: {c['muted']};}}
.ch-regions {{display: grid; gap: .55rem; margin: .3rem 0 .4rem;}}
.ch-region .top {{display: flex; justify-content: space-between; font-size: .88rem; color: {c['text']};}}
.ch-region .top span:last-child {{color: {c['muted']}; font-variant-numeric: tabular-nums;}}
.ch-region .bar {{display: flex; gap: 2px; height: .5rem; border-radius: 4px; overflow: hidden;
  background: {c['border']}; margin-top: .2rem;}}
.ch-region .bar i {{display: block; height: 100%;}}
.ch-legend .sw {{display: inline-block; width: .7rem; height: .7rem; border-radius: 3px;
  vertical-align: -1px; margin-right: .3rem;}}
{on_accent_css(theme)}
</style>"""


def e(text):
    return html.escape(str(text))


def brand_bar(icon_url="app/static/favicon.png"):
    return f'<div class="ch-brand"><img src="{icon_url}" alt="" />{e(brand.NAME)}</div>'


def hero(example=None):
    """Headline, one line on what it does, and an example result.
    example: (budget, countries, trips, home name) or None."""
    pill = ""
    if example:
        budget, n, trips, home = example
        pill = (f'<div class="ch-example"><div>€{budget:,} <span class="arrow">→</span> {n} new countries'
                f'</div><div class="sub">Example plan: {trips} trips from {e(home)}'
                f'</div></div>')
    return (f'<div class="ch-hero"><h1>{e(brand.HEADLINE)}</h1>'
            f'<p class="lead">{e(brand.TAGLINE)}</p>{pill}</div>')


def parse_example(value):
    """'1500|16|6' (site.db meta) -> (1500, 16, 6), or None."""
    try:
        budget, n, trips = (int(x) for x in value.split("|"))
        return budget, n, trips
    except (AttributeError, ValueError):
        return None


def stats(items):
    """items: [(number text, label, accent?)] -> a row of stat boxes."""
    boxes = "".join(f'<div class="ch-stat"><div class="n{" accent" if acc else ""}">{e(n)}</div>'
                    f'<div class="l">{e(label)}</div></div>' for n, label, acc in items)
    return f'<div class="ch-summary">{boxes}</div>'


def region_bars(rows, visited_color, planned_color):
    """rows: [(region, visited, planned, total)] -> one labelled bar per region:
    visited in grey, the plan's new countries in the accent colour, the rest empty."""
    out = []
    for name, v, p, total in rows:
        nums = f"{v}" + (f" + {p}" if p else "") + f" / {total}"
        bar = (f'<i style="width:{100 * v / total:.1f}%;background:{visited_color}"></i>' if v else "")
        bar += (f'<i style="width:{100 * p / total:.1f}%;background:{planned_color}"></i>' if p else "")
        out.append(f'<div class="ch-region"><div class="top"><span>{e(name)}</span><span>{e(nums)}'
                   f'</span></div><div class="bar">{bar}</div></div>')
    return f'<div class="ch-regions">{"".join(out)}</div>'


def trip_head(title, price, price_note="about"):
    return (f'<div class="ch-trip-head"><div class="ch-trip-title">{e(title)}</div>'
            f'<div class="ch-price"><small>{e(price_note)}</small>{e(price)}</div></div>')


def legs_list(rows):
    """rows: [(icon, what, when, amount)] -> a compact list (one leg per row)."""
    items = "".join(f'<li><span class="ico">{ico}</span><span class="what">{e(what)}'
                    f'<span class="when">{e(when)}</span></span><span class="amt">{e(amt)}</span></li>'
                    for ico, what, when, amt in rows)
    return f'<ul class="ch-legs">{items}</ul>'


def empty_state(icon, title, text):
    return (f'<div class="ch-empty"><div class="big">{icon}</div><div class="t">{e(title)}</div>'
            f'<div>{e(text)}</div></div>')


def section(title, small=False):
    return f'<div class="ch-section{" small" if small else ""}">{e(title)}</div>'
