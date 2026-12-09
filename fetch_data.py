"""
Pull reference data and cached fares into a local SQLite database.

Run it like this (from this folder):
    python fetch_data.py              # fetch outbound + return fares for every market
    python fetch_data.py --dry-run    # only print the API calls it would make
    python fetch_data.py --refresh    # ignore the "fetched recently" skip

Safe to run every day (see README): old fares are never deleted, the next
NEAR_MONTHS months are refetched once a day, later months every FRESH_DAYS days,
the month window (MONTHS) moves forward on its own,
and reference data once a week. Fares whose departure has passed stay in the
table; the other scripts simply ignore them.

Your token is read from the TRAVELPAYOUTS_TOKEN environment variable,
or from a .env file in this folder (TRAVELPAYOUTS_TOKEN=...).

It creates data.db with these tables:
    countries      - country code -> name
    places         - every city and airport code -> its country (and an airport's city)
    fares          - one-way fares from Aviasales (cached) and ignav (live calendars), merged
    fetch_log      - which API calls were made and when, so we don't repeat them
    watched_routes - routes the stopover finder / maximizer used (refreshed daily via ignav)
and a view, current_fares, that every script reads instead of fares (see create_tables).
"""

import argparse
import os
import sqlite3
import time
from datetime import date, datetime, timedelta, timezone
from urllib.parse import quote
from zoneinfo import ZoneInfo  # needs the tzdata package on Windows

import requests

try:  # load .env if python-dotenv is installed
    from dotenv import load_dotenv

    load_dotenv()
except ImportError:
    pass

from homes import DEFAULT_HOME, HOMES, get_home  # noqa: E402

# ---------- Settings you will want to change ----------
TOKEN = os.environ.get("TRAVELPAYOUTS_TOKEN")
DB_PATH = "data.db"
ORIGINS = HOMES[DEFAULT_HOME].airports  # default home: Copenhagen, Malmö (see homes.py)
MONTHS_AHEAD = 6      # fetch the current month + the next 5; rolls forward by itself
CURRENCY = "eur"
# The cache is split by "market" (which country's users did the searches).
# Fares from every market listed are merged into one table; the PRIMARY KEY stops
# duplicates. compare_markets.py (Dec 2026): dk, se, no, gb, de and us all returned
# the same 273 outbound fares; merging all six added only 7 fares and 0 countries.
# So one market is enough. Add more here if a future comparison shows otherwise.
MARKETS = ["dk"]
# Route calendars (one call per route per month) use just one market to keep calls down.
CALENDAR_MARKET = "dk"
FRESH_DAYS = 3        # skip a call made less than this many days ago...
NEAR_MONTHS = 2       # ...except for the next 2 months, where prices change fastest:
NEAR_HOURS = 20       # those are skipped only if fetched in the last 20 hours (so daily runs refetch them)
REFERENCE_DAYS = 7    # reload countries/cities/airports at most once a week
SLEEP_SECONDS = 0.5   # pause between API requests
# -------------------------------------------------------



def rolling_months(n=MONTHS_AHEAD, today=None):
    """['2026-12', '2027-01', ...]: this month and the n-1 months after it."""
    today = today or date.today()
    y, m = today.year, today.month
    months = []
    for _ in range(n):
        months.append(f"{y}-{m:02d}")
        y, m = (y + 1, 1) if m == 12 else (y, m + 1)
    return months


MONTHS = rolling_months()

BASE = "https://api.travelpayouts.com"
PAGE_SIZE = 1000  # the API's maximum per page
ANY = "*"         # stands for "every origin" or "every destination" in fetch_log


def refuse_on_website():
    """The website runs with SITE_MODE=1 and must only read its database: user requests
    must never spend API quota. Every API call goes through a function that calls this."""
    if os.environ.get("SITE_MODE") == "1":
        raise RuntimeError("API calls are disabled on the website (SITE_MODE=1)")


def get_json(url, params=None):
    """GET a URL and return the parsed JSON, failing loudly on HTTP errors."""
    refuse_on_website()
    headers = {"X-Access-Token": TOKEN} if TOKEN else {}
    response = requests.get(url, params=params, headers=headers, timeout=30)
    response.raise_for_status()
    return response.json()


