"""
Stopover finder: add a new country on the way to somewhere you're already going.

For a trip from home (CPH/MMX) to a destination C, it looks at every hub B and asks:
    does home -> B, a stay of a day or more in B, then B -> C
    cost only a little more than flying home -> C?
It keeps hubs in countries you haven't visited and ranks them by extra cost.

How it gets data (each step skips calls made recently):
    1. Aviasales fares from everywhere into C, to learn which hubs fly there
    2. Aviasales route calendars for home -> hub, hub -> C and home -> C
    3. with --ignav: ignav live calendars (direct flights) for hub -> C and
       home -> C, for the next --ignav-months months (uses the free quota)

Prices are labelled "cached estimate" (Aviasales) or "live price, checked HH:MM
(cheapest that day)" (ignav). Booking links always go to Aviasales.

Examples:
    python stopover_finder.py ATH
    python stopover_finder.py ATH --dry-run                  # count API calls, make none
    python stopover_finder.py ATH --no-fetch --ignav --dry-run
    python stopover_finder.py ATH --months 2027-03 2027-04 --max-extra 60
    python stopover_finder.py ATH --max-flight-hours 8 --ignore-visited

Use city codes for the destination (ATH, LIS, ROM, MIL, LON...).
"""

import argparse
import sqlite3

import ignav
from fetch_data import (CALENDAR_MARKET, DB_PATH, MARKETS, ORIGINS, booking_link, create_tables,
                        price_label, run_calls, upcoming_months, watch_route)
from homes import DEFAULT_HOME, HOMES, get_home, not_ready_note
from visited import is_new, visited_set

# A leg passes the flight-time limit if its duration is within it, or if its duration
# is unknown but it's a direct flight (ignav calendar prices have no duration; a direct
# flight from CPH/MMX within our scope is far below 12 hours).
DURATION_OK = "(f.duration <= ? OR (f.duration IS NULL AND f.transfers = 0))"


