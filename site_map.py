"""
World map for the website: visited countries in one colour, planned new countries in another.

Plotly's map knows countries by 3-letter codes (ISO 3166-1 alpha-3), so iso3.csv maps our
2-letter codes to them (XK -> XKX for Kosovo). Small countries and territories (Malta,
Hong Kong, the Faroe Islands, ...) are only a few pixels on a world map, or missing, so
they also get a dot at their location (country_points in site.db).
"""

import csv
from pathlib import Path

import plotly.graph_objects as go

VISITED_COLOR = "#94A3B8"   # slate grey
PLANNED_COLOR = "#0F766E"   # the site's teal
PLANNED_COLOR_DARK = "#14B8A6"  # brighter teal for the dark theme
ISO3 = {}
with open(Path(__file__).with_name("iso3.csv"), newline="", encoding="utf-8") as f:
    for row in csv.DictReader(f):
        ISO3[row["alpha2"]] = row["alpha3"]

# Too small to see (or not drawn) on Plotly's world map: show these as dots too.
SMALL = {
    "AD", "AG", "AI", "AS", "AW", "AX", "BB", "BH", "BL", "BM", "BN", "BQ", "CK", "CV", "CW",
    "DM", "FM", "FO", "GD", "GG", "GI", "GP", "GU", "HK", "IM", "JE", "KI", "KM", "KN", "KY",
    "LC", "LI", "LU", "MC", "MF", "MH", "MO", "MP", "MQ", "MS", "MT", "MU", "MV", "NR", "NU",
    "PF", "PM", "PR", "PS", "PW", "RE", "SC", "SG", "SM", "ST", "SX", "TC", "TK", "TL", "TO",
    "TV", "VA", "VC", "VG", "VI", "WF", "WS", "XK", "YT",
}


def world_map(visited, planned, names, points, whole_world=False, dark=False):
    """A Plotly figure.

    visited, planned: sets of 2-letter codes. names: {code: country name}.
    points: {code: (lat, lon)} for the dots and for zooming in on the plan.
    whole_world: False zooms to the planned countries (better on a phone).
    dark: colours for the dark theme.
    """
    edge, border, land = (("#0B1220", "#243049", "#1A2438") if dark
                          else ("white", "#E2E8F0", "#F1F5F9"))
    visited = set(visited) - set(planned)
    fig = go.Figure()
    for codes, color, label in ((visited, "#64748B" if dark else VISITED_COLOR, "Visited"),
                                (planned, PLANNED_COLOR_DARK if dark else PLANNED_COLOR, "In this plan")):
        codes = sorted(c for c in codes if c in ISO3)
        if not codes:
            continue
        fig.add_trace(go.Choropleth(
            locations=[ISO3[c] for c in codes], z=[1] * len(codes),
            text=[names.get(c, c) for c in codes], hovertemplate="%{text}<extra>" + label + "</extra>",
            colorscale=[[0, color], [1, color]], showscale=False,
            marker_line_color=edge, marker_line_width=0.5, name=label))
        dots = [c for c in codes if c in SMALL and c in points]
        if dots:
            fig.add_trace(go.Scattergeo(
                lat=[points[c][0] for c in dots], lon=[points[c][1] for c in dots],
                text=[names.get(c, c) for c in dots], hovertemplate="%{text}<extra>" + label + "</extra>",
                mode="markers", marker=dict(size=7, color=color, line=dict(width=1, color=edge)),
                showlegend=False))

    geo = dict(showframe=False, showcoastlines=False, showcountries=True, countrycolor=border,
               showland=True, landcolor=land, bgcolor="rgba(0,0,0,0)",
               projection_type="natural earth")
    zoom = [points[c] for c in planned if c in points]
    height = 300
    if whole_world or not zoom:
        # Centred on Europe, without Antarctica, so the world fills a phone's width.
        geo.update(projection_rotation_lon=15, center=dict(lon=15, lat=20),
                   lataxis_range=[-50, 80], lonaxis_range=[-165, 195])
        height = 230
    else:
        # Zoom on the planned countries (easier to see on a phone).
        lats = [p[0] for p in zoom]
        lons = [p[1] for p in zoom]
        pad = 8
        geo.update(lataxis_range=[min(lats) - pad, max(lats) + pad],
                   lonaxis_range=[min(lons) - pad * 1.5, max(lons) + pad * 1.5],
                   projection_type="mercator")
    fig.update_geos(**geo)
    fig.update_layout(height=height, margin=dict(l=0, r=0, t=0, b=0), dragmode=False,
                      paper_bgcolor="rgba(0,0,0,0)")
    return fig
