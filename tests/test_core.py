"""
Tests for the core logic, on a small made-up dataset (no API calls, no data.db).

Fake cities AAA, BBB, CCC are in fake countries XA, XB, XC, so the real costs.csv
(default €60/day) and ground_links.csv (real city codes) don't interfere.
Run: python -m pytest
"""

import sqlite3
from datetime import date, timedelta
from types import SimpleNamespace

import pytest

import maximizer as m
from fetch_data import price_label
from visited import AVOID, is_new

DAILY = m.DEFAULT_DAILY_EUR  # fake countries use the default daily cost
VISITED = {"DK", "SE"}

# A Monday about a month ahead, so the dates are in the future and weekdays are known.
MON = date.today() + timedelta(days=30)
MON += timedelta(days=(7 - MON.weekday()) % 7)


def day(n):
    """The date n days after MON (MON is a Monday: day(4) is a Friday)."""
    return MON + timedelta(days=n)


def leg(frm, to, dep_day, price, arr_day=None, kind="flight"):
    """A leg in the format build_candidates expects."""
    return {"kind": kind, "from": frm, "to": to, "dep": dep_day.isoformat(), "dep_day": dep_day,
            "arr_day": arr_day or dep_day, "price": price, "link": None, "label": "cached estimate"}


def settings(**changes):
    s = dict(budget=1000, start=MON - timedelta(days=1), end=MON + timedelta(days=60),
             min_nights=2, max_nights=8, gap_days=0, max_trips=0, time_limit=5,
             depart_days=set(), return_days=set(), blocked_weekdays=set(),
             countries_per_trip=1, min_country_nights=1)
    s.update(changes)
    return SimpleNamespace(**s)


COUNTRY_OF = {"AAA": "XA", "BBB": "XB", "CCC": "XC", "RRR": "RU", "CPH": "DK", "MMX": "SE"}


def build(out, back, between=(), ground=None, blocked=(), **changes):
    return m.build_candidates(out, back, list(between), ground or {}, settings(**changes), {},
                              list(blocked), VISITED, COUNTRY_OF)


# ---------- Dates and nights ----------

def test_leg_dates_with_time_and_date_only():
    # Leaves 23:30, 2 hours: lands the next day.
    assert m.leg_dates("2027-01-25T23:30:00+01:00", 120) == (date(2027, 1, 25), date(2027, 1, 26))
    # ignav calendar prices have only a date: direct flight, same day.
    assert m.leg_dates("2027-01-25", None) == (date(2027, 1, 25), date(2027, 1, 25))


def test_nights_counted_from_arrival():
    # Leave Mon, land Tue (overnight flight), fly home Thu: 2 nights, not 3.
    trips = build([leg("CPH", "AAA", day(0), 30, arr_day=day(1))], [leg("AAA", "CPH", day(3), 30)])
    assert len(trips) == 1
    assert trips[0]["nights"] == 2
    assert trips[0]["stay_cost"] == 2 * DAILY
    assert trips[0]["total"] == 60 + 2 * DAILY


def test_min_and_max_nights():
    out = [leg("CPH", "AAA", day(0), 30)]
    back = [leg("AAA", "CPH", day(n), 30) for n in (1, 2, 4, 9)]
    nights = sorted(t["nights"] for t in build(out, back, min_nights=2, max_nights=8))
    assert nights == [2, 4]  # 1 night is too short, 9 too long


# ---------- Weekday rules and blocked dates ----------

def test_parse_weekdays():
    assert m.parse_weekdays("thu,fri,sat") == {3, 4, 5}
    assert m.parse_weekdays("Sunday, mon") == {6, 0}


def test_touches_weekday():
    assert not m.touches_weekday(day(0), day(1), {2})   # Mon-Tue avoids Wednesday
    assert m.touches_weekday(day(0), day(2), {2})       # Mon-Wed includes it
    assert m.touches_weekday(day(0), day(6), {6})       # a whole week includes everything
    assert not m.touches_weekday(day(0), day(6), set())


def test_depart_and_return_days():
    out = [leg("CPH", "AAA", day(n), 30) for n in range(7)]       # every day of a week
    back = [leg("AAA", "CPH", day(n), 30) for n in range(2, 14)]
    trips = build(out, back, depart_days={3, 4, 5}, return_days={6, 0})
    assert trips
    for t in trips:
        assert t["first_day"].weekday() in {3, 4, 5}               # Thu/Fri/Sat out
        assert t["legs"][-1]["dep_day"].weekday() in {6, 0}       # Sun/Mon home