def create_tables(conn):
    conn.executescript(
        """
        CREATE TABLE IF NOT EXISTS countries (
            code TEXT PRIMARY KEY,
            name TEXT
        );
        CREATE TABLE IF NOT EXISTS places (
            code TEXT PRIMARY KEY,      -- IATA city or airport code
            name TEXT,
            country_code TEXT,
            kind TEXT                   -- 'city' or 'airport'
        );
        CREATE TABLE IF NOT EXISTS fares (
            origin TEXT,                -- city code (e.g. MMA for Malmö)
            origin_airport TEXT,        -- airport code (e.g. MMX)
            destination TEXT,
            destination_airport TEXT,
            departure_at TEXT,          -- ISO time with UTC offset
            price REAL,
            currency TEXT,
            airline TEXT,
            flight_number TEXT,
            transfers INTEGER,
            duration INTEGER,           -- minutes
            link TEXT,                  -- relative Aviasales link
            fetched_at TEXT,
            PRIMARY KEY (origin_airport, destination_airport, departure_at, airline, flight_number)
        );
        CREATE TABLE IF NOT EXISTS watched_routes (
            origin TEXT,                -- airport or city code, as sent to ignav
            destination TEXT,
            reason TEXT,                -- 'stopover' or 'maximizer'
            last_used_at TEXT,
            PRIMARY KEY (origin, destination)
        );
        -- One row per API call we've made. A call that returned 0 fares still gets
        -- a row, which is why we can't just look at fares.fetched_at.
        CREATE TABLE IF NOT EXISTS fetch_log (
            kind TEXT,                  -- 'dates' (prices_for_dates) or 'calendar' (grouped_prices)
            origin TEXT,                -- '*' = any
            destination TEXT,           -- '*' = any
            month TEXT,
            market TEXT,
            fares INTEGER,              -- how many fares came back
            fetched_at TEXT,
            PRIMARY KEY (kind, origin, destination, month, market)
        );
        """
    )
    # Columns added after the first version. ALTER TABLE adds them to an existing
    # data.db in place, so nothing has to be rebuilt.
    add_column(conn, "fares", "source", "TEXT DEFAULT 'aviasales'")  # 'aviasales' or 'ignav'
    add_column(conn, "fares", "observed_at", "TEXT")                 # when ignav saw the price (UTC)
    add_column(conn, "places", "city_code", "TEXT")                  # an airport's city (MMX -> MMA)
    add_column(conn, "places", "lat", "REAL")                        # city coordinates, to find
    add_column(conn, "places", "lon", "REAL")                        # nearby cities (fetch_links.py)
    conn.execute("CREATE INDEX IF NOT EXISTS fares_route_day ON fares (source, origin, destination, departure_at)")

    # current_fares: all fares, except that when ignav has a price for a route on a
    # day, the Aviasales prices for that route and day are hidden. ignav's price is
    # newer, so it wins. Routes and days are compared by CITY code (origin/destination).
    # Recreated every time so a changed definition takes effect.
    conn.executescript(
        """
        DROP VIEW IF EXISTS current_fares;
        CREATE VIEW current_fares AS
        SELECT f.* FROM fares f
        WHERE f.source = 'ignav'
           OR NOT EXISTS (
                SELECT 1 FROM fares g
                WHERE g.source = 'ignav'
                  AND g.origin = f.origin AND g.destination = f.destination
                  AND g.departure_at = substr(f.departure_at, 1, 10));
        """
    )


def add_column(conn, table, column, declaration):
    """ALTER TABLE ... ADD COLUMN, but only if the column isn't there yet."""
    existing = {row[1] for row in conn.execute(f"PRAGMA table_info({table})")}
    if column not in existing:
        conn.execute(f"ALTER TABLE {table} ADD COLUMN {column} {declaration}")


