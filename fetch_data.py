"""
Pull reference data and cached fares into a local SQLite database.

Run it like this (from this folder):
    python fetch_data.py

Your token is read from the TRAVELPAYOUTS_TOKEN environment variable,
or from a .env file in this folder (TRAVELPAYOUTS_TOKEN=...).

It creates data.db with three tables:
    countries  - country code -> name
    places     - every city and airport code -> its country
    fares      - cached one-way fares
"""

import os
import sqlite3
import time
from datetime import datetime, timezone

import requests

try:  # load .env if python-dotenv is installed
    from dotenv import load_dotenv

    load_dotenv()
except ImportError:
    pass

# ---------- Settings you will want to change ----------
TOKEN = os.environ.get("TRAVELPAYOUTS_TOKEN")
DB_PATH = "data.db"
ORIGINS = ("CPH", "MMX")  # Copenhagen, Malmö (airport codes)
MONTHS = ["2027-01", "2027-02", "2027-03", "2027-04", "2027-05", "2027-06"]
CURRENCY = "eur"
# The cache is split by "market" (which country's users did the searches).
# Try "dk", "se", "gb" and compare how many fares you get.
MARKET = "dk"
# -------------------------------------------------------

BASE = "https://api.travelpayouts.com"
PAGE_SIZE = 1000  # the API's maximum per page


def get_json(url, params=None):
    """GET a URL and return the parsed JSON, failing loudly on HTTP errors."""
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
        """
    )


def load_reference_data(conn):
    """Countries, cities and airports come from free static JSON files (no token needed)."""
    countries = get_json(f"{BASE}/data/en/countries.json")
    conn.executemany(
        "INSERT OR REPLACE INTO countries (code, name) VALUES (?, ?)",
        [(c["code"], c.get("name")) for c in countries],
    )

    cities = get_json(f"{BASE}/data/en/cities.json")
    conn.executemany(
        "INSERT OR REPLACE INTO places (code, name, country_code, kind) VALUES (?, ?, ?, 'city')",
        [(c["code"], c.get("name"), c.get("country_code")) for c in cities],
    )

    # Airports second, but never overwrite a city that shares the same code.
    airports = get_json(f"{BASE}/data/en/airports.json")
    conn.executemany(
        "INSERT OR IGNORE INTO places (code, name, country_code, kind) VALUES (?, ?, ?, 'airport')",
        [(a["code"], a.get("name"), a.get("country_code")) for a in airports],
    )
    print(f"Reference data: {len(countries)} countries, {len(cities)} cities, {len(airports)} airports")


def fetch_fares(conn, month, origin=None, destination=None):
    """Pull every cached one-way fare for `month`.

    Give an origin to get fares from there to everywhere,
    or a destination to get fares from everywhere to there.
    Results are paginated, so keep asking until a page comes back short.
    """
    if not origin and not destination:
        raise ValueError("Give an origin, a destination, or both")

    url = f"{BASE}/aviasales/v3/prices_for_dates"
    fetched_at = datetime.now(timezone.utc).isoformat()
    total = 0
    page = 1

    while True:
        params = {
            "departure_at": month,
            "one_way": "true",
            "currency": CURRENCY,
            "market": MARKET,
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

        conn.executemany(
            """INSERT OR REPLACE INTO fares
               (origin, origin_airport, destination, destination_airport, departure_at, price,
                currency, airline, flight_number, transfers, duration, link, fetched_at)
               VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)""",
            [
                (
                    r.get("origin"),
                    r.get("origin_airport") or r.get("origin"),
                    r.get("destination"),
                    r.get("destination_airport") or r.get("destination"),
                    r.get("departure_at"),
                    r.get("price"),
                    payload.get("currency", CURRENCY),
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
        total += len(rows)

        if len(rows) < PAGE_SIZE:
            break
        page += 1
        time.sleep(0.3)  # be polite to the API

    label = f"{origin or '*'} -> {destination or '*'}"
    print(f"  {label} {month}: {total} fares")
    return total


def require_token():
    if not TOKEN:
        raise SystemExit("No token found. Put TRAVELPAYOUTS_TOKEN=... in your .env file (see README).")


def main():
    require_token()
    conn = sqlite3.connect(DB_PATH)
    create_tables(conn)
    load_reference_data(conn)
    conn.commit()

    grand_total = 0
    for origin in ORIGINS:
        for month in MONTHS:
            grand_total += fetch_fares(conn, month, origin=origin)
            conn.commit()
            time.sleep(0.3)

    conn.close()
    print(f"Done. {grand_total} fares saved to {DB_PATH}")


if __name__ == "__main__":
    main()