def test_blocked_weekdays_cover_the_whole_trip():
    out = [leg("CPH", "AAA", day(n), 30) for n in range(7)]
    back = [leg("AAA", "CPH", day(n), 30) for n in range(2, 14)]
    for t in build(out, back, blocked_weekdays={2}):              # never on a Wednesday
        assert not m.touches_weekday(t["first_day"], t["last_day"], {2})


def test_blocked_date_ranges():
    out = [leg("CPH", "AAA", day(0), 30), leg("CPH", "AAA", day(10), 30)]
    back = [leg("AAA", "CPH", day(3), 30), leg("AAA", "CPH", day(13), 30)]
    trips = build(out, back, blocked=[(day(2), day(2))])
    assert [t["first_day"] for t in trips] == [day(10)]


def test_weekday_rules_reported_when_they_block_everything():
    conn = fixture_db([("CPH", "AAA", day(0), 30), ("AAA", "CPH", day(3), 30)])
    r = m.plan_trips(conn, VISITED, 500, MON, MON + timedelta(days=30), depart_days={5},
                     return_days={5}, countries_per_trip=1, time_limit=5)
    assert r["candidates"] == 0 and r["weekday_rules_block"]


# ---------- Flight-hour limit (load_legs) ----------

def fixture_db(fares):
    """In-memory database with places and current_fares.
    fares: (origin, destination, day, price[, duration minutes, transfers])."""
    conn = sqlite3.connect(":memory:")
    conn.execute("CREATE TABLE places (code TEXT, name TEXT, country_code TEXT, kind TEXT, "
                 "city_code TEXT, lat REAL, lon REAL)")
    conn.executemany("INSERT INTO places VALUES (?, ?, ?, 'city', ?, 0, 0)",
                     [(c, c, k, c) for c, k in COUNTRY_OF.items()])
    conn.execute("""CREATE TABLE current_fares (origin TEXT, origin_airport TEXT, destination TEXT,
                    destination_airport TEXT, departure_at TEXT, price REAL, currency TEXT,
                    airline TEXT, flight_number TEXT, transfers INTEGER, duration INTEGER,
                    link TEXT, fetched_at TEXT, source TEXT, observed_at TEXT)""")
    for o, d, dep, price, *extra in fares:
        duration = extra[0] if extra else None
        transfers = extra[1] if len(extra) > 1 else 0
        conn.execute("INSERT INTO current_fares VALUES (?, ?, ?, ?, ?, ?, 'eur', '', '', ?, ?, '', '', "
                     "'aviasales', NULL)", (o, o, d, d, dep.isoformat(), price, transfers, duration))
    return conn


def test_flight_hour_limit():
    conn = fixture_db([
        ("CPH", "AAA", day(0), 30, 120, 0),    # 2 h: kept
        ("CPH", "BBB", day(0), 30, 900, 1),    # 15 h with a connection: too long
        ("CPH", "CCC", day(0), 30, None, 0),   # unknown duration, direct: kept
        ("AAA", "CPH", day(3), 30, None, 1),   # unknown duration with a connection: dropped
        ("AAA", "BBB", day(1), 20, 90, 0),     # city to city: goes in "between"
    ])
    out, back, between = m.load_legs(conn, 12 * 60)
    assert sorted(l["to"] for l in out) == ["AAA", "CCC"]
    assert back == []
    assert [(l["from"], l["to"]) for l in between] == [("AAA", "BBB")]


# ---------- New countries ----------

def test_is_new_and_avoid():
    assert is_new("FR", VISITED)
    assert not is_new("DK", VISITED)
    assert not is_new(None, VISITED)
    assert "RU" in AVOID and not is_new("RU", set())


def test_avoided_countries_never_suggested():
    out = [leg("CPH", "RRR", day(0), 5)]
    back = [leg("RRR", "CPH", day(3), 5)]
    assert build(out, back) == []


def test_price_labels():
    assert price_label("aviasales") == "cached estimate"
    assert price_label("ignav", "2027-01-05T13:30:00Z").startswith("live price, checked 14:30")