def load_reference_data(conn):
    """Countries, cities and airports come from free static JSON files (no token needed)."""
    countries = get_json(f"{BASE}/data/en/countries.json")
    conn.executemany(
        "INSERT OR REPLACE INTO countries (code, name) VALUES (?, ?)",
        [(c["code"], c.get("name")) for c in countries],
    )

    cities = get_json(f"{BASE}/data/en/cities.json")
    conn.executemany(
        """INSERT OR REPLACE INTO places (code, name, country_code, kind, city_code, lat, lon)
           VALUES (?, ?, ?, 'city', ?, ?, ?)""",
        [(c["code"], c.get("name"), c.get("country_code"), c["code"],
          (c.get("coordinates") or {}).get("lat"), (c.get("coordinates") or {}).get("lon"))
         for c in cities],
    )

    # Airports second, but never overwrite a city that shares the same code.
    airports = get_json(f"{BASE}/data/en/airports.json")
    conn.executemany(
        """INSERT OR IGNORE INTO places (code, name, country_code, kind, city_code)
           VALUES (?, ?, ?, 'airport', ?)""",
        [(a["code"], a.get("name"), a.get("country_code"), a.get("city_code")) for a in airports],
    )
    # INSERT OR IGNORE skips airports already in the table, so set their city here.
    conn.executemany(
        "UPDATE places SET city_code = ? WHERE code = ? AND kind = 'airport'",
        [(a.get("city_code"), a["code"]) for a in airports],
    )
    print(f"Reference data: {len(countries)} countries, {len(cities)} cities, {len(airports)} airports")
    return len(cities) + len(airports)


def ensure_reference_data(conn, force=False):
    """Load countries/cities/airports if they're missing, older than REFERENCE_DAYS,
    or from before places had a city_code column. Returns True if it loaded."""
    has_city_codes = conn.execute("SELECT 1 FROM places WHERE city_code IS NOT NULL LIMIT 1").fetchone()
    due = force or not has_city_codes or not recently_fetched(
        conn, "reference", None, None, "-", "-", days=REFERENCE_DAYS)
    if due:
        n = load_reference_data(conn)
        log_fetch(conn, "reference", None, None, "-", "-", n)
        conn.commit()
    return due


def city_of(conn, code):
    """City code for an airport or city code (MMX -> MMA, CPH -> CPH, LON -> LON)."""
    row = conn.execute("SELECT city_code FROM places WHERE code = ?", (code,)).fetchone()
    return (row and row[0]) or code


# ---------- What users see: price labels and booking links ----------

AVIASALES_SITE = "https://www.aviasales.com"
MARKER = os.environ.get("TRAVELPAYOUTS_MARKER")
USER_TZ = ZoneInfo("Europe/Copenhagen")  # users fly from CPH/MMX, so show their local time


def price_label(source, observed_at=None):
    """'cached estimate' for Aviasales, 'live price, checked HH:MM (cheapest that day)' for ignav."""
    if source == "ignav" and observed_at:
        local = datetime.fromisoformat(observed_at.replace("Z", "+00:00")).astimezone(USER_TZ)
        return f"live price, checked {local:%H:%M} (cheapest that day)"
    if source == "ignav":
        return "live price (cheapest that day)"
    return "cached estimate"


def aviasales_search_url(origin, destination, day):
    """Aviasales one-way search page, e.g. /search/MMX0901BEG1 (MMX, 9 Jan, BEG, 1 adult)."""
    d = date.fromisoformat(day[:10])
    return f"{AVIASALES_SITE}/search/{origin}{d:%d%m}{destination}1"


def booking_link(fare_link, origin, destination, day):
    """Always an Aviasales link (it earns commission), even when the price came from ignav.

    Uses the fare's own Aviasales link when it has one, otherwise a search for that
    route and day, then turns it into a partner link.
    """
    url = f"{AVIASALES_SITE}{fare_link}" if fare_link else aviasales_search_url(origin, destination, day)
    return partner_link(url)


def partner_link(url):
    """Wrap an Aviasales URL so the booking is credited to our Travelpayouts marker.

    TODO(affiliate): links currently earn NO commission. This returns the plain URL.
    Blocked on a Travelpayouts project ID (TRAVELPAYOUTS_TRS), which needs a live
    project website (they won't accept a GitHub URL). When we have it:
      1. Add TRAVELPAYOUTS_TRS and TRAVELPAYOUTS_MARKER to .env.
      2. Convert one URL with the official Links API
         (POST https://api.travelpayouts.com/links/v1/create with trs, marker, links)
         and look at what it returns.
      3. If it's a tp.media/r?...&u=<encoded url> redirect, build that format here;
         otherwise call the API per displayed link, with a cache table.
      4. Follow one generated link's redirects to check it opens the right search.
    """
    return url


