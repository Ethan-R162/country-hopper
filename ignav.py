"""
ignav.com client: live cheapest-dates calendars stored in the fares table.

Used by fill_ignav.py (bulk fill + daily refresh) and stopover_finder.py --ignav.
Each calendar call covers one route in one month (up to 31 days) and is ONE
billed request. Calendars are fetched for direct flights only (max_stops = 0).

Safety:
  - every billed call is recorded in the ignav_usage table
  - plan_and_run() refuses a run that would leave fewer than KEEP_FREE of the
    1,000 free requests, unless allow_paid=True
  - billing / spending-limit / key errors stop the run immediately
"""

import os
import statistics
import time
from datetime import date, datetime, timedelta, timezone

import requests

from fetch_data import (FRESH_DAYS, city_of, describe, log_fetch, max_age_days, recently_fetched,
                        refuse_on_website)

# ---------- Settings ----------
API = "https://ignav.com/api"
KEY = os.environ.get("IGNAV_API_KEY")
MARKET = "DK"                 # prices come back in DKK
DKK_PER_EUR = 7.46            # the krone is pegged to the euro
FREE_REQUESTS = 1000          # one-time free allowance
TEST_CALLS_USED = 23          # spent by ignav_test.py on 2026-12-07 (before usage was logged here)
KEEP_FREE = 100               # never plan a run that leaves fewer free requests than this
IGNAV_DAILY = False           # daily refresh of watched routes; turn on once billing is set up
SLEEP_SECONDS = 0.5
# ------------------------------


def create_usage_table(conn):
    conn.execute(
        """CREATE TABLE IF NOT EXISTS ignav_usage (
               called_at TEXT, endpoint TEXT, origin TEXT, destination TEXT,
               window_start TEXT, status INTEGER, billed INTEGER)"""
    )


def calls_used(conn):
    create_usage_table(conn)
    logged = conn.execute("SELECT COUNT(*) FROM ignav_usage WHERE billed = 1").fetchone()[0]
    return TEST_CALLS_USED + logged


def free_left(conn):
    return FREE_REQUESTS - calls_used(conn)


def month_window(month):
    """'2026-12' -> (first day we can ask for, last day of the month).
    The API doesn't accept dates before today, so the current month starts tomorrow."""
    y, m = map(int, month.split("-"))
    first = date(y, m, 1)
    last = (date(y + 1, 1, 1) if m == 12 else date(y, m + 1, 1)) - timedelta(days=1)
    return max(first, date.today() + timedelta(days=1)), last


def typical_duration(conn, origin_city, dest_city):
    """Median duration of direct Aviasales flights on this route, or None if unknown.
    Calendar prices have no duration, but a direct route's flight time hardly varies."""
    rows = [r[0] for r in conn.execute(
        """SELECT duration FROM fares
           WHERE source = 'aviasales' AND transfers = 0 AND duration > 0
             AND origin = ? AND destination = ?""", (origin_city, dest_city))]
    return int(statistics.median(rows)) if rows else None


def eur(price):
    if not price:
        return None
    if price["currency"] == "DKK":
        return price["amount"] / DKK_PER_EUR
    if price["currency"] == "EUR":
        return price["amount"]
    return None


def post(conn, path, body, origin, destination, window_start):
    """POST to ignav once (one retry on 424/503). Returns (status, json)."""
    refuse_on_website()
    for attempt in (1, 2):
        r = requests.post(f"{API}{path}", json=body, headers={"X-Api-Key": KEY}, timeout=60)
        data = r.json() if r.headers.get("content-type", "").startswith("application/json") else {}
        code = (data.get("error") or {}).get("code")
        conn.execute("INSERT INTO ignav_usage VALUES (?, ?, ?, ?, ?, ?, ?)",
                     (datetime.now(timezone.utc).isoformat(), path, origin, destination,
                      window_start, r.status_code, 1 if r.ok else 0))  # only successes are billed
        conn.commit()
        if r.status_code in (401, 402, 403, 429):
            raise SystemExit(f"ignav stopped the run: HTTP {r.status_code} {code} "
                             "(key, billing or spending limit). Nothing more will be sent.")
        if attempt == 1 and (r.status_code == 503 or (r.status_code == 424 and code == "unable_to_complete_request")):
            time.sleep(int(r.headers.get("Retry-After", 3)))
            continue
        return r.status_code, data


