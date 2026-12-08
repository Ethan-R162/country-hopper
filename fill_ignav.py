"""
Fill and refresh ignav live price calendars (direct flights) in data.db.

Full fill (run once, then occasionally):
    python fill_ignav.py --dry-run     # count calls and show the free budget, send nothing
    python fill_ignav.py               # home <-> the 25 cheapest new-country destinations,
                                       # both directions, every month in MONTHS

Daily refresh (only when IGNAV_DAILY = True in ignav.py; off until billing is set up):
    python fill_ignav.py --daily       # watched routes used in the last 14 days, next 2 months

Destinations are chosen for a TYPICAL user (only DK and SE visited), from the
Aviasales data we already have: the 25 cheapest cities with a direct flight from
home, at most 2 per country. A city served directly from both CPH and MMX gets
calendars from both.
"""

import argparse
import sqlite3
from collections import defaultdict
from datetime import datetime, timedelta, timezone

from fetch_data import DB_PATH, MONTHS, ORIGINS, create_tables, ensure_reference_data, near_months
from ignav import IGNAV_DAILY, plan_and_run
from visited import is_new, visited_set

N_DESTINATIONS = 25
PER_COUNTRY = 2
WATCH_DAYS = 14  # daily refresh covers routes used in the last 14 days


def pick_destinations(conn):
    """[(home airport, city code, fallback airport)] for the fill.

    Only cities with a DIRECT Aviasales fare from that home, because ignav
    calendars are fetched for direct flights only.
    """
    o = ",".join("?" * len(ORIGINS))
    rows = conn.execute(
        f"""SELECT f.destination, p.country_code, f.origin_airport, MIN(f.price) AS price,
                   f.destination_airport
            FROM fares f JOIN places p ON p.code = f.destination
            WHERE f.source = 'aviasales' AND f.transfers = 0
              AND f.origin_airport IN ({o}) AND f.departure_at >= date('now')
            GROUP BY f.destination, f.origin_airport
            ORDER BY price""",
        ORIGINS,
    ).fetchall()

    visited = visited_set(ignore_visited=True)
    per_country, chosen = defaultdict(int), []   # chosen cities, cheapest first
    homes = defaultdict(list)                    # city -> [(home, airport of its cheapest fare)]
    for city, country, home, price, airport in rows:
        if not is_new(country, visited):
            continue
        homes[city].append((home, airport))
        if city not in chosen and len(chosen) < N_DESTINATIONS and per_country[country] < PER_COUNTRY:
            chosen.append(city)
            per_country[country] += 1
    return [(home, city, airport) for city in chosen for home, airport in homes[city]]


def full_fill_routes(conn):
    picks = pick_destinations(conn)
    cities = sorted({c for _, c, _ in picks})
    both = sorted({c for c in cities if sum(1 for _, x, _ in picks if x == c) > 1})
    print(f"{len(cities)} destinations: {', '.join(cities)}")
    print(f"served directly from both homes: {', '.join(both) or 'none'}")
    routes, fallback = [], {}
    for home, city, airport in picks:
        if airport and airport != city:
            fallback[city] = airport
        for month in MONTHS:
            routes.append((home, city, month))
            routes.append((city, home, month))
    return routes, fallback


def daily_routes(conn):
    since = (datetime.now(timezone.utc) - timedelta(days=WATCH_DAYS)).isoformat()
    watched = conn.execute("SELECT origin, destination FROM watched_routes WHERE last_used_at >= ?",
                           (since,)).fetchall()
    print(f"{len(watched)} watched routes used in the last {WATCH_DAYS} days")
    return [(o, d, m) for o, d in watched for m in sorted(near_months())]


def main():
    p = argparse.ArgumentParser(description="Fill / refresh ignav live price calendars.")
    p.add_argument("--daily", action="store_true", help="refresh watched routes, next 2 months")
    p.add_argument("--dry-run", action="store_true", help="count calls, send nothing")
    p.add_argument("--refresh", action="store_true", help="don't skip recently fetched route-months")
    p.add_argument("--allow-paid", action="store_true", help="allow using up the free requests")
    args = p.parse_args()

    if args.daily and not IGNAV_DAILY:
        print("ignav daily refresh is off (IGNAV_DAILY = False in ignav.py). Nothing to do.")
        return

    conn = sqlite3.connect(DB_PATH)
    create_tables(conn)
    if not args.dry_run:
        ensure_reference_data(conn)  # needs airport -> city codes
    if args.daily:
        routes, fallback = daily_routes(conn), {}
    else:
        routes, fallback = full_fill_routes(conn)
    plan_and_run(conn, routes, dry_run=args.dry_run, refresh=args.refresh,
                 allow_paid=args.allow_paid, fallback=fallback)
    conn.close()


if __name__ == "__main__":
    main()
