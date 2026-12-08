"""
Country maximizer: pick the set of trips that adds the most new countries within your budget.

How it works
1. Build candidate trips: fly home -> city X, stay a few nights, fly X -> home.
   Cost = outbound fare + return fare + nights x daily cost for that country (costs.csv).
2. Choose trips with an integer program (OR-Tools CP-SAT):
     - each trip is a yes/no decision
     - total cost <= budget
     - trips can't overlap (plus a rest gap between them)
     - at most one trip per country (repeats don't add a new country)
     - skip blocked dates (exams, other plans)
   Objective: as many new countries as possible; among equal counts, the cheapest plan.

Examples
    python maximizer.py --budget 3000
    python maximizer.py --budget 1500 --start 2027-02-01 --end 2027-05-31 --min-nights 2 --max-nights 3
    python maximizer.py --budget 3000 --blocked 2027-03-15:2027-03-22 2027-05-20:2027-06-05
    python maximizer.py --budget 1500 --ignore-visited --no-fetch   # a typical user's plan
"""

import argparse
import bisect
import csv
import sqlite3
from collections import defaultdict
from datetime import date, datetime, timedelta

from ortools.sat.python import cp_model

from fetch_data import CALENDAR_MARKET, DB_PATH, MONTHS, ORIGINS, create_tables, months_between, run_calls
from visited import is_new, visited_set

DEFAULT_DAILY_EUR = 60  # used when a country isn't in costs.csv
CANDIDATES_PER_COUNTRY = 40  # keeps the problem small without losing good options


def pick_cities(conn, max_countries, cities_per_country, visited):
    """The cheapest few cities in each new country we can reach from home.

    Returns a list of (city code, home airport it's cheapest from), for at most
    `max_countries` countries (cheapest countries first).
    """
    o = ",".join("?" * len(ORIGINS))
    rows = conn.execute(
        f"""SELECT f.destination, p.country_code, f.origin_airport, MIN(f.price) AS price
            FROM fares f JOIN places p ON p.code = f.destination
            WHERE f.origin_airport IN ({o}) AND f.departure_at >= date('now')
            GROUP BY f.destination, f.origin_airport
            ORDER BY price""",
        ORIGINS,
    ).fetchall()

    cities = defaultdict(list)  # country -> [(city, home)], cheapest first
    seen = set()
    for city, country, home, price in rows:
        if not is_new(country, visited) or city in seen:
            continue
        seen.add(city)  # rows are sorted by price, so the first home seen is the cheapest
        cities[country].append((city, home))

    # dicts keep insertion order, so countries are already cheapest first
    picked = []
    for country in list(cities)[:max_countries]:
        picked.extend(cities[country][:cities_per_country])
    return picked


def fetch_round_trip_calendars(conn, args):
    """Calendars for home -> city and city -> home, for the cities worth considering."""
    cities = pick_cities(conn, args.max_countries, args.cities_per_country, visited_set(args.ignore_visited))
    months = months_between(args.start, args.end)
    print(f"Calendars for {len(cities)} cities: {', '.join(c for c, _ in cities) or 'none'}")
    calls = []
    for month in months:
        for city, home in cities:
            calls.append(("calendar", home, city, month, CALENDAR_MARKET))
            calls.append(("calendar", city, home, month, CALENDAR_MARKET))
    run_calls(conn, calls, dry_run=args.dry_run, refresh=args.refresh)


def load_daily_costs(path="costs.csv"):
    with open(path, newline="") as f:
        return {row["country_code"]: float(row["daily_eur"]) for row in csv.DictReader(f)}


def parse_time(s):
    return datetime.fromisoformat(s)  # handles the +01:00 offsets


def load_legs(conn, max_minutes):
    """Outbound legs (home -> X) and return legs (X -> home), with X's country.

    Skips flights that already departed, and legs longer than max_minutes door to
    door (connections included). A leg with unknown duration is kept.
    """
    o = ",".join("?" * len(ORIGINS))
    keep = "AND f.departure_at >= date('now') AND COALESCE(f.duration, 0) <= ?"
    outbound = conn.execute(
        f"""SELECT f.destination, p.country_code, f.departure_at, f.duration, f.price, f.origin_airport, f.link
            FROM fares f JOIN places p ON p.code = f.destination
            WHERE (f.origin_airport IN ({o}) OR f.origin IN ({o})) {keep}""",
        (*ORIGINS, *ORIGINS, max_minutes),
    ).fetchall()
    back = conn.execute(
        f"""SELECT f.origin, f.departure_at, f.duration, f.price, f.destination_airport, f.link
            FROM fares f
            WHERE (f.destination_airport IN ({o}) OR f.destination IN ({o})) {keep}""",
        (*ORIGINS, *ORIGINS, max_minutes),
    ).fetchall()
    return outbound, back