# ---------- Multi-country trips ----------

def test_multi_country_trip_with_flight_and_ground_leg():
    out = [leg("CPH", "AAA", day(0), 30)]
    between = [leg("AAA", "BBB", day(1), 10)]
    back = [leg("CCC", "CPH", day(3), 30)]
    ground = {"BBB": [("CCC", 15, 3, "bus")]}
    trips = build(out, back, between, ground, countries_per_trip=3)
    assert len(trips) == 1
    t = trips[0]
    assert t["countries"] == ["XA", "XB", "XC"]
    assert [s["nights"] for s in t["stops"]] == [1, 1, 1]
    assert t["legs"][2]["kind"] == "ground" and t["ground_cost"] == 15
    assert t["total"] == 30 + 10 + 15 + 30 + 3 * DAILY


def test_min_nights_per_country():
    out = [leg("CPH", "AAA", day(0), 30)]
    between = [leg("AAA", "BBB", day(1), 10)]   # only 1 night in AAA
    back = [leg("BBB", "CPH", day(3), 30)]
    assert build(out, back, between, countries_per_trip=2, min_country_nights=1)
    assert not build(out, back, between, countries_per_trip=2, min_country_nights=2)


def test_multi_country_dropped_if_separate_trips_are_cheaper():
    out = [leg("CPH", "AAA", day(0), 10), leg("CPH", "BBB", day(20), 10)]
    back = [leg("AAA", "CPH", day(2), 10), leg("BBB", "CPH", day(22), 10),
            leg("BBB", "CPH", day(4), 10)]
    between = [leg("AAA", "BBB", day(2), 500)]   # far more than two cheap round trips
    trips = build(out, back, between, countries_per_trip=2)
    assert all(len(t["countries"]) == 1 for t in trips)


def test_each_country_counts_once():
    def cand(countries, first, cost):
        return {"countries": countries, "first_day": day(first), "last_day": day(first + 2),
                "total": cost}
    candidates = [cand(["XA", "XB"], 0, 100), cand(["XA"], 10, 10), cand(["XB"], 20, 10),
                  cand(["XC"], 30, 10)]
    plan, _ = m.optimize(candidates, settings(budget=1000))
    chosen = [c["countries"] for c in plan]
    # XA and XB each appear once; the cheaper separate trips win over the 2-country one.
    assert sorted(k for c in chosen for k in c) == ["XA", "XB", "XC"]
    assert ["XA", "XB"] not in chosen


def test_optimizer_on_small_dataset():
    # The budget fits the 2-country trip plus one round trip (= 3 countries),
    # but not two round trips.
    fares = [
        ("CPH", "AAA", day(0), 40), ("AAA", "CPH", day(2), 40),     # XA alone: 80 + 2 nights
        ("CPH", "BBB", day(10), 40), ("BBB", "CPH", day(12), 40),   # XB alone
        ("CPH", "CCC", day(20), 40), ("CCC", "CPH", day(22), 40),   # XC alone
        ("CPH", "AAA", day(30), 20), ("AAA", "BBB", day(31), 10),   # XA + XB together
        ("BBB", "CPH", day(32), 20),
    ]
    conn = fixture_db(fares)
    end = MON + timedelta(days=50)
    one_each = 80 + 2 * DAILY
    together = 50 + 2 * DAILY
    budget = one_each + together
    r = m.plan_trips(conn, VISITED, budget, MON, end, gap_days=0, time_limit=5)
    assert r["optimal"]
    assert sorted(k for t in r["plan"] for k in t["countries"]) == ["XA", "XB", "XC"]
    assert r["spent"] == pytest.approx(budget)
    # Round trips only: the same budget buys just 1 country.
    r1 = m.plan_trips(conn, VISITED, budget, MON, end, gap_days=0, time_limit=5, countries_per_trip=1)
    assert sum(len(t["countries"]) for t in r1["plan"]) == 1