def fetch_calendar(conn, origin, destination, month):
    """Cheapest direct one-way price per day for one route in one month -> fares table.

    origin/destination: airport or metro/city codes (CPH, MMX, LON, MIL...).
    Returns the number of priced days, or None if the route code was rejected.
    """
    start, end = month_window(month)
    if start > end:
        return 0
    body = {"origin": origin, "destination": destination, "market": MARKET, "max_stops": 0,
            "departure_date_range": {"start": start.isoformat(), "end": end.isoformat()}}
    status, data = post(conn, "/fares/cheapest-dates", body, origin, destination, start.isoformat())
    if status == 400:
        print(f"    {origin}->{destination} {month}: rejected ({(data.get('error') or {}).get('code')})")
        return None
    if status != 200:
        print(f"    {origin}->{destination} {month}: HTTP {status}, skipped")
        return 0

    origin_city, dest_city = city_of(conn, origin), city_of(conn, destination)
    duration = typical_duration(conn, origin_city, dest_city)
    observed = data.get("observed_at") or datetime.now(timezone.utc).isoformat()
    fetched = datetime.now(timezone.utc).isoformat()
    rows = []
    for d in data.get("dates", []):
        price = eur(d.get("price")) if d.get("status") == "priced" else None
        if price is None:
            continue
        rows.append((origin_city, origin, dest_city, destination, d["departure_date"], round(price, 2),
                     "eur", "", "", 0, duration, None, fetched, "ignav", observed))
    # Replace this route-month's old ignav prices, so a day that lost its price disappears.
    conn.execute("""DELETE FROM fares WHERE source = 'ignav' AND origin_airport = ? AND destination_airport = ?
                    AND departure_at BETWEEN ? AND ?""", (origin, destination, start.isoformat(), end.isoformat()))
    conn.executemany(
        """INSERT OR REPLACE INTO fares
           (origin, origin_airport, destination, destination_airport, departure_at, price, currency,
            airline, flight_number, transfers, duration, link, fetched_at, source, observed_at)
           VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)""", rows)
    log_fetch(conn, "ignav", origin, destination, month, MARKET, len(rows))
    conn.commit()
    return len(rows)


def plan_and_run(conn, routes_months, dry_run=False, refresh=False, allow_paid=False, fallback=None):
    """Fetch ignav calendars for a list of (origin, destination, month).

    Skips route-months fetched recently (same rules as Aviasales: next 2 months
    after 20 h, later months after 3 days), checks the free budget, then runs.
    fallback: {code: airport code} to retry with if ignav rejects a city code
    (rejections are not billed), e.g. {"MIL": "BGY"}.
    """
    fallback = fallback or {}
    create_usage_table(conn)
    calls = [("ignav", o, d, m, MARKET) for o, d, m in dict.fromkeys(routes_months)]
    todo = [c for c in calls if refresh or not recently_fetched(conn, *c, days=max_age_days(c[3]))]
    left = free_left(conn)
    print(f"ignav calls: {len(calls)} planned, {len(calls) - len(todo)} skipped (fetched recently), "
          f"{len(todo)} to make. Free requests left: {left} -> {left - len(todo)} after this run.")

    if dry_run:
        for c in todo[:12]:
            print("   ", describe(c))
        if len(todo) > 12:
            print(f"    ... and {len(todo) - 12} more")
        print("Dry run: no calls made.")
        return 0
    if not todo:
        return 0
    if left - len(todo) < KEEP_FREE and not allow_paid:
        raise SystemExit(f"Refusing: this run would leave {left - len(todo)} free requests "
                         f"(minimum {KEEP_FREE}). Use --allow-paid once billing is set up.")
    if not KEY:
        raise SystemExit("Put IGNAV_API_KEY=... in .env first.")

    priced, rejected, swap = 0, [], {}  # swap: codes ignav rejected -> airport used instead
    for i, (_, origin, dest, month, _) in enumerate(todo, 1):
        origin, dest = swap.get(origin, origin), swap.get(dest, dest)
        n = fetch_calendar(conn, origin, dest, month)
        if n is None:
            bad = dest if dest in fallback else origin if origin in fallback else None
            if bad:
                swap[bad] = fallback[bad]
                print(f"    retrying with {fallback[bad]} instead of {bad}")
                n = fetch_calendar(conn, swap.get(origin, origin), swap.get(dest, dest), month)
        if n is None:
            rejected.append((origin, dest))
        else:
            priced += n
        if i % 25 == 0 or i == len(todo):
            print(f"  {i}/{len(todo)} calls, {priced} priced days so far")
        time.sleep(SLEEP_SECONDS)
    print(f"Done: {priced} priced days stored. Free requests left: {free_left(conn)}")
    if rejected:
        print(f"Rejected route codes: {sorted(set(rejected))}")
    return priced
