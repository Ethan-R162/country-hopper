"""
Stopover finder: add a new country on the way to somewhere you're already going.

For a trip from home (CPH/MMX) to a destination C, it looks at every hub B and asks:
    does home -> B, a stay of a day or more in B, then B -> C
    cost only a little more than flying home -> C?
It keeps hubs in countries you haven't visited and ranks them by extra cost.

How it gets data (two steps, each skipping calls made in the last 3 days):
    1. fares from everywhere into C, to learn which hubs fly there
    2. route calendars (cheapest fare per day) for home -> hub, hub -> C and
       home -> C, for up to --max-hubs hubs in new countries

Examples:
    python stopover_finder.py ATH
    python stopover_finder.py ATH --dry-run                  # count API calls, make none
    python stopover_finder.py ATH --months 2027-03 2027-04 --max-extra 60
    python stopover_finder.py LIS --min-hours 24 --max-hours 72 --no-fetch
    python stopover_finder.py ATH --max-flight-hours 8 --ignore-visited

Use city codes for the destination (ATH, LIS, ROM, MIL, LON...).
"""

import argparse
import sqlite3

from fetch_data import (CALENDAR_MARKET, DB_PATH, MARKETS, ORIGINS, create_tables, run_calls,
                        upcoming_months)
from visited import is_new, visited_set

AVIASALES = "https://www.aviasales.com"  # fares' `link` is relative to this site


def pick_hubs(conn, destination, dest_country, max_hubs, visited):
    """Hubs in new countries that we can reach from home, best candidates first.

    Returns a list of (hub city code, [home airports that fly there]).
    Hubs already known to fly to the destination come first, then the
    cheapest to reach from home.
    """
    o = ",".join("?" * len(ORIGINS))
    rows = conn.execute(
        f"""SELECT f.destination, p.country_code, f.origin_airport, MIN(f.price)
            FROM fares f JOIN places p ON p.code = f.destination
            WHERE f.origin_airport IN ({o}) AND f.departure_at >= date('now')
            GROUP BY f.destination, f.origin_airport""",
        ORIGINS,
    ).fetchall()
    flies_to_dest = {r[0] for r in conn.execute(
        "SELECT DISTINCT origin FROM fares WHERE destination = ? OR destination_airport = ?",
        (destination, destination),
    )}

    homes, cheapest = {}, {}
    for hub, country, home, price in rows:
        if not is_new(country, visited) or country == dest_country or hub == destination:
            continue
        homes.setdefault(hub, []).append(home)
        cheapest[hub] = min(price, cheapest.get(hub, price))

    order = sorted(homes, key=lambda h: (h not in flies_to_dest, cheapest[h]))
    return [(hub, homes[hub]) for hub in order[:max_hubs]]


def fetch_for_destination(conn, destination, dest_country, months, max_hubs, visited, dry_run, refresh):
    """Step 1: fares into C. Step 2: calendars for the legs that matter."""
    print(f"Step 1: fares from everywhere into {destination}")
    run_calls(conn, [("dates", None, destination, m, mk) for mk in MARKETS for m in months],
              dry_run=dry_run, refresh=refresh)

    hubs = pick_hubs(conn, destination, dest_country, max_hubs, visited)
    print(f"\nStep 2: calendars for {len(hubs)} hubs in new countries: {', '.join(h for h, _ in hubs) or 'none'}")
    calls = []
    for month in months:
        for home in ORIGINS:  # the baseline: home -> C
            calls.append(("calendar", home, destination, month, CALENDAR_MARKET))
        for hub, hub_homes in hubs:
            for home in hub_homes:
                calls.append(("calendar", home, hub, month, CALENDAR_MARKET))
            calls.append(("calendar", hub, destination, month, CALENDAR_MARKET))
    run_calls(conn, calls, dry_run=dry_run, refresh=refresh)


def cheapest_direct(conn, destination, months, max_minutes):
    """Cheapest home -> destination fare in the window: the baseline to beat.

    Uses the same flight-time limit as the stopover legs, so it's a fair comparison.
    """
    o = ",".join("?" * len(ORIGINS))
    m = ",".join("?" * len(months))
    row = conn.execute(
        f"""SELECT MIN(price) FROM fares
            WHERE (origin_airport IN ({o}) OR origin IN ({o}))
              AND (destination = ? OR destination_airport = ?)
              AND substr(departure_at, 1, 7) IN ({m})
              AND departure_at >= date('now')
              AND COALESCE(duration, 0) <= ?""",
        (*ORIGINS, *ORIGINS, destination, destination, *months, max_minutes),
    ).fetchone()
    return row[0]