def watch_route(conn, origin, destination, reason):
    """Remember that a route was used, so the daily ignav refresh keeps it fresh."""
    conn.execute("INSERT OR REPLACE INTO watched_routes VALUES (?, ?, ?, ?)",
                 (origin, destination, reason, datetime.now(timezone.utc).isoformat()))


def save_fares(conn, rows, currency):
    """Insert Aviasales fare rows (dicts from either endpoint) into the fares table."""
    fetched_at = datetime.now(timezone.utc).isoformat()
    conn.executemany(
        """INSERT OR REPLACE INTO fares
           (origin, origin_airport, destination, destination_airport, departure_at, price,
            currency, airline, flight_number, transfers, duration, link, fetched_at, source)
           VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, 'aviasales')""",
        [
            (
                r.get("origin"),
                r.get("origin_airport") or r.get("origin"),
                r.get("destination"),
                r.get("destination_airport") or r.get("destination"),
                r.get("departure_at"),
                r.get("price"),
                currency,
                r.get("airline"),
                str(r.get("flight_number")),
                r.get("transfers"),
                r.get("duration") or r.get("duration_to"),
                r.get("link"),
                fetched_at,
            )
            for r in rows
        ],
    )


def log_fetch(conn, kind, origin, destination, month, market, n_fares):
    conn.execute(
        "INSERT OR REPLACE INTO fetch_log VALUES (?, ?, ?, ?, ?, ?, ?)",
        (kind, origin or ANY, destination or ANY, month, market, n_fares,
         datetime.now(timezone.utc).isoformat()),
    )


def recently_fetched(conn, kind, origin, destination, month, market, days=FRESH_DAYS):
    """True if this exact call was made less than `days` days ago (can be a fraction)."""
    row = conn.execute(
        """SELECT fetched_at FROM fetch_log
           WHERE kind = ? AND origin = ? AND destination = ? AND month = ? AND market = ?""",
        (kind, origin or ANY, destination or ANY, month, market),
    ).fetchone()
    if not row:
        return False
    age = datetime.now(timezone.utc) - datetime.fromisoformat(row[0])
    return age < timedelta(days=days)


def fetch_fares(conn, month, origin=None, destination=None, market=CALENDAR_MARKET):
    """Pull every cached one-way fare for `month` (prices_for_dates endpoint).

    Give an origin to get fares from there to everywhere,
    or a destination to get fares from everywhere to there.
    Results are paginated, so keep asking until a page comes back short.
    Returns the list of fare rows.
    """
    if not origin and not destination:
        raise ValueError("Give an origin, a destination, or both")

    url = f"{BASE}/aviasales/v3/prices_for_dates"
    all_rows = []
    page = 1

    while True:
        params = {
            "departure_at": month,
            "one_way": "true",
            "currency": CURRENCY,
            "market": market,
            "sorting": "price",
            "unique": "false",
            "limit": PAGE_SIZE,
            "page": page,
        }
        if origin:
            params["origin"] = origin
        if destination:
            params["destination"] = destination

        payload = get_json(url, params)
        rows = payload.get("data", [])
        save_fares(conn, rows, payload.get("currency", CURRENCY))
        all_rows.extend(rows)

        if len(rows) < PAGE_SIZE:
            break
        page += 1
        time.sleep(SLEEP_SECONDS)

    log_fetch(conn, "dates", origin, destination, month, market, len(all_rows))
    return all_rows


def fetch_calendar(conn, origin, destination, month, market=CALENDAR_MARKET):
    """Cheapest cached fare for each day of `month` on ONE route (grouped_prices endpoint).

    The answer is a dict keyed by date ("2027-01-14": {fare}), so we take its values.
    Note: the cache only holds what people searched, so near months fill up much
    better than months far ahead.
    """
    params = {
        "origin": origin,
        "destination": destination,
        "departure_at": month,
        "group_by": "departure_at",
        "currency": CURRENCY,
        "market": market,
    }
    payload = get_json(f"{BASE}/aviasales/v3/grouped_prices", params)
    rows = list((payload.get("data") or {}).values())
    save_fares(conn, rows, payload.get("currency", CURRENCY))
    log_fetch(conn, "calendar", origin, destination, month, market, len(rows))
    return rows


# ---------- Planning calls: count first, skip recent ones, then run ----------
# A planned call is a tuple: (kind, origin, destination, month, market)
# kind is "dates" or "calendar"; origin/destination may be None for "any".

