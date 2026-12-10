"""
Country maximizer: pick the set of trips that adds the most new countries within your budget.

How it works
1. Build candidate trips, step by step:
     home -> A                       (flight)
     A -> B -> C                     (optional: flights or train/bus between new countries)
     last city -> home               (flight)
   A trip visits 1 to 3 new countries. Every country gets at least --min-country-nights,
   and the whole trip lasts --min-nights to --max-nights nights.
   Cost = all legs + nights x daily cost for each country (costs.csv).
   Train/bus legs come from ground_links.csv (hand-made estimates).
2. Choose trips with an integer program (OR-Tools CP-SAT):
     - each trip is a yes/no decision
     - total cost <= budget
     - trips can't overlap (plus a rest gap between them)
     - each country appears in at most one chosen trip, so it counts once
     - skip blocked dates (exams, other plans)
     - optional weekday rules: which days you leave home / fly home, and weekdays
       you never travel (e.g. a class every Wednesday)
   Objective: as many new countries as possible; among equal counts, the cheapest plan.

Keeping it fast
- Only the cheapest leg per route and day is used.
- Legs are looked up by date with bisect (sorted lists), never by scanning everything.
- Before adding a third country, only the cheapest few partial trips per city
  sequence are extended.
- At the end, only the cheapest few trips per country (or set of countries) are kept.

Examples
    python maximizer.py --budget 3000
    python maximizer.py --budget 1500 --start 2027-02-01 --end 2027-05-31 --min-nights 2 --max-nights 3
    python maximizer.py --budget 3000 --blocked 2027-03-15:2027-03-22 2027-05-20:2027-06-05
    python maximizer.py --budget 1500 --ignore-visited --no-fetch   # a typical user's plan
    python maximizer.py --budget 1500 --depart-days thu,fri,sat --return-days sun,mon
    python maximizer.py --budget 1500 --blocked-weekdays wed
    python maximizer.py --budget 1500 --countries-per-trip 1        # round trips only
"""

import argparse
import bisect
import csv
import os
import sqlite3
import time
from collections import defaultdict
from datetime import date, datetime, timedelta
from pathlib import Path
from types import SimpleNamespace

from ortools.sat.python import cp_model

from fetch_data import (CALENDAR_MARKET, DB_PATH, MONTHS, ORIGINS, booking_link, create_tables,
                        months_between, price_label, run_calls, watch_route)
from homes import DEFAULT_HOME, HOMES, get_home, not_ready_note
from visited import is_new, visited_set

DEFAULT_DAILY_EUR = 60       # used when a country isn't in costs.csv
SITE_PLAN_SECONDS = 6.5      # the website's deadline per plan: under 10 s with page rendering,
                             # even at 0.1 CPU core (check with slow_cpu_check.py)
CANDIDATES_PER_COUNTRY = 40  # single-country trips kept per country
MULTI_PER_SET = 3            # multi-country trips kept per set of countries
EXTEND_PER_ROUTE = 15        # partial trips per city sequence that may go on to another country
BUILD_SHARE = 0.6            # past this share of time_limit, stop adding 2nd/3rd countries
MIN_SOLVE_SECONDS = 0.3      # the solver always gets at least this (the greedy plan is the fallback)
GROUND_LABEL = "estimated train/bus price"
# Solver threads. The website sets SOLVER_WORKERS=1 (render.yaml): a small server has one
# (shared) core, and more threads there only fight each other and overrun the time limit.
SOLVER_WORKERS = int(os.environ.get("SOLVER_WORKERS", "8"))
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