def test_greedy_plan_respects_budget_overlap_and_countries():
    def cand(countries, first, last, cost):
        return {"countries": countries, "first_day": day(first), "last_day": day(last), "total": cost}
    candidates = [
        cand(["XA"], 0, 3, 50),            # €50 per country
        cand(["XB"], 2, 5, 40),            # €40 per country: taken first
        cand(["XA", "XC"], 10, 13, 90),    # €45 per country: taken second
        cand(["XC"], 20, 22, 70),          # repeats XC: skipped
        cand(["XD"], 30, 32, 500),         # over budget: skipped
        cand(["XE"], 3, 4, 10),            # cheapest; overlaps XB (days 2-5)
    ]
    plan = m.greedy_plan(candidates, settings(budget=200, gap_days=0))
    # XE is taken first (cheapest), so XB (overlapping) is skipped; then XA+XC.
    assert [c["countries"] for c in plan] == [["XE"], ["XA", "XC"]]
    assert sum(c["total"] for c in plan) <= 200


def test_build_deadline_keeps_round_trips_only():
    """On a slow server the builder stops adding countries when time is up."""
    out = [leg("CPH", "AAA", day(0), 30)]
    between = [leg("AAA", "BBB", day(1), 10)]
    back = [leg("AAA", "CPH", day(3), 30), leg("BBB", "CPH", day(3), 30)]
    full = m.build_candidates(out, back, between, {}, settings(countries_per_trip=2), {}, [],
                              VISITED, COUNTRY_OF)
    cut = m.build_candidates(out, back, between, {}, settings(countries_per_trip=2), {}, [],
                             VISITED, COUNTRY_OF, deadline=0)  # already past
    assert {tuple(t["countries"]) for t in full} == {("XA",), ("XA", "XB")}
    assert {tuple(t["countries"]) for t in cut} == {("XA",)}


def test_plan_with_preloaded_legs_matches():
    conn = fixture_db([("CPH", "AAA", day(0), 30), ("AAA", "CPH", day(3), 30)])
    legs = m.load_legs(conn, 12 * 60)
    a = m.plan_trips(conn, VISITED, 500, MON - timedelta(days=1), MON + timedelta(days=30),
                     countries_per_trip=1, time_limit=5)
    b = m.plan_trips(conn, VISITED, 500, MON - timedelta(days=1), MON + timedelta(days=30),
                     countries_per_trip=1, time_limit=5, legs=legs)
    assert [t["countries"] for t in a["plan"]] == [t["countries"] for t in b["plan"]] == [["XA"]]


def test_budget_curve_is_consistent():
    def cand(countries, first, last, cost):
        return {"countries": countries, "first_day": day(first), "last_day": day(last), "total": cost}
    candidates = [cand(["XA"], 0, 2, 100), cand(["XB"], 5, 7, 150), cand(["XC"], 10, 12, 200),
                  cand(["XD"], 15, 17, 400)]
    plan = m.greedy_plan(candidates, settings(budget=300))           # XA + XB
    curve = m.budget_curve(candidates, settings(budget=300), plan, [100, 450, 900])
    assert [(b, n) for b, n, _ in curve] == [(100, 1), (450, 3), (900, 4)]
    assert all(spent <= b for b, _, spent in curve)


def test_greedy_plan_keeps_the_start_trips():
    def cand(countries, first, cost):
        return {"countries": countries, "first_day": day(first), "last_day": day(first + 2), "total": cost}
    start = [cand(["XD"], 0, 90)]
    plan = m.greedy_plan([cand(["XA"], 0, 10), cand(["XB"], 10, 20)], settings(budget=200), start)
    assert [c["countries"] for c in plan] == [["XD"], ["XB"]]   # XA overlaps the start trip


def test_solver_respects_an_overall_deadline_but_still_solves():
    """optimize() gets the plan's deadline: building the model counts against it, and even
    past it the solver gets MIN_SOLVE_SECONDS (a tiny model is solved in that time)."""
    import time as _time
    from types import SimpleNamespace
    d0 = date(2027, 3, 1)
    cands = [{"first_day": d0 + timedelta(days=10 * i), "last_day": d0 + timedelta(days=10 * i + 2),
              "countries": [c], "total": 100} for i, c in enumerate(["AL", "ME", "MK"])]
    args = SimpleNamespace(start=d0, gap_days=1, budget=250, max_trips=0, time_limit=30,
                           deadline=_time.monotonic() - 5)
    t = _time.perf_counter()
    plan, status = m.optimize(cands, args)
    assert _time.perf_counter() - t < 5
    assert len(plan) == 2