def describe(call):
    kind, origin, destination, month, market = call
    return f"{kind:<8} {origin or ANY:>3} -> {destination or ANY:<3}  {month}  market={market}"


def upcoming_months():
    """MONTHS without the ones that are already over."""
    this_month = datetime.now().strftime("%Y-%m")
    return [m for m in MONTHS if m >= this_month]


def near_months():
    """The next NEAR_MONTHS months we fetch: refreshed daily instead of every few days."""
    return set(upcoming_months()[:NEAR_MONTHS])


def max_age_days(month):
    """How old a call for `month` may be before we make it again."""
    return NEAR_HOURS / 24 if month in near_months() else FRESH_DAYS


def run_calls(conn, calls, dry_run=False, refresh=False, max_age=None):
    """Make the planned API calls, skipping any made recently.

    "Recently" = the last NEAR_HOURS hours for the next NEAR_MONTHS months,
    the last FRESH_DAYS days for later months. With refresh, skip nothing.
    With dry_run, just print what would happen. Returns the number of fares fetched.
    max_age: optional function call -> days, to use other skip rules for some calls.
    """
    calls = list(dict.fromkeys(calls))  # drop exact duplicates, keep order
    age = max_age or (lambda call: max_age_days(call[3]))
    todo = [c for c in calls if refresh or not recently_fetched(conn, *c, days=age(c))]
    skipped = len(calls) - len(todo)
    minutes = len(todo) * (SLEEP_SECONDS + 0.7) / 60  # rough: pause + response time
    print(f"API calls: {len(calls)} planned, {skipped} skipped (fetched recently), "
          f"{len(todo)} to make (~{minutes:.1f} min)")

    if dry_run:
        for c in todo[:25]:
            print("   ", describe(c))
        if len(todo) > 25:
            print(f"    ... and {len(todo) - 25} more")
        print("Dry run: no calls made.")
        return 0

    if todo:
        require_token()
    total = 0
    for i, (kind, origin, destination, month, market) in enumerate(todo, 1):
        if kind == "dates":
            rows = fetch_fares(conn, month, origin=origin, destination=destination, market=market)
        else:
            rows = fetch_calendar(conn, origin, destination, month, market=market)
        conn.commit()
        total += len(rows)
        if i % 20 == 0 or i == len(todo):
            print(f"  {i}/{len(todo)} calls done, {total} fares so far")
        time.sleep(SLEEP_SECONDS)
    return total


def months_between(start, end):
    """['2027-01', '2027-02', ...] for every month touched by the date range."""
    months = []
    y, m = start.year, start.month
    while (y, m) <= (end.year, end.month):
        months.append(f"{y}-{m:02d}")
        y, m = (y + 1, 1) if m == 12 else (y, m + 1)
    return months


def require_token():
    if not TOKEN:
        raise SystemExit("No token found. Put TRAVELPAYOUTS_TOKEN=... in your .env file (see README).")


def main():
    parser = argparse.ArgumentParser(description="Fetch reference data and cached fares into data.db.")
    parser.add_argument("--dry-run", action="store_true", help="print planned API calls, make none")
    parser.add_argument("--refresh", action="store_true", help="don't skip recently made calls")
    parser.add_argument("--home", default=DEFAULT_HOME, help=f"home airports, one of {', '.join(HOMES)}")
    args = parser.parse_args()
    try:
        home_airports = get_home(args.home).airports
    except ValueError as e:
        parser.error(str(e))

    conn = sqlite3.connect(DB_PATH)
    create_tables(conn)
    if args.dry_run:
        print("Dry run: reference data is reloaded weekly (not checked in a dry run)")
    else:
        ensure_reference_data(conn, force=args.refresh)

    # For each home airport: fares OUT to everywhere, then fares BACK from everywhere
    # (the maximizer needs both to build round trips). Nothing is deleted: new fares
    # are added, and a fare for the same flight replaces the old price.
    calls = []
    for market in MARKETS:
        for home in home_airports:
            for month in upcoming_months():
                calls.append(("dates", home, None, month, market))
                calls.append(("dates", None, home, month, market))

    total = run_calls(conn, calls, dry_run=args.dry_run, refresh=args.refresh)
    conn.close()
    if not args.dry_run:
        print(f"Done. {total} fares fetched into {DB_PATH}")


if __name__ == "__main__":
    main()