def pick_cities(conn, max_countries, cities_per_country, visited, origins=ORIGINS):
    """The cheapest few cities in each new country we can reach from home.

    Returns a list of (city code, home airport it's cheapest from), for at most
    `max_countries` countries (cheapest countries first).
    """
    o = ",".join("?" * len(origins))
    rows = conn.execute(
        f"""SELECT f.destination, p.country_code, f.origin_airport, MIN(f.price) AS price
            FROM current_fares f JOIN places p ON p.code = f.destination
            WHERE f.origin_airport IN ({o}) AND f.departure_at >= date('now')
            GROUP BY f.destination, f.origin_airport
            ORDER BY price""",
        tuple(origins),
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
    home = get_home(args.home)
    cities = pick_cities(conn, args.max_countries, args.cities_per_country,
                         visited_set(args.ignore_visited, home.countries), home.airports)
    months = months_between(args.start, args.end)
    print(f"Calendars for {len(cities)} cities: {', '.join(c for c, _ in cities) or 'none'}")
    calls = []
    for month in months:
        for city, home in cities:
            calls.append(("calendar", home, city, month, CALENDAR_MARKET))
            calls.append(("calendar", city, home, month, CALENDAR_MARKET))
    run_calls(conn, calls, dry_run=args.dry_run, refresh=args.refresh)


def load_daily_costs(path=Path(__file__).with_name("costs.csv")):
    """{country: € per day} from costs.csv. A missing file means every country uses
    DEFAULT_DAILY_EUR (plan_trips reports them in 'defaulted'); a bad row is a clear error."""
    if not Path(path).exists():
        return {}
    costs = {}
    with open(path, newline="", encoding="utf-8") as f:
        for line, row in enumerate(csv.DictReader(f), start=2):
            try:
                costs[row["country_code"].strip()] = float(row["daily_eur"])
            except (KeyError, TypeError, ValueError, AttributeError):
                raise ValueError(f"{Path(path).name} line {line}: expected country_code,daily_eur "
                                 f"with a number, got {row}") from None
    return costs


def load_ground_links(path=Path(__file__).with_name("ground_links.csv")):
    """Train/bus links from ground_links.csv, both directions: {city: [(city, eur, hours, note)]}."""
    links = defaultdict(list)
    if not path.exists():
        return links
    with open(path, newline="", encoding="utf-8") as f:
        for row in csv.DictReader(f):
            a, b = row["from_city"].strip(), row["to_city"].strip()
            eur, hours, note = float(row["eur"]), float(row["hours"]), row.get("note", "").strip()
            links[a].append((b, eur, hours, note))
            links[b].append((a, eur, hours, note))
    return links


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


def home_codes(conn, origins=ORIGINS):
    """Home airports plus their city codes (MMX -> MMA), as fares may use either."""
    o = ",".join("?" * len(origins))
    cities = {r[0] for r in conn.execute(
        f"SELECT city_code FROM places WHERE code IN ({o}) AND city_code IS NOT NULL", tuple(origins))}
    return set(origins) | cities


def load_legs(conn, max_minutes, origins=ORIGINS):
    """All flights we can use, as three lists of dicts: out (home -> X), back (X -> home)
    and between (X -> Y, neither at home).

    Reads current_fares, so an ignav price replaces Aviasales prices for the same
    route and day. Skips flights that already departed, and legs longer than
    max_minutes door to door (connections included). A leg with unknown duration
    is kept only if it's a direct flight (the same rule as the stopover finder).
    """
    home = home_codes(conn, origins)
    rows = conn.execute(
        """SELECT f.origin, f.origin_airport, f.destination, f.destination_airport,
                  f.departure_at, f.duration, f.price, f.link, f.source, f.observed_at
           FROM current_fares f
           WHERE f.departure_at >= date('now')
             AND (f.duration <= ? OR (f.duration IS NULL AND f.transfers = 0))""",
        (max_minutes,),
    ).fetchall()
    out, back, between = [], [], []
    for o, o_air, d, d_air, dep, dur, price, link, source, observed in rows:
        from_home = o in home or o_air in home
        to_home = d in home or d_air in home
        if from_home and to_home:
            continue
        dep_day, arr_day = leg_dates(dep, dur)
        leg = {"kind": "flight", "from": o_air if from_home else o, "to": d_air if to_home else d,
               "dep": dep, "dep_day": dep_day, "arr_day": arr_day, "price": price, "link": link,
               "label": price_label(source, observed)}
        (out if from_home else back if to_home else between).append(leg)
    return out, back, between


def cheapest_by_day(legs, key):
    """Keep the cheapest leg per (key(leg), departure day)."""
    best = {}
    for leg in legs:
        k = (key(leg), leg["dep_day"])
        if k not in best or leg["price"] < best[k]["price"]:
            best[k] = leg
    return list(best.values())


def index_by_city(legs, city_key):
    """{city: legs sorted by departure day} plus the matching lists of days, for bisect."""
    idx = defaultdict(list)
    for leg in legs:
        idx[leg[city_key]].append(leg)
    days = {}
    for city, lst in idx.items():
        lst.sort(key=lambda l: l["dep_day"])
        days[city] = [l["dep_day"] for l in lst]
    return idx, days


def legs_between(idx, days, city, first, last):
    """Legs from `city` departing between `first` and `last` (dates, inclusive)."""
    lst = idx.get(city)
    if not lst:
        return []
    d = days[city]
    return lst[bisect.bisect_left(d, first):bisect.bisect_right(d, last)]


def build_candidates(out, back, between, ground, args, daily_costs, blocked, visited, country_of,
                     deadline=None):
    """All candidate trips, single- and multi-country.

    A partial trip ("state") is: legs so far, the cities visited, the day we arrived
    in the current city. From each state we can
      - fly home (closes the trip), or
      - move on to a new country by flight or train/bus (if under countries_per_trip).
    Nights in a city = days between arriving there and leaving it (land Fri, leave Sun = 2).
    Weekday rules (empty = any day): args.depart_days for the flight from home,
    args.return_days for the flight home, args.blocked_weekdays for every day of the trip.
    deadline (time.monotonic() value, optional): after it, stop adding 2nd/3rd countries.
    Partial trips are handled cheapest first, so a cut only drops the dearest ones.
    """
    start, end = args.start, args.end
    per_country, max_n, min_n = args.min_country_nights, args.max_nights, args.min_nights

    back_idx, back_days = index_by_city(cheapest_by_day(back, lambda l: l["from"]), "from")
    link_idx, link_days = index_by_city(cheapest_by_day(between, lambda l: (l["from"], l["to"])), "from")

    def daily(country):
        return daily_costs.get(country, DEFAULT_DAILY_EUR)

    def first_state(leg):
        country = country_of.get(leg["to"])
        # cost = legs so far + stays in the cities we've already left
        return {"legs": [leg], "cities": [(leg["to"], country, leg["arr_day"])],
                "route": (leg["to"],), "first_day": leg["dep_day"], "start_stay": leg["arr_day"],
                "cost": leg["price"]}

    def close(state, ret):
        """A finished trip: state + flight home `ret`."""
        legs = state["legs"] + [ret]
        cities = state["cities"]
        leave_days = [l["dep_day"] for l in legs[1:]]  # the day we leave each city
        stops = [(city, country, (leave - arrived).days)
                 for (city, country, arrived), leave in zip(cities, leave_days)]
        stays = sum(n * daily(c) for _, c, n in stops)
        flights = sum(l["price"] for l in legs if l["kind"] == "flight")
        ground_eur = sum(l["price"] for l in legs if l["kind"] == "ground")
        return {"legs": legs, "stops": [{"city": c, "country": k, "nights": n} for c, k, n in stops],
                "countries": [k for _, k, _ in stops], "first_day": state["first_day"],
                "last_day": ret["arr_day"], "nights": sum(n for _, _, n in stops),
                "flight_cost": flights, "ground_cost": ground_eur, "stay_cost": stays,
                "total": flights + ground_eur + stays}

    # Step 1: home -> A.
    frontier = []
    for leg in cheapest_by_day(out, lambda l: (l["from"], l["to"])):
        country = country_of.get(leg["to"])
        if not country or not is_new(country, visited) or leg["dep_day"] < start:
            continue
        if args.depart_days and leg["dep_day"].weekday() not in args.depart_days:
            continue
        frontier.append(first_state(leg))

    trips = {}  # (city sequence, first day, last day) -> cheapest trip
    for depth in range(1, args.countries_per_trip + 1):
        # Every partial trip may fly home. Going on to another country is allowed only for
        # the cheapest few per city sequence ((A) or (A, B)), which keeps the search small:
        # only the cheapest few multi-country trips per set of countries are kept anyway.
        if depth > 1 and deadline is not None and time.monotonic() > deadline:
            break  # out of time before this round even starts (slow server)
        frontier.sort(key=lambda st: st["cost"])
        may_extend = set()
        if depth < args.countries_per_trip:  # the last round only flies home: no need to rank
            by_route = defaultdict(list)
            for i, st in enumerate(frontier):
                by_route[st["route"]].append(i)
            may_extend = {i for ids in by_route.values()
                          for i in sorted(ids, key=lambda i: frontier[i]["cost"])[:EXTEND_PER_ROUTE]}
        next_frontier = []
        for i, s in enumerate(frontier):
            if depth > 1 and deadline is not None and i % 100 == 0 and time.monotonic() > deadline:
                break  # out of time (slow server): keep what we have
            city, country, arrived = s["cities"][-1]
            # Close: fly home after per_country.. nights here, total within min_n..max_n.
            first = max(arrived + timedelta(days=per_country), s["start_stay"] + timedelta(days=min_n))
            last = s["start_stay"] + timedelta(days=max_n)
            for ret in legs_between(back_idx, back_days, city, first, last):
                if ret["arr_day"] > end:
                    continue
                if args.return_days and ret["dep_day"].weekday() not in args.return_days:
                    continue
                if any(s["first_day"] <= b_end and ret["arr_day"] >= b_start for b_start, b_end in blocked):
                    continue
                if touches_weekday(s["first_day"], ret["arr_day"], args.blocked_weekdays):
                    continue
                # Price it first; build the full trip only for the cheapest per key (below).
                total = s["cost"] + ret["price"] + (ret["dep_day"] - arrived).days * daily(country)
                key = (s["route"], s["first_day"], ret["arr_day"])
                if key not in trips or total < trips[key][0]:
                    trips[key] = (total, s, ret)
            if depth == args.countries_per_trip or i not in may_extend:
                continue
            # Extend: on to a new country, leaving room for per_country nights there too.
            first = arrived + timedelta(days=per_country)
            last = s["start_stay"] + timedelta(days=max_n - per_country)
            if first > last:
                continue
            seen = {c for _, c, _ in s["cities"]}
            moves = list(legs_between(link_idx, link_days, city, first, last))
            for to, eur, hours, note in ground.get(city, []):
                day = first
                while day <= last:
                    moves.append({"kind": "ground", "from": city, "to": to, "dep": day.isoformat(),
                                  "dep_day": day, "arr_day": day, "price": eur, "link": None,
                                  "label": GROUND_LABEL, "hours": hours, "note": note})
                    day += timedelta(days=1)
            for move in moves:
                to_country = country_of.get(move["to"])
                if not to_country or to_country in seen or not is_new(to_country, visited):
                    continue
                nights_here = (move["dep_day"] - arrived).days
                state = {"legs": s["legs"] + [move],
                         "cities": s["cities"] + [(move["to"], to_country, move["arr_day"])],
                         "route": s["route"] + (move["to"],),
                         "first_day": s["first_day"], "start_stay": s["start_stay"],
                         "cost": s["cost"] + move["price"] + nights_here * daily(country)}
                next_frontier.append(state)
        frontier = next_frontier

    # trips holds (total, partial trip, flight home); full details are built at the end.
    def countries_of(item):
        return [c for _, c, _ in item[1]["cities"]]

    # A multi-country trip only helps if it's cheaper than flying to the same countries
    # on separate round trips. (Countries without a round trip always count as worth it.)
    cheapest_single = {}
    for item in trips.values():
        if len(item[1]["route"]) == 1:
            c = countries_of(item)[0]
            cheapest_single[c] = min(cheapest_single.get(c, item[0]), item[0])

    def worth_it(item):
        countries = countries_of(item)
        return len(countries) == 1 or item[0] < sum(cheapest_single.get(c, float("inf"))
                                                     for c in countries)

    # Keep the cheapest few per country (single) or per set of countries (multi).
    groups = defaultdict(list)
    for item in trips.values():
        if worth_it(item):
            groups[frozenset(countries_of(item))].append(item)
    candidates = []
    for key, group in groups.items():
        group.sort(key=lambda item: item[0])
        keep = CANDIDATES_PER_COUNTRY if len(key) == 1 else MULTI_PER_SET
        candidates.extend(close(state, ret) for _, state, ret in group[:keep])
    return candidates


def greedy_plan(candidates, args, start=()):
    """A quick plan without the solver: take trips cheapest-per-new-country first, skipping
    any that would go over budget, overlap a chosen trip (plus rest gap) or repeat a country.
    Not always the best, but instant, so there's always a plan even on a slow server.
    start: trips already chosen (kept, and the rest is added around them)."""
    plan = list(start)
    spent = sum(c["total"] for c in plan)
    used = {k for c in plan for k in c["countries"]}
    busy = [(c["first_day"], c["last_day"]) for c in plan]
    gap = timedelta(days=args.gap_days)
    for c in sorted(candidates, key=lambda c: c["total"] / len(c["countries"])):
        if spent + c["total"] > args.budget or used & set(c["countries"]):
            continue
        if args.max_trips and len(plan) >= args.max_trips:
            break
        if any(c["first_day"] <= b_last + gap and b_first <= c["last_day"] + gap for b_first, b_last in busy):
            continue
        plan.append(c)
        spent += c["total"]
        used |= set(c["countries"])
        busy.append((c["first_day"], c["last_day"]))
    return sorted(plan, key=lambda c: c["first_day"])


def budget_curve(candidates, args, plan, budgets):
    """'What does more budget buy?': [(budget, new countries, spent)] for other budgets, from
    the trips already built (instant, no solver), so the website can show it on a slow server.

    A bigger budget keeps the plan and adds trips with the extra money; a smaller one drops
    the plan's worst-value trips until it fits, then fills the gap. These are quick estimates
    (a full re-plan can find more), made consistent: more money never shows fewer countries.
    """
    points = []
    for b in sorted(set(budgets)):
        start = sorted(plan, key=lambda c: c["total"] / len(c["countries"]))
        while start and sum(c["total"] for c in start) > b:
            start.pop()  # the worst value per country is last
        at_b = SimpleNamespace(**{**vars(args), "budget": b})
        trips = better(greedy_plan(candidates, at_b, start), greedy_plan(candidates, at_b))
        points.append([b, count_countries(trips), sum(c["total"] for c in trips)])
    best = 0
    for point in points:  # what fits a smaller budget also fits a bigger one
        best = max(best, point[1])
        point[1] = best
    return [tuple(p) for p in points]


def better(plan_a, plan_b):
    """The plan with more countries; if equal, the cheaper one."""
    key = lambda p: (count_countries(p), -sum(c["total"] for c in p))
    return plan_a if key(plan_a) >= key(plan_b) else plan_b


def optimize(candidates, args, hint=()):
    """Choose trips with CP-SAT. Returns (chosen candidates, solver status).

    hint: candidates of a known good plan; the solver starts from there.
    """
    model = cp_model.CpModel()
    chosen = [model.new_bool_var(f"trip_{i}") for i in range(len(candidates))]

    # No overlaps: each trip occupies [first day, last day + rest gap).
    intervals = []
    for i, c in enumerate(candidates):
        start = (c["first_day"] - args.start).days
        length = (c["last_day"] - c["first_day"]).days + 1 + args.gap_days
        intervals.append(model.new_optional_fixed_size_interval_var(start, length, chosen[i], f"iv_{i}"))
    model.add_no_overlap(intervals)

    # Each country in at most one chosen trip, so every country counts once.
    by_country = defaultdict(list)
    for i, c in enumerate(candidates):
        for country in c["countries"]:
            by_country[country].append(chosen[i])
    for trips in by_country.values():
        model.add(sum(trips) <= 1)

    # Budget and trip count. CP-SAT needs integers, so round costs up to whole euros.
    costs = [int(-(-c["total"] // 1)) for c in candidates]
    model.add(sum(cost * x for cost, x in zip(costs, chosen)) <= int(args.budget))
    if args.max_trips:
        model.add(sum(chosen) <= args.max_trips)

    # Maximize countries first (big weight), then prefer the cheaper plan.
    big = int(args.budget) + 1
    model.maximize(sum(big * len(c["countries"]) * x for c, x in zip(candidates, chosen))
                   - sum(cost * x for cost, x in zip(costs, chosen)))

    hinted = {id(c) for c in hint}
    for c, x in zip(candidates, chosen):
        model.add_hint(x, id(c) in hinted)

    solver = cp_model.CpSolver()
    limit = args.time_limit
    deadline = getattr(args, "deadline", None)  # building the model above takes time too
    if deadline is not None:
        limit = max(MIN_SOLVE_SECONDS, min(limit, deadline - time.monotonic()))
    solver.parameters.max_time_in_seconds = limit
    solver.parameters.num_workers = SOLVER_WORKERS
    status = solver.solve(model)
    if status not in (cp_model.OPTIMAL, cp_model.FEASIBLE):
        return [], status
    picked = [c for i, c in enumerate(candidates) if solver.value(chosen[i])]
    return sorted(picked, key=lambda c: c["first_day"]), status


def count_countries(plan):
    return sum(len(c["countries"]) for c in plan)


def last_day_of(month):
    """'2027-05' -> date(2027, 5, 31)."""
    y, m = map(int, month.split("-"))
    first_of_next = date(y + 1, 1, 1) if m == 12 else date(y, m + 1, 1)
    return first_of_next - timedelta(days=1)


def plan_trips(conn, visited, budget, start, end, min_nights=2, max_nights=8, gap_days=3,
               blocked=(), max_flight_hours=12, max_trips=0, time_limit=30,
               depart_days=(), return_days=(), blocked_weekdays=(),
               countries_per_trip=3, min_country_nights=1, origins=ORIGINS, legs=None,
               curve_budgets=()):
    """The maximizer's core: read fares, build trips, choose the best set.

    Only READS the database (no API calls), so the website can use it too.
    Returns a dict: plan (list of trips, by date), spent, optimal (True if proven best),
    candidates, multi (how many candidates visit 2+ countries), countries (with any
    trip), defaulted (countries using the default daily cost), weekday_rules_block
    (True if trips exist but the weekday rules rule them all out).
    Weekdays are numbers, Monday = 0 (as date.weekday()); empty = any day.
    time_limit: seconds for the WHOLE call (reading, building and solving), so the
    website answers in time even on a slow server; the solver gets what's left.
    legs: (out, back, between) from load_legs(conn, max_flight_hours * 60, origins), if the
    caller keeps them between requests (the website does); None = read them now.
    curve_budgets: other budgets for result["curve"] (see budget_curve); the plan's own
    budget is always included.
    """
    started = time.monotonic()
    settings = SimpleNamespace(budget=budget, start=start, end=end, min_nights=min_nights,
                               max_nights=max_nights, gap_days=gap_days, max_trips=max_trips,
                               time_limit=time_limit, depart_days=set(depart_days),
                               return_days=set(return_days), blocked_weekdays=set(blocked_weekdays),
                               countries_per_trip=countries_per_trip,
                               min_country_nights=min_country_nights)
    out, back, between = legs or load_legs(conn, max_flight_hours * 60, origins)
    ground = load_ground_links()
    country_of = dict(conn.execute("SELECT code, country_code FROM places"))

    # Only legs to and from new countries can be part of a trip: dropping the rest first
    # (e.g. Stockholm's fares for a Copenhagen plan) makes building trips faster.
    def new_city(code):
        return is_new(country_of.get(code), visited)

    out = [leg for leg in out if new_city(leg["to"])]
    back = [leg for leg in back if new_city(leg["from"])]
    between = [leg for leg in between if new_city(leg["from"]) and new_city(leg["to"])]
    daily_costs = load_daily_costs()

    def build(s):
        return build_candidates(out, back, between, ground, s, daily_costs, list(blocked), visited,
                                country_of, deadline=started + BUILD_SHARE * time_limit)

    candidates = build(settings)
    countries = {k for c in candidates for k in c["countries"]}
    result = {"plan": [], "spent": 0, "optimal": False, "candidates": len(candidates),
              "multi": sum(len(c["countries"]) > 1 for c in candidates),  # counted after pruning
              "countries": len(countries), "defaulted": sorted(countries - set(daily_costs)),
              "weekday_rules_block": False}
    if not candidates and (depart_days or return_days or blocked_weekdays):
        # Would there be trips without the weekday rules? Then the rules are the reason.
        no_rules = SimpleNamespace(**{**vars(settings), "depart_days": set(),
                                      "return_days": set(), "blocked_weekdays": set()})
        result["weekday_rules_block"] = bool(build(no_rules))
    if candidates:
        # First the round trips only (small and fast), then everything, starting from
        # that plan, so multi-country trips can only make the plan better.
        # A quick greedy plan first: the solver starts from it and can only do better,
        # and if the solver runs out of time (slow server) we still have a plan.
        quick = greedy_plan(candidates, settings)
        left = max(0.5, time_limit - (time.monotonic() - started))
        plan, status = optimize(candidates, SimpleNamespace(**{**vars(settings), "time_limit": left,
                                                               "deadline": started + time_limit}),
                                quick)
        if better(quick, plan) is quick and quick != plan:
            plan, status = quick, cp_model.FEASIBLE
        # For "why this trip": each country's cheapest round trip on its own (None if none).
        alone = {}
        for c in candidates:
            if len(c["countries"]) == 1:
                k = c["countries"][0]
                alone[k] = min(alone.get(k, c["total"]), c["total"])
        for trip in plan:
            trip["alone"] = {k: alone.get(k) for k in trip["countries"]}
        result.update(plan=plan, spent=sum(c["total"] for c in plan),
                      optimal=status == cp_model.OPTIMAL)
        if curve_budgets:
            curve = budget_curve(candidates, settings, plan, [b for b in curve_budgets if b != budget])
            n = count_countries(plan)
            # Never show a smaller budget beating the plan on screen (possible if the solver
            # ran out of time on a slow server): the chart must agree with the plan.
            curve = [(b, min(k, n) if b < budget else max(k, n), cost) for b, k, cost in curve]
            result["curve"] = sorted(curve + [(budget, n, result["spent"])])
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
    p.add_argument("--min-nights", type=int, default=2, help="shortest trip, in nights")
    p.add_argument("--max-nights", type=int, default=8, help="longest trip, in nights")
    p.add_argument("--min-country-nights", type=int, default=1,
                   help="nights in each country of a multi-country trip, at least")
    p.add_argument("--countries-per-trip", type=int, default=3, choices=(1, 2, 3),
                   help="1 = round trips only")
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
    p.add_argument("--ignore-visited", action="store_true",
                   help="treat only the home countries as visited")
    p.add_argument("--home", default=DEFAULT_HOME, help=f"home airports, one of {', '.join(HOMES)}")
    p.add_argument("--max-countries", type=int, default=15, help="countries to fetch calendars for")
    p.add_argument("--cities-per-country", type=int, default=2)
    p.add_argument("--no-fetch", action="store_true", help="use data already in data.db")
    p.add_argument("--dry-run", action="store_true", help="print planned API calls, make none")
    p.add_argument("--refresh", action="store_true", help="don't skip recently fetched routes")
    p.add_argument("--ics", metavar="FILE", help="also save the plan as a calendar file (.ics)")
    args = p.parse_args()
    try:
        home = get_home(args.home)
    except ValueError as e:
        p.error(str(e))
    if not_ready_note(home):
        print(not_ready_note(home))

    conn = sqlite3.connect(DB_PATH)
    create_tables(conn)
    if not args.no_fetch:
        fetch_round_trip_calendars(conn, args)
        if args.dry_run:
            conn.close()
            return
    result = plan_trips(conn, visited_set(args.ignore_visited, home.countries), args.budget, args.start, args.end,
                        args.min_nights, args.max_nights, args.gap_days, parse_blocked(args.blocked),
                        args.max_flight_hours, args.max_trips, args.time_limit,
                        args.depart_days, args.return_days, args.blocked_weekdays,
                        args.countries_per_trip, args.min_country_nights, home.airports)
    conn.close()

    print(f"{result['candidates']} candidate trips ({result['multi']} multi-country) "
          f"covering {result['countries']} new countries")
    if result["defaulted"]:
        print(f"No row in costs.csv, so used the €{DEFAULT_DAILY_EUR}/day default for: "
              f"{', '.join(result['defaulted'])}")
    if result["weekday_rules_block"]:
        print("No trips fit your weekday rules. Allow more departure or return days.")
        return
    if not result["candidates"]:
        print(f"No round trips found from {home.name}. Check that fetch_data.py --home {home.key} "
              f"pulled fares out of and back into {'/'.join(home.airports)}.")
        return
    plan, spent = result["plan"], result["spent"]
    if not plan:
        print("No plan fits the budget and dates. Try a bigger budget or wider dates.")
        return

    label = "optimal" if result["optimal"] else "best found in time limit"
    countries = sum(len(c["countries"]) for c in plan)
    print(f"\nPlan ({label}): {countries} new countries in {len(plan)} trips, "
          f"about €{spent:.0f} of €{args.budget:.0f}\n")
    conn = sqlite3.connect(DB_PATH)
    for c in plan:
        where = " + ".join(f"{s['country']} {s['city']} ({s['nights']}n)" for s in c["stops"])
        print(f"{c['first_day']:%a %d %b} -> {c['last_day']:%a %d %b}  {where}  ~€{c['total']:.0f}  "
              f"(flights €{c['flight_cost']:.0f}"
              + (f" + train/bus ~€{c['ground_cost']:.0f}" if c["ground_cost"] else "")
              + f" + stay ~€{c['stay_cost']:.0f})")
        for leg in c["legs"]:
            if leg["kind"] == "ground":
                print(f"    €{leg['price']:>4.0f}  {leg['from']} -> {leg['to']}  {leg['dep_day']:%a %d %b}  "
                      f"train/bus ~{leg['hours']:g} h, {leg['label']}. {leg['note']}")
            else:
                print(f"    €{leg['price']:>4.0f}  {leg['from']} -> {leg['to']}  {leg['dep_day']:%a %d %b}  "
                      f"{leg['label']}")
                print(f"           {booking_link(leg['link'], leg['from'], leg['to'], leg['dep'])}")
                watch_route(conn, leg["from"], leg["to"], "maximizer")
        if len(c["legs"]) > 2:
            print("    Separate tickets: if one flight is late, the next airline owes you nothing.")
    if args.ics:
        from site_ics import plan_to_ics
        names = dict(conn.execute("SELECT code, name FROM places"))
        country_names = dict(conn.execute("SELECT code, name FROM countries"))
        with open(args.ics, "w", encoding="utf-8", newline="") as f:
            f.write(plan_to_ics(plan, lambda c: names.get(c, c), lambda c: country_names.get(c, c),
                                booking_link, "Separate tickets: if one flight is late, the next "
                                              "airline owes you nothing."))
        print(f"Saved the plan to {args.ics} (one calendar event per trip).")
    conn.commit()
    conn.close()
    print(f"\nRemaining budget: about €{args.budget - spent:.0f}")
    print("Cached estimates can be days old, and live prices change too. Check before booking.")
    print("Stay costs are rough estimates from costs.csv: edit it to match how you travel.")
    print("Train/bus prices are rough estimates from ground_links.csv.")


if __name__ == "__main__":
    main()