def pick_hubs(conn, destination, dest_country, max_hubs, visited, origins=ORIGINS):
    """Hubs in new countries that we can reach from home, best candidates first.

    Returns a list of (hub city code, [home airports that fly there]).
    Hubs already known to fly to the destination come first, then the
    cheapest to reach from home.
    """
    o = ",".join("?" * len(origins))
    rows = conn.execute(
        f"""SELECT f.destination, p.country_code, f.origin_airport, MIN(f.price)
            FROM current_fares f JOIN places p ON p.code = f.destination
            WHERE f.origin_airport IN ({o}) AND f.departure_at >= date('now')
            GROUP BY f.destination, f.origin_airport""",
        tuple(origins),
    ).fetchall()
    flies_to_dest = {r[0] for r in conn.execute(
        "SELECT DISTINCT origin FROM current_fares WHERE destination = ? OR destination_airport = ?",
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


def fetch_for_destination(conn, destination, dest_country, months, max_hubs, visited, dry_run, refresh,
                          origins=ORIGINS):
    """Aviasales. Step 1: fares into C. Step 2: calendars for the legs that matter."""
    print(f"Step 1: fares from everywhere into {destination}")
    run_calls(conn, [("dates", None, destination, m, mk) for mk in MARKETS for m in months],
              dry_run=dry_run, refresh=refresh)

    hubs = pick_hubs(conn, destination, dest_country, max_hubs, visited, origins)
    print(f"\nStep 2: calendars for {len(hubs)} hubs in new countries: {', '.join(h for h, _ in hubs) or 'none'}")
    calls = []
    for month in months:
        for home in origins:  # the baseline: home -> C
            calls.append(("calendar", home, destination, month, CALENDAR_MARKET))
        for hub, hub_homes in hubs:
            for home in hub_homes:
                calls.append(("calendar", home, hub, month, CALENDAR_MARKET))
            calls.append(("calendar", hub, destination, month, CALENDAR_MARKET))
    run_calls(conn, calls, dry_run=dry_run, refresh=refresh)


def fetch_ignav(conn, destination, dest_country, months, max_hubs, visited, dry_run, refresh,
                origins=ORIGINS):
    """ignav live calendars (direct only) for home -> C and hub -> C.

    Only hubs with a known DIRECT flight to C, since ignav calendars are direct-only.
    """
    hubs = [h for h, _ in pick_hubs(conn, destination, dest_country, max_hubs, visited, origins)]
    direct = dict(conn.execute(
        """SELECT origin, MIN(origin_airport) FROM current_fares
           WHERE (destination = ? OR destination_airport = ?) AND transfers = 0
           GROUP BY origin""", (destination, destination)).fetchall())
    hubs = [h for h in hubs if h in direct]
    print(f"\nignav: home -> {destination} and {len(hubs)} hubs with a direct flight: {', '.join(hubs) or 'none'}")
    routes = [(home, destination, m) for m in months for home in origins]
    routes += [(hub, destination, m) for m in months for hub in hubs]
    fallback = {hub: direct[hub] for hub in hubs if direct[hub] and direct[hub] != hub}
    ignav.plan_and_run(conn, routes, dry_run=dry_run, refresh=refresh, fallback=fallback)


def cheapest_direct(conn, destination, months, max_minutes, origins=ORIGINS):
    """Cheapest home -> destination fare in the window: the baseline to beat.

    Uses the same flight-time limit as the stopover legs, so it's a fair comparison.
    Returns (price, source, observed_at), or None.
    """
    o = ",".join("?" * len(origins))
    m = ",".join("?" * len(months))
    return conn.execute(
        f"""SELECT f.price, f.source, f.observed_at FROM current_fares f
            WHERE (f.origin_airport IN ({o}) OR f.origin IN ({o}))
              AND (f.destination = ? OR f.destination_airport = ?)
              AND substr(f.departure_at, 1, 7) IN ({m})
              AND f.departure_at >= date('now')
              AND {DURATION_OK}
            ORDER BY f.price LIMIT 1""",
        (*origins, *origins, destination, destination, *months, max_minutes),
    ).fetchone()


def find_stopovers(conn, destination, months, min_hours, max_hours, max_minutes, origins=ORIGINS):
    """Every home -> B -> destination pair where the stay in B fits the window.

    Legs taking longer than max_minutes door to door (connections included) are
    dropped, and so are flights that have already departed.

    When both legs have a departure TIME (Aviasales), the stay is measured in hours:
    julianday() turns a timestamp into days (SQLite converts +01:00 offsets to UTC),
    so (next departure - arrival) * 24 = hours. ignav calendar prices only have a
    DATE, so if either leg is date-only the stay is counted in nights instead
    (20-96 hours by default becomes 1-4 nights).
    """
    min_nights = max(1, round(min_hours / 24))
    max_nights = max(min_nights, int(max_hours // 24))
    o = ",".join("?" * len(origins))
    m = ",".join("?" * len(months))
    query = f"""
        WITH legs AS (
            SELECT f.*,
                   p.country_code                                         AS dest_country,
                   length(f.departure_at) > 10                            AS time_known,
                   julianday(f.departure_at)                              AS dep_jd,
                   julianday(f.departure_at) + COALESCE(f.duration, 0) / 1440.0 AS arr_jd
            FROM current_fares f
            JOIN places p ON p.code = f.destination
            WHERE {DURATION_OK}
              AND f.departure_at >= date('now')
        )
        SELECT * FROM (
            SELECT
                l1.destination                  AS hub,
                hp.name                         AS hub_name,
                l1.dest_country                 AS hub_country,
                c.name                          AS hub_country_name,
                l1.origin_airport               AS home,
                l1.departure_at                 AS leg1_departs,
                l1.price                        AS leg1_price,
                l1.source                       AS leg1_source,
                l1.observed_at                  AS leg1_observed,
                l1.link                         AS leg1_link,
                l2.origin                       AS hub_origin,
                l2.departure_at                 AS leg2_departs,
                l2.price                        AS leg2_price,
                l2.source                       AS leg2_source,
                l2.observed_at                  AS leg2_observed,
                l2.link                         AS leg2_link,
                l1.price + l2.price             AS total,
                l1.time_known AND l2.time_known AS in_hours,
                (l2.dep_jd - l1.arr_jd) * 24    AS stop_hours,
                julianday(substr(l2.departure_at, 1, 10))
                  - julianday(substr(l1.departure_at, 1, 10)) AS stop_nights
            FROM legs l1
            JOIN legs l2          ON l2.origin = l1.destination
            JOIN places hp        ON hp.code = l1.destination
            LEFT JOIN countries c ON c.code = l1.dest_country
            WHERE (l1.origin_airport IN ({o}) OR l1.origin IN ({o}))
              AND (l2.destination = ? OR l2.destination_airport = ?)
              AND l1.destination <> ?
              AND substr(l1.departure_at, 1, 7) IN ({m})
        )
        WHERE CASE WHEN in_hours THEN stop_hours BETWEEN ? AND ?
                   ELSE stop_nights BETWEEN ? AND ? END
        ORDER BY total
    """
    params = (max_minutes, *origins, *origins, destination, destination, destination, *months,
              min_hours, max_hours, min_nights, max_nights)
    conn.row_factory = sqlite3.Row
    return conn.execute(query, params).fetchall()


# Destinations the website offers in its stopover tab (popular with students).
# Their data is fetched locally (python stopover_finder.py <CODE> --ignore-visited).
POPULAR_DESTINATIONS = ["ATH", "BCN", "LIS", "ROM", "IST", "PAR", "LON", "MAD", "DUB", "NAP"]


def find_options(conn, destination, visited, months, min_hours=20, max_hours=96, max_extra=40,
                 max_flight_hours=12, origins=ORIGINS):
    """The stopover finder's core: the baseline price and the best option per new country.

    Only READS the database (no API calls), so the website can use it too.
    Returns (baseline, options): baseline is (price, source, observed_at) or None;
    options is a list of rows (cheapest first), one per new country.
    """
    destination = destination.upper()
    dest_country = country_of(conn, destination)
    max_minutes = max_flight_hours * 60
    baseline = cheapest_direct(conn, destination, months, max_minutes, origins)
    pairs = find_stopovers(conn, destination, months, min_hours, max_hours, max_minutes, origins)

    # Keep only new countries (not visited, not avoided, not the destination's own country),
    # and only the cheapest option per country. Rows arrive sorted by total.
    best = {}
    for r in pairs:
        country = r["hub_country"]
        if not is_new(country, visited) or country == dest_country:
            continue
        if country not in best:
            best[country] = r
    options = list(best.values())
    if baseline is not None:
        options = [r for r in options if r["total"] - baseline[0] <= max_extra]
    return baseline, options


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
    parser.add_argument("--ignore-visited", action="store_true",
                        help="treat only the home countries as visited")
    parser.add_argument("--home", default=DEFAULT_HOME, help=f"home airports, one of {', '.join(HOMES)}")
    parser.add_argument("--no-fetch", action="store_true", help="don't fetch Aviasales data")
    parser.add_argument("--ignav", action="store_true", help="also fetch ignav live calendars (uses quota)")
    parser.add_argument("--ignav-months", type=int, default=2, help="months ahead for --ignav")
    parser.add_argument("--dry-run", action="store_true", help="print planned API calls, make none")
    parser.add_argument("--refresh", action="store_true", help="don't skip recently fetched routes")
    args = parser.parse_args()
    dest = args.destination.upper()
    try:
        start = get_home(args.home)
    except ValueError as e:
        parser.error(str(e))
    origins = start.airports
    if not_ready_note(start):
        print(not_ready_note(start))
    visited = visited_set(args.ignore_visited, start.countries)
    max_minutes = args.max_flight_hours * 60

    conn = sqlite3.connect(DB_PATH)
    create_tables(conn)
    dest_country = country_of(conn, dest)
    if not args.no_fetch:
        fetch_for_destination(conn, dest, dest_country, args.months, args.max_hubs, visited,
                              args.dry_run, args.refresh, origins)
    if args.ignav:
        fetch_ignav(conn, dest, dest_country, args.months[: args.ignav_months], args.max_hubs, visited,
                    args.dry_run, args.refresh, origins)
    if args.dry_run:
        conn.close()
        return

    direct, results = find_options(conn, dest, visited, args.months, args.min_hours, args.max_hours,
                                   args.max_extra, args.max_flight_hours, origins)

    print()
    if direct is None:
        print(f"No direct-route price to {dest} in the data, so showing totals only.")
    else:
        print(f"Cheapest home -> {dest}: €{direct[0]:.0f}  ({price_label(direct[1], direct[2])})")
    print(f"{len(results)} new countries you could add as a stopover\n")

    for r in results[: args.top]:
        extra = ""
        if direct is not None:
            diff = r["total"] - direct[0]
            extra = f"(+€{diff:.0f} vs direct)" if diff > 0 else f"(€{-diff:.0f} CHEAPER than direct)"
        stay = f"{r['stop_hours']:.0f}h" if r["in_hours"] else f"{r['stop_nights']:.0f} nights"
        print(f"{r['hub_country_name'] or r['hub_country']} via {r['hub_name'] or r['hub']}  "
              f"total €{r['total']:.0f} {extra}  stay {stay}")
        print(f"   {r['home']} -> {r['hub']}  {r['leg1_departs'][:16]:<16}  €{r['leg1_price']:.0f}"
              f"  {price_label(r['leg1_source'], r['leg1_observed'])}")
        print(f"   {r['hub']} -> {dest}  {r['leg2_departs'][:16]:<16}  €{r['leg2_price']:.0f}"
              f"  {price_label(r['leg2_source'], r['leg2_observed'])}")
        print(f"   Book: {booking_link(r['leg1_link'], r['home'], r['hub'], r['leg1_departs'])}")
        print(f"         {booking_link(r['leg2_link'], r['hub_origin'], dest, r['leg2_departs'])}")
        print()
        watch_route(conn, r["home"], r["hub"], "stopover")
        watch_route(conn, r["hub"], dest, "stopover")
    for home in origins:
        watch_route(conn, home, dest, "stopover")
    conn.commit()
    conn.close()

    print("Cached estimates can be days old, and live prices change too. Check before booking.")
    print("These are SEPARATE tickets: if leg 1 is late, the second airline owes you nothing.")
    print("The stay of a day or more is what makes that risk small.")


if __name__ == "__main__":
    main()