def build_candidates(outbound, back, args, daily_costs, blocked, visited):
    """Pair each outbound flight with return flights that fit the stay length."""
    # Index return legs by the city they leave from, sorted by departure time.
    returns = defaultdict(list)
    for city, dep, dur, price, home, link in back:
        returns[city].append((parse_time(dep), dur or 0, price, home, link))
    for city in returns:
        returns[city].sort(key=lambda r: r[0])

    start, end = args.start, args.end
    best = {}  # (city, outbound date, return date) -> cheapest candidate

    for city, country, dep, dur, price, home, link in outbound:
        if not is_new(country, visited) or city not in returns:
            continue
        out_dep = parse_time(dep)
        arrive = out_dep + timedelta(minutes=dur or 0)
        if out_dep.date() < start:
            continue

        # Rough window first (a day of slack each side), exact night count below.
        lst = returns[city]
        times = [r[0] for r in lst]
        lo = bisect.bisect_left(times, arrive + timedelta(days=args.min_nights - 1))
        hi = bisect.bisect_right(times, arrive + timedelta(days=args.max_nights + 1))

        for ret_dep, ret_dur, ret_price, ret_home, ret_link in lst[lo:hi]:
            # Nights = calendar days between landing in X and flying home from X.
            # Land Fri, fly home Sun = 2 nights (Fri and Sat).
            nights = (ret_dep.date() - arrive.date()).days
            if not args.min_nights <= nights <= args.max_nights:
                continue
            ret_arrive = ret_dep + timedelta(minutes=ret_dur)
            if ret_arrive.date() > end:
                continue
            first_day, last_day = out_dep.date(), ret_arrive.date()
            if any(first_day <= b_end and last_day >= b_start for b_start, b_end in blocked):
                continue

            daily = daily_costs.get(country, DEFAULT_DAILY_EUR)
            total = price + ret_price + nights * daily
            key = (city, first_day, last_day)
            if key not in best or total < best[key]["total"]:
                best[key] = {
                    "city": city, "country": country,
                    "first_day": first_day, "last_day": last_day, "nights": nights,
                    "out_price": price, "ret_price": ret_price,
                    "stay_cost": nights * daily, "total": total,
                    "home_out": home, "home_back": ret_home,
                    "out_dep": out_dep, "ret_dep": ret_dep,
                    "out_link": link, "ret_link": ret_link,
                }

    # Keep the cheapest few per country so the solver stays fast.
    by_country = defaultdict(list)
    for c in best.values():
        by_country[c["country"]].append(c)
    candidates = []
    for trips in by_country.values():
        trips.sort(key=lambda t: t["total"])
        candidates.extend(trips[:CANDIDATES_PER_COUNTRY])
    return candidates


