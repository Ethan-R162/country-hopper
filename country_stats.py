"""
Country counter: "You've visited 31 of the 250 countries we count (12%)", by region.

What we count: every ISO 3166-1 alpha-2 code, plus XK for Kosovo (the rule in visited.py).
That's 250 codes; territories with their own code (FO, GL, GI, HK, ...) count separately.

Regions: country_regions.csv, from the UN M49 standard (unstats.un.org/unsd/methodology/m49/,
checked 2026-12-09). Americas is split into North & Central America and South America (M49's
"South America" intermediate region). Not in M49: Taiwan (TW, put in Eastern Asia) and Kosovo
(XK, Southern Europe). M49 puts Cyprus, Turkey and the Caucasus in Western Asia and Russia in
Eastern Europe; we keep that rather than inventing our own borders.
"""

import csv
from functools import lru_cache
from pathlib import Path

REGIONS_FILE = Path(__file__).parent / "country_regions.csv"
REGION_ORDER = ["Europe", "Asia", "Africa", "North & Central America", "South America",
                "Oceania", "Antarctica"]


@lru_cache(maxsize=1)
def regions():
    """{code: region} for every country we count."""
    with open(REGIONS_FILE, encoding="utf-8", newline="") as f:
        return {r["code"]: r["region"] for r in csv.DictReader(f)}


def counted(codes):
    """Only the codes we count (drops e.g. Abkhazia 'AB' from the flight data's list)."""
    return {c for c in codes if c in regions()}


def country_stats(visited, planned=()):
    """Counts for the visited list and a plan's new countries (planned never double-counts).

    Returns {"total", "visited", "planned", "after", "pct", "pct_after",
             "by_region": [(region, visited, planned, total), ...]} with regions in REGION_ORDER,
    leaving out regions where the total is 0."""
    reg = regions()
    v = counted(visited)
    p = counted(planned) - v
    total = len(reg)
    by_region = []
    for name in REGION_ORDER:
        members = {c for c, r in reg.items() if r == name}
        by_region.append((name, len(v & members), len(p & members), len(members)))
    return {"total": total, "visited": len(v), "planned": len(p), "after": len(v) + len(p),
            "pct": percent(len(v), total), "pct_after": percent(len(v) + len(p), total),
            "by_region": [row for row in by_region if row[3]]}


def percent(part, whole):
    """A whole percent, but never '0%' for at least one country (shows '<1%')."""
    if not whole:
        return "0%"
    pct = 100 * part / whole
    return "<1%" if 0 < pct < 1 else f"{pct:.0f}%"


def headline(stats):
    """"You've visited 31 of the 250 countries we count (12%)." """
    return (f"You've visited {stats['visited']} of the {stats['total']} countries we count "
            f"({stats['pct']}).")


def plan_line(stats):
    """"This plan adds 16 → 47 of 250 (19%)." or '' with no plan."""
    if not stats["planned"]:
        return ""
    return (f"This plan adds {stats['planned']} → {stats['after']} of {stats['total']} "
            f"({stats['pct_after']}).")
