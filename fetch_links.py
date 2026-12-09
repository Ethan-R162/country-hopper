"""
Fares BETWEEN destination cities, for multi-country trips (home -> A -> B -> home).

Which routes
1. The cheapest new-country cities you can fly to from home (one city per country,
   for a typical user who has only been to DK/SE, so the website can use them too).
2. For each of those cities, its nearest few cities in OTHER countries from that
   same list (straight-line distance, from the coordinates in `places`).
3. Both directions of every pair: A -> B and B -> A.

How
One Aviasales calendar call (grouped_prices: cheapest cached fare per day) per route
per month. These are free cached estimates; no ignav calls are made here.
A test showed a one-route calendar fills far more days (26 of 31 for BUD -> PRG in
January) than an "anywhere from BUD" search (0 days to PRG).

Safe to run every day: calls made recently are skipped (the next 2 months are
refreshed after 20 hours, later months after 3 days), like fetch_data.py.

Examples
    python fetch_links.py --dry-run          # list the routes and count the calls, make none
    python fetch_links.py                    # fetch them
    python fetch_links.py --months 3         # only the next 3 months
"""

import argparse
import math
import sqlite3

from fetch_data import (CALENDAR_MARKET, DB_PATH, create_tables, ensure_reference_data,
                        run_calls, upcoming_months)
from maximizer import pick_cities
from visited import TYPICAL_VISITED

CITIES = 30         # how many destination cities (one per country)
NEAREST = 6         # links per city
MAX_KM = 1500       # don't link cities further apart than this


def distance_km(a, b):
    """Great-circle distance between two (lat, lon) points."""
    lat1, lon1, lat2, lon2 = map(math.radians, (*a, *b))
    h = (math.sin((lat2 - lat1) / 2) ** 2
         + math.cos(lat1) * math.cos(lat2) * math.sin((lon2 - lon1) / 2) ** 2)
    return 2 * 6371 * math.asin(math.sqrt(h))


def link_routes(conn, cities=CITIES, nearest=NEAREST, max_km=MAX_KM):
    """Directed routes (A, B) between nearby destination cities in different countries.

    Returns (routes, picked cities) where routes is a sorted list of (origin, destination, km).
    """
    picked = [city for city, _home in pick_cities(conn, cities, 1, TYPICAL_VISITED)]
    info = {}
    for code in picked:
        row = conn.execute("SELECT country_code, lat, lon FROM places WHERE code = ? AND kind = 'city'",
                           (code,)).fetchone()
        if row and row[1] is not None:
            info[code] = (row[0], (row[1], row[2]))

    pairs = {}
    for a, (country_a, pos_a) in info.items():
        others = sorted(
            (distance_km(pos_a, pos_b), b)
            for b, (country_b, pos_b) in info.items()
            if country_b != country_a)
        for km, b in others[:nearest]:
            if km <= max_km:
                pairs[(a, b)] = km
                pairs[(b, a)] = km  # both directions
    routes = sorted((a, b, round(km)) for (a, b), km in pairs.items())
    return routes, list(info)


def main():
    p = argparse.ArgumentParser(description="Fetch fares between nearby destination cities.")
    p.add_argument("--cities", type=int, default=CITIES, help="destination cities to link")
    p.add_argument("--nearest", type=int, default=NEAREST, help="links per city")
    p.add_argument("--max-km", type=float, default=MAX_KM)
    p.add_argument("--months", type=int, default=0, help="only the next N months (0 = all fetched months)")
    p.add_argument("--dry-run", action="store_true", help="print planned API calls, make none")
    p.add_argument("--refresh", action="store_true", help="don't skip recently made calls")
    args = p.parse_args()

    conn = sqlite3.connect(DB_PATH)
    create_tables(conn)
    if not args.dry_run:
        ensure_reference_data(conn)
    routes, cities = link_routes(conn, args.cities, args.nearest, args.max_km)
    months = upcoming_months()
    if args.months:
        months = months[:args.months]

    print(f"{len(cities)} destination cities: {', '.join(cities)}")
    print(f"{len(routes)} routes between nearby cities (both directions), {len(months)} months: "
          f"{', '.join(months)}")
    if args.dry_run:
        for a, b, km in routes[:12]:
            print(f"    {a} -> {b}  {km} km")
        if len(routes) > 12:
            print(f"    ... and {len(routes) - 12} more")

    calls = [("calendar", a, b, month, CALENDAR_MARKET) for month in months for a, b, _ in routes]
    total = run_calls(conn, calls, dry_run=args.dry_run, refresh=args.refresh)
    conn.close()
    if not args.dry_run:
        print(f"Done. {total} fares fetched into {DB_PATH}")


if __name__ == "__main__":
    main()
