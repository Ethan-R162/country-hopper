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

--daily (what the daily task runs) is lighter:
- "hot" routes are refreshed with those normal rules: city-to-city routes in
  watched_routes, or used by a multi-country trip in the top plans (see top_plans()).
- every other link route is refreshed once a week.

Examples
    python fetch_links.py --dry-run          # list the routes and count the calls, make none
    python fetch_links.py                    # fetch them
    python fetch_links.py --months 3         # only the next 3 months
    python fetch_links.py --daily --dry-run  # what the daily task would do
    python fetch_links.py --rank             # city pairs used most by the top plans
    python fetch_links.py --ignav-top 29 --dry-run   # ignav calls for the top 29 pairs (count only)
"""

import argparse
import math
import sqlite3
from collections import Counter
from datetime import date

from fetch_data import (CALENDAR_MARKET, DB_PATH, ORIGINS, create_tables, ensure_reference_data,
                        max_age_days, run_calls, upcoming_months)
from maximizer import MONTHS, home_codes, last_day_of, pick_cities, plan_trips
from visited import TYPICAL_VISITED, visited_set

CITIES = 30         # how many destination cities (one per country)
NEAREST = 6         # links per city
MAX_KM = 1500       # don't link cities further apart than this
COLD_DAYS = 7       # --daily: routes not in use are refreshed this often

# The "top plans": the plans people are most likely to ask for.
TOP_BUDGETS = (500, 800, 1200, 1500, 2000, 3000)
WEEKENDS = ({3, 4, 5}, {6, 0})  # Thu/Fri/Sat out, Sun/Mon back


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


def top_plans(conn):
    """Plans for common requests: a typical user (DK/SE) at several budgets, any day and
    weekends only, plus your own visited list. Returns a Counter of (from, to) flight
    legs between cities that appear in their multi-country trips."""
    home = home_codes(conn)
    start, end = date.today(), last_day_of(MONTHS[-1])
    requests = [(TYPICAL_VISITED, b, days) for b in TOP_BUDGETS for days in ((), WEEKENDS)]
    requests += [(visited_set(False), b, ()) for b in (1500, 3000)]
    used = Counter()
    for visited, budget, days in requests:
        depart, back = days or ((), ())
        result = plan_trips(conn, visited, budget, start, end, time_limit=10,
                            depart_days=depart, return_days=back)
        for trip in result["plan"]:
            if len(trip["countries"]) < 2:
                continue
            for leg in trip["legs"]:
                if leg["kind"] == "flight" and leg["from"] not in home and leg["to"] not in home:
                    used[(leg["from"], leg["to"])] += 1
    return used


def watched_links(conn):
    """City-to-city routes (neither end at home) in watched_routes."""
    home = home_codes(conn)
    return {(o, d) for o, d in conn.execute("SELECT origin, destination FROM watched_routes")
            if o not in home and d not in home}


def main():
    p = argparse.ArgumentParser(description="Fetch fares between nearby destination cities.")
    p.add_argument("--cities", type=int, default=CITIES, help="destination cities to link")
    p.add_argument("--nearest", type=int, default=NEAREST, help="links per city")
    p.add_argument("--max-km", type=float, default=MAX_KM)
    p.add_argument("--months", type=int, default=0, help="only the next N months (0 = all fetched months)")
    p.add_argument("--daily", action="store_true",
                   help="hot routes on the normal schedule, the rest weekly")
    p.add_argument("--rank", action="store_true",
                   help="list the city pairs the top plans use most, fetch nothing")
    p.add_argument("--ignav-top", type=int, default=0,
                   help="live ignav calendars for the N pairs the top plans use most (use --dry-run first)")
    p.add_argument("--ignav-months", type=int, default=2, help="with --ignav-top: next N full months")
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

    if args.rank:
        used = top_plans(conn)
        print(f"\nCity pairs used by multi-country trips in {len(TOP_BUDGETS) * 2 + 2} top plans:")
        for (a, b), n in used.most_common():
            print(f"    {a} -> {b}  in {n} plan(s)")
        conn.close()
        return

    if args.ignav_top:
        import ignav  # only needed here
        used = top_plans(conn).most_common(args.ignav_top)
        # the next full months (this month is mostly over or already fetched)
        ignav_months = upcoming_months()[1:1 + args.ignav_months]
        print(f"\nignav for the top {len(used)} pairs ({', '.join(f'{a}-{b}' for (a, b), _ in used)}), "
              f"months {', '.join(ignav_months)}")
        # If ignav rejects a city code, retry with the airport Aviasales used (not billed).
        fallback = dict(conn.execute(
            """SELECT origin, origin_airport FROM current_fares
               WHERE origin_airport IS NOT NULL AND origin_airport != origin GROUP BY origin"""))
        ignav.plan_and_run(conn, [(a, b, m) for m in ignav_months for (a, b), _ in used],
                           dry_run=args.dry_run, refresh=args.refresh, fallback=fallback)
        conn.close()
        return

    calls = [("calendar", a, b, month, CALENDAR_MARKET) for month in months for a, b, _ in routes]
    max_age = None
    if args.daily:
        hot = watched_links(conn) | set(top_plans(conn))
        link_set = {(a, b) for a, b, _ in routes}
        # watched city-to-city routes that aren't link routes get fetched too
        calls += [("calendar", a, b, month, CALENDAR_MARKET)
                  for month in months for a, b in sorted(hot - link_set)]
        print(f"--daily: {len(hot)} hot routes on the normal schedule "
              f"({len(hot & link_set)} of them link routes), "
              f"{len(link_set - hot)} link routes weekly")

        def max_age(call):
            return max_age_days(call[3]) if (call[1], call[2]) in hot else COLD_DAYS

    total = run_calls(conn, calls, dry_run=args.dry_run, refresh=args.refresh, max_age=max_age)
    conn.close()
    if not args.dry_run:
        print(f"Done. {total} fares fetched into {DB_PATH}")


if __name__ == "__main__":
    main()