def optimize(candidates, args):
    """Choose trips with CP-SAT. Returns the chosen candidates."""
    model = cp_model.CpModel()
    chosen = [model.new_bool_var(f"trip_{i}") for i in range(len(candidates))]

    # No overlaps: each trip occupies [first day, last day + rest gap).
    intervals = []
    for i, c in enumerate(candidates):
        start = (c["first_day"] - args.start).days
        length = (c["last_day"] - c["first_day"]).days + 1 + args.gap_days
        intervals.append(model.new_optional_fixed_size_interval_var(start, length, chosen[i], f"iv_{i}"))
    model.add_no_overlap(intervals)

    # At most one trip per country.
    by_country = defaultdict(list)
    for i, c in enumerate(candidates):
        by_country[c["country"]].append(chosen[i])
    for trips in by_country.values():
        model.add(sum(trips) <= 1)

    # Budget and trip count. CP-SAT needs integers, so round costs up to whole euros.
    costs = [int(-(-c["total"] // 1)) for c in candidates]
    model.add(sum(cost * x for cost, x in zip(costs, chosen)) <= int(args.budget))
    if args.max_trips:
        model.add(sum(chosen) <= args.max_trips)

    # Maximize countries first (big weight), then prefer the cheaper plan.
    big = int(args.budget) + 1
    model.maximize(sum(big * x for x in chosen) - sum(cost * x for cost, x in zip(costs, chosen)))

    solver = cp_model.CpSolver()
    solver.parameters.max_time_in_seconds = args.time_limit
    status = solver.solve(model)
    if status not in (cp_model.OPTIMAL, cp_model.FEASIBLE):
        return [], status
    picked = [c for i, c in enumerate(candidates) if solver.value(chosen[i])]
    return sorted(picked, key=lambda c: c["first_day"]), status


def last_day_of(month):
    """'2027-05' -> date(2027, 5, 31)."""
    y, m = map(int, month.split("-"))
    first_of_next = date(y + 1, 1, 1) if m == 12 else date(y, m + 1, 1)
    return first_of_next - timedelta(days=1)


def parse_date(s):
    return date.fromisoformat(s)


def parse_blocked(items):
    blocked = []
    for item in items or []:
        a, b = item.split(":")
        blocked.append((parse_date(a), parse_date(b)))
    return blocked


def main():
    p = argparse.ArgumentParser(description="Plan trips that add the most new countries within budget.")
    p.add_argument("--budget", type=float, required=True, help="total € for flights + stays")
    p.add_argument("--start", type=parse_date, default=date.today(), help="default: today")
    p.add_argument("--end", type=parse_date, default=last_day_of(MONTHS[-1]),
                   help="default: end of the fetched months")
    p.add_argument("--min-nights", type=int, default=2)
    p.add_argument("--max-nights", type=int, default=4)
    p.add_argument("--gap-days", type=int, default=3, help="rest days between trips")
    p.add_argument("--max-trips", type=int, default=0, help="0 = no limit")
    p.add_argument("--blocked", nargs="*", help="date ranges to avoid, e.g. 2027-03-15:2027-03-22")
    p.add_argument("--time-limit", type=float, default=30, help="solver seconds")
    p.add_argument("--max-flight-hours", type=float, default=12,
                   help="drop flights longer than this, connections included")
    p.add_argument("--ignore-visited", action="store_true", help="treat only DK and SE as visited")
    p.add_argument("--max-countries", type=int, default=15, help="countries to fetch calendars for")
    p.add_argument("--cities-per-country", type=int, default=2)
    p.add_argument("--no-fetch", action="store_true", help="use data already in data.db")
    p.add_argument("--dry-run", action="store_true", help="print planned API calls, make none")
    p.add_argument("--refresh", action="store_true", help="don't skip recently fetched routes")
    args = p.parse_args()

    conn = sqlite3.connect(DB_PATH)
    create_tables(conn)
    if not args.no_fetch:
        fetch_round_trip_calendars(conn, args)
        if args.dry_run:
            conn.close()
            return
    outbound, back = load_legs(conn, args.max_flight_hours * 60)
    conn.close()

    daily_costs = load_daily_costs()
    candidates = build_candidates(outbound, back, args, daily_costs, parse_blocked(args.blocked),
                                  visited_set(args.ignore_visited))
    countries = {c["country"] for c in candidates}
    print(f"{len(candidates)} candidate trips covering {len(countries)} new countries")
    defaulted = sorted(countries - set(daily_costs))
    if defaulted:
        print(f"No row in costs.csv, so used the €{DEFAULT_DAILY_EUR}/day default for: {', '.join(defaulted)}")
    if not candidates:
        print("No round trips found. Check that fetch_data.py pulled return fares (fares INTO CPH/MMX).")
        return

    plan, status = optimize(candidates, args)
    if not plan:
        print("No plan fits the budget and dates. Try a bigger budget or wider dates.")
        return

    spent = sum(c["total"] for c in plan)
    label = "optimal" if status == cp_model.OPTIMAL else "best found in time limit"
    print(f"\nPlan ({label}): {len(plan)} new countries, about €{spent:.0f} of €{args.budget:.0f}\n")
    for c in plan:
        print(f"{c['first_day']:%a %d %b} -> {c['last_day']:%a %d %b}  {c['country']}  {c['city']}  "
              f"{c['nights']} nights  ~€{c['total']:.0f}")
        print(f"    flights €{c['out_price']:.0f} ({c['home_out']}) + €{c['ret_price']:.0f} ({c['home_back']}),"
              f"  stay ~€{c['stay_cost']:.0f}")
    print(f"\nRemaining budget: about €{args.budget - spent:.0f}")
    print("All prices are cached or estimated. Check fares before booking; edit costs.csv to match how you travel.")


if __name__ == "__main__":
    main()
