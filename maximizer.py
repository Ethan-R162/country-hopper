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
     - optional weekday rules: which days you leave home / fly home, and weekdays
       you never travel (e.g. a class every Wednesday)
   Objective: as many new countries as possible; among equal counts, the cheapest plan.

Examples
    python maximizer.py --budget 3000
    python maximizer.py --budget 1500 --start 2027-02-01 --end 2027-05-31 --min-nights 2 --max-nights 3
    python maximizer.py --budget 3000 --blocked 2027-03-15:2027-03-22 2027-05-20:2027-06-05
    python maximizer.py --budget 1500 --ignore-visited --no-fetch   # a typical user's plan
    python maximizer.py --budget 1500 --depart-days thu,fri,sat --return-days sun,mon
    python maximizer.py --budget 1500 --blocked-weekdays wed
"""

import argparse
import bisect
import csv
import sqlite3
from collections import defaultdict
from datetime import date, datetime, timedelta
from pathlib import Path
from types import SimpleNamespace

from ortools.sat.python import cp_model

from fetch_data import (CALENDAR_MARKET, DB_PATH, MONTHS, ORIGINS, booking_link, create_tables,
                        months_between, price_label, run_calls, watch_route)
from visited import is_new, visited_set

DEFAULT_DAILY_EUR = 60  # used when a country isn't in costs.csv
CANDIDATES_PER_COUNTRY = 40  # keeps the problem small without losing good options
WEEKDAYS = ["mon", "tue", "wed", "thu", "fri", "sat", "sun"]  # index = date.weekday()


def touches_weekday(first_day, last_day, weekdays):
    """True if any day from first_day to last_day (inclusive) falls on one of `weekdays`."""
    if not weekdays:
        return False
    if (last_day - first_day).days >= 6:
        return True  # a week or longer covers every weekday
    day = first_day
    while day <= last_day:
        if day.weekday() in weekdays:
            return True
        day += timedelta(days=1)
    return False


def pick_cities(conn, max_countries, cities_per_country, visited):
    """The cheapest few cities in each new country we can reach from home.

    Returns a list of (city code, home airport it's cheapest from), for at most
    `max_countries` countries (cheapest countries first).
    """
    o = ",".join("?" * len(ORIGINS))
    rows = conn.execute(
        f"""SELECT f.destination, p.country_code, f.origin_airport, MIN(f.price) AS price
            FROM current_fares f JOIN places p ON p.code = f.destination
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


def load_daily_costs(path=Path(__file__).with_name("costs.csv")):
    with open(path, newline="", encoding="utf-8") as f:
        return {row["country_code"]: float(row["daily_eur"]) for row in csv.DictReader(f)}


def leg_dates(departure_at, duration):
    """(departure date, arrival date) of a leg.

    Aviasales fares have a time ("2027-01-25T10:05:00+01:00"), so arrival =
    departure + duration. ignav calendar prices only have a date ("2027-01-25")
    and are direct flights, so they arrive the same day.
    """
    if len(departure_at) <= 10:
        d = date.fromisoformat(departure_at)
        return d, d
    t = datetime.fromisoformat(departure_at)  # handles the +01:00 offsets
    return t.date(), (t + timedelta(minutes=duration or 0)).date()


def load_legs(conn, max_minutes):
    """Outbound legs (home -> X) and return legs (X -> home), with X's country.

    Reads current_fares, so an ignav price replaces Aviasales prices for the same
    route and day. Skips flights that already departed, and legs longer than
    max_minutes door to door (connections included). A leg with unknown duration
    is kept only if it's a direct flight.
    """
    o = ",".join("?" * len(ORIGINS))
    keep = ("AND f.departure_at >= date('now') "
            "AND (f.duration <= ? OR (f.duration IS NULL AND f.transfers = 0))")
    outbound = conn.execute(
        f"""SELECT f.destination, p.country_code, f.departure_at, f.duration, f.price, f.origin_airport,
                   f.link, f.source, f.observed_at
            FROM current_fares f JOIN places p ON p.code = f.destination
            WHERE (f.origin_airport IN ({o}) OR f.origin IN ({o})) {keep}""",
        (*ORIGINS, *ORIGINS, max_minutes),
    ).fetchall()
    back = conn.execute(
        f"""SELECT f.origin, f.departure_at, f.duration, f.price, f.destination_airport,
                   f.link, f.source, f.observed_at
            FROM current_fares f
            WHERE (f.destination_airport IN ({o}) OR f.destination IN ({o})) {keep}""",
        (*ORIGINS, *ORIGINS, max_minutes),
    ).fetchall()
    return outbound, back


def build_candidates(outbound, back, args, daily_costs, blocked, visited):
    """Pair each outbound flight with return flights that fit the stay length.

    Works in whole days, so Aviasales fares (with times) and ignav calendar prices
    (dates only) can be paired with each other.
    Nights = days between landing in X and flying home from X: land Fri, fly home Sun = 2.
    Weekday rules (empty = any day): args.depart_days for the flight from home,
    args.return_days for the flight home, args.blocked_weekdays for every day of the trip.
    """
    # Index return legs by the city they leave from, sorted by departure date.
    returns = defaultdict(list)
    for city, dep, dur, price, home, link, source, observed in back:
        dep_day, arr_day = leg_dates(dep, dur)
        returns[city].append((dep_day, arr_day, price, home, link, source, observed, dep))
    for city in returns:
        returns[city].sort(key=lambda r: r[0])

    start, end = args.start, args.end
    best = {}  # (city, outbound date, return date) -> cheapest candidate

    for city, country, dep, dur, price, home, link, source, observed in outbound:
        if not is_new(country, visited) or city not in returns:
            continue
        out_day, arrive_day = leg_dates(dep, dur)
        if out_day < start:
            continue
        if args.depart_days and out_day.weekday() not in args.depart_days:
            continue

        # Return flights leaving min_nights..max_nights days after we land.
        lst = returns[city]
        days = [r[0] for r in lst]
        lo = bisect.bisect_left(days, arrive_day + timedelta(days=args.min_nights))
        hi = bisect.bisect_right(days, arrive_day + timedelta(days=args.max_nights))

        for ret_day, ret_arrive_day, ret_price, ret_home, ret_link, ret_source, ret_observed, ret_dep in lst[lo:hi]:
            nights = (ret_day - arrive_day).days
            if ret_arrive_day > end:
                continue
            if args.return_days and ret_day.weekday() not in args.return_days:
                continue
            first_day, last_day = out_day, ret_arrive_day
            if any(first_day <= b_end and last_day >= b_start for b_start, b_end in blocked):
                continue
            if touches_weekday(first_day, last_day, args.blocked_weekdays):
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
                    "out_dep": dep, "ret_dep": ret_dep,
                    "out_link": link, "ret_link": ret_link,
                    "out_label": price_label(source, observed),
                    "ret_label": price_label(ret_source, ret_observed),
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


def plan_trips(conn, visited, budget, start, end, min_nights=2, max_nights=4, gap_days=3,
               blocked=(), max_flight_hours=12, max_trips=0, time_limit=30,
               depart_days=(), return_days=(), blocked_weekdays=()):
    """The maximizer's core: read fares, build round trips, choose the best set.

    Only READS the database (no API calls), so the website can use it too.
    Returns a dict: plan (list of trips, by date), spent, optimal (True if proven best),
    candidates, countries (with any round trip), defaulted (countries using the
    default daily cost), weekday_rules_block (True if trips exist but the weekday
    rules rule them all out).
    Weekdays are numbers, Monday = 0 (as date.weekday()); empty = any day.
    """
    settings = SimpleNamespace(budget=budget, start=start, end=end, min_nights=min_nights,
                               max_nights=max_nights, gap_days=gap_days, max_trips=max_trips,
                               time_limit=time_limit, depart_days=set(depart_days),
                               return_days=set(return_days), blocked_weekdays=set(blocked_weekdays))
    outbound, back = load_legs(conn, max_flight_hours * 60)
    daily_costs = load_daily_costs()
    candidates = build_candidates(outbound, back, settings, daily_costs, list(blocked), visited)
    countries = {c["country"] for c in candidates}
    result = {"plan": [], "spent": 0, "optimal": False, "candidates": len(candidates),
              "countries": len(countries), "defaulted": sorted(countries - set(daily_costs)),
              "weekday_rules_block": False}
    if not candidates and (depart_days or return_days or blocked_weekdays):
        # Would there be trips without the weekday rules? Then the rules are the reason.
        no_rules = SimpleNamespace(**{**vars(settings), "depart_days": set(),
                                      "return_days": set(), "blocked_weekdays": set()})
        result["weekday_rules_block"] = bool(
            build_candidates(outbound, back, no_rules, daily_costs, list(blocked), visited))
    if candidates:
        plan, status = optimize(candidates, settings)
        result.update(plan=plan, spent=sum(c["total"] for c in plan),
                      optimal=status == cp_model.OPTIMAL)
    return result


def parse_date(s):
    return date.fromisoformat(s)


def parse_weekdays(text):
    """'thu,fri,sat' -> {3, 4, 5}."""
    days = set()
    for name in text.split(","):
        name = name.strip().lower()[:3]
        if name not in WEEKDAYS:
            raise argparse.ArgumentTypeError(f"unknown weekday {name!r}, use mon,tue,...,sun")
        days.add(WEEKDAYS.index(name))
    return days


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
    p.add_argument("--depart-days", type=parse_weekdays, default=set(),
                   help="weekdays you can leave home, e.g. thu,fri,sat (default: any day)")
    p.add_argument("--return-days", type=parse_weekdays, default=set(),
                   help="weekdays you can fly home, e.g. sun,mon (default: any day)")
    p.add_argument("--blocked-weekdays", type=parse_weekdays, default=set(),
                   help="weekdays you can't be away, e.g. wed (default: none)")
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
    result = plan_trips(conn, visited_set(args.ignore_visited), args.budget, args.start, args.end,
                        args.min_nights, args.max_nights, args.gap_days, parse_blocked(args.blocked),
                        args.max_flight_hours, args.max_trips, args.time_limit,
                        args.depart_days, args.return_days, args.blocked_weekdays)
    conn.close()

    print(f"{result['candidates']} candidate trips covering {result['countries']} new countries")
    if result["defaulted"]:
        print(f"No row in costs.csv, so used the €{DEFAULT_DAILY_EUR}/day default for: "
              f"{', '.join(result['defaulted'])}")
    if result["weekday_rules_block"]:
        print("No trips fit your weekday rules. Allow more departure or return days.")
        return
    if not result["candidates"]:
        print("No round trips found. Check that fetch_data.py pulled return fares (fares INTO CPH/MMX).")
        return
    plan, spent = result["plan"], result["spent"]
    if not plan:
        print("No plan fits the budget and dates. Try a bigger budget or wider dates.")
        return

    label = "optimal" if result["optimal"] else "best found in time limit"
    print(f"\nPlan ({label}): {len(plan)} new countries, about €{spent:.0f} of €{args.budget:.0f}\n")
    conn = sqlite3.connect(DB_PATH)
    for c in plan:
        print(f"{c['first_day']:%a %d %b} -> {c['last_day']:%a %d %b}  {c['country']}  {c['city']}  "
              f"{c['nights']} nights  ~€{c['total']:.0f}  (flights €{c['out_price'] + c['ret_price']:.0f}"
              f" + stay ~€{c['stay_cost']:.0f})")
        print(f"    out  €{c['out_price']:>4.0f}  {c['home_out']} -> {c['city']}  {c['out_label']}")
        print(f"    back €{c['ret_price']:>4.0f}  {c['city']} -> {c['home_back']}  {c['ret_label']}")
        print(f"    Book: {booking_link(c['out_link'], c['home_out'], c['city'], c['out_dep'])}")
        print(f"          {booking_link(c['ret_link'], c['city'], c['home_back'], c['ret_dep'])}")
        watch_route(conn, c["home_out"], c["city"], "maximizer")
        watch_route(conn, c["city"], c["home_back"], "maximizer")
    conn.commit()
    conn.close()
    print(f"\nRemaining budget: about €{args.budget - spent:.0f}")
    print("Cached estimates can be days old, and live prices change too. Check before booking.")
    print("Stay costs are rough estimates from costs.csv: edit it to match how you travel.")


if __name__ == "__main__":
    main()