def find_stopovers(conn, destination, months, min_hours, max_hours, max_minutes):
    """Every home -> B -> destination pair where the stay in B fits the window.

    Legs taking longer than max_minutes door to door (connections included) are
    dropped, and so are flights that have already departed.

    julianday() turns a timestamp into a number of days, so subtracting two of
    them gives a gap in days; times 24 gives hours. SQLite understands the
    +01:00 style offsets in departure_at and converts to UTC first.
    Arrival in B = departure + flight duration (minutes / 1440 = days).
    """
    o = ",".join("?" * len(ORIGINS))
    m = ",".join("?" * len(months))
    query = f"""
        WITH legs AS (
            SELECT f.*,
                   p.country_code                                         AS dest_country,
                   julianday(f.departure_at)                              AS dep_jd,
                   julianday(f.departure_at) + COALESCE(f.duration, 0) / 1440.0 AS arr_jd
            FROM fares f
            JOIN places p ON p.code = f.destination
            WHERE COALESCE(f.duration, 0) <= ?          -- unknown duration: keep
              AND f.departure_at >= date('now')
        )
        SELECT
            l1.destination                  AS hub,
            hp.name                         AS hub_name,
            l1.dest_country                 AS hub_country,
            c.name                          AS hub_country_name,
            l1.origin_airport               AS home,
            l1.departure_at                 AS leg1_departs,
            l1.price                        AS leg1_price,
            l2.departure_at                 AS leg2_departs,
            l2.price                        AS leg2_price,
            l1.price + l2.price             AS total,
            (l2.dep_jd - l1.arr_jd) * 24    AS stop_hours,
            l1.link                         AS leg1_link,
            l2.link                         AS leg2_link
        FROM legs l1
        JOIN legs l2          ON l2.origin = l1.destination
        JOIN places hp        ON hp.code = l1.destination
        LEFT JOIN countries c ON c.code = l1.dest_country
        WHERE (l1.origin_airport IN ({o}) OR l1.origin IN ({o}))
          AND (l2.destination = ? OR l2.destination_airport = ?)
          AND l1.destination <> ?
          AND substr(l1.departure_at, 1, 7) IN ({m})
          AND (l2.dep_jd - l1.arr_jd) * 24 BETWEEN ? AND ?
        ORDER BY total
    """
    params = (max_minutes, *ORIGINS, *ORIGINS, destination, destination, destination, *months,
              min_hours, max_hours)
    conn.row_factory = sqlite3.Row
    return conn.execute(query, params).fetchall()


def country_of(conn, code):
    row = conn.execute("SELECT country_code FROM places WHERE code = ?", (code,)).fetchone()
    return row[0] if row else None


def main():
    parser = argparse.ArgumentParser(description="Find new countries to add as a stopover.")
    parser.add_argument("destination", help="city code you're going to, e.g. ATH")
    parser.add_argument("--months", nargs="+", default=upcoming_months(), help="e.g. 2027-03 2027-04")
    parser.add_argument("--max-extra", type=float, default=40, help="max € above the cheapest direct fare")
    parser.add_argument("--min-hours", type=float, default=20, help="shortest stay in the hub")
    parser.add_argument("--max-hours", type=float, default=96, help="longest stay in the hub")
    parser.add_argument("--top", type=int, default=15)
    parser.add_argument("--max-hubs", type=int, default=10, help="hubs to fetch calendars for")
    parser.add_argument("--max-flight-hours", type=float, default=12,
                        help="drop legs longer than this, connections included")
    parser.add_argument("--ignore-visited", action="store_true", help="treat only DK and SE as visited")
    parser.add_argument("--no-fetch", action="store_true", help="use data already in data.db")
    parser.add_argument("--dry-run", action="store_true", help="print planned API calls, make none")
    parser.add_argument("--refresh", action="store_true", help="don't skip recently fetched routes")
    args = parser.parse_args()
    dest = args.destination.upper()
    visited = visited_set(args.ignore_visited)
    max_minutes = args.max_flight_hours * 60

    conn = sqlite3.connect(DB_PATH)
    create_tables(conn)
    dest_country = country_of(conn, dest)
    if not args.no_fetch:
        fetch_for_destination(conn, dest, dest_country, args.months, args.max_hubs, visited,
                              args.dry_run, args.refresh)
        if args.dry_run:
            conn.close()
            return

    direct = cheapest_direct(conn, dest, args.months, max_minutes)
    pairs = find_stopovers(conn, dest, args.months, args.min_hours, args.max_hours, max_minutes)
    conn.close()

    # Keep only new countries (not visited, not avoided, not the destination's own country),
    # and only the cheapest option per country. Rows arrive sorted by total.
    best = {}
    for r in pairs:
        country = r["hub_country"]
        if not is_new(country, visited) or country == dest_country:
            continue
        if country not in best:
            best[country] = r

    results = list(best.values())
    if direct is not None:
        results = [r for r in results if r["total"] - direct <= args.max_extra]

    print()
    if direct is None:
        print(f"No direct-route price to {dest} in the cache, so showing totals only.")
    else:
        print(f"Cheapest home -> {dest}: €{direct:.0f}  (cached estimate)")
    print(f"{len(results)} new countries you could add as a stopover\n")

    for r in results[: args.top]:
        extra = ""
        if direct is not None:
            diff = r["total"] - direct
            extra = f"(+€{diff:.0f} vs direct)" if diff > 0 else f"(€{-diff:.0f} CHEAPER than direct)"
        print(f"{r['hub_country_name'] or r['hub_country']} via {r['hub_name'] or r['hub']}  "
              f"total €{r['total']:.0f} {extra}  stay {r['stop_hours']:.0f}h")
        print(f"   {r['home']} -> {r['hub']}  {r['leg1_departs'][:16]}  €{r['leg1_price']:.0f}")
        print(f"   {r['hub']} -> {dest}  {r['leg2_departs'][:16]}  €{r['leg2_price']:.0f}")
        if r["leg1_link"] and r["leg2_link"]:
            print(f"   {AVIASALES}{r['leg1_link']}")
            print(f"   {AVIASALES}{r['leg2_link']}")
        print()

    print("Prices are cached estimates, often days old. Check them before booking.")
    print("These are SEPARATE tickets: if leg 1 is late, the second airline owes you nothing.")
    print("The stay of a day or more is what makes that risk small.")


if __name__ == "__main__":
    main()
