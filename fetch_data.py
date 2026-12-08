"""
Step 1 of the project: pull reference data and cached fares into a local SQLite database.

Run it like this (from this folder):
    put TRAVELPAYOUTS_TOKEN=your_token_here in a .env file (git-ignored)
    python fetch_data.py

It creates data.db with three tables:
    countries  - country code -> name
    places     - every city and airport code -> its country
    fares      - cheapest cached one-way fares from your home airports
"""

import os
import sqlite3
import time
from datetime import datetime, timezone

import requests
from dotenv import load_dotenv

load_dotenv()  # copies the lines from .env into os.environ (only if not already set)

# ---------- Settings you will want to change ----------
TOKEN = os.environ.get("TRAVELPAYOUTS_TOKEN")
DB_PATH = "data.db"
ORIGINS = ["CPH", "MMX"]  # Copenhagen, Malmö
MONTHS = ["2027-01", "2027-02", "2027-03", "2027-04", "2027-05", "2027-06"]
CURRENCY = "eur"
# The cache is split by "market" (which country's users did the searches).
# The default is "ru". Try a few European ones and compare how many fares you get.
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
            origin TEXT,
            destination TEXT,
            departure_at TEXT,
            price REAL,
            currency TEXT,
            airline TEXT,
            flight_number TEXT,
            transfers INTEGER,
            duration INTEGER,           -- minutes
            link TEXT,                  -- relative Aviasales link; add the domain + your affiliate marker later
            fetched_at TEXT,
            PRIMARY KEY (origin, destination, departure_at, airline, flight_number)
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


def fetch_fares(conn, origin, month):
    """Pull every cached one-way fare from `origin` departing in `month`.

    Leaving out `destination` asks for fares to all destinations from that origin.
    Results are paginated, so we keep asking for the next page until a page comes back short.
    """
    url = f"{BASE}/aviasales/v3/prices_for_dates"
    fetched_at = datetime.now(timezone.utc).isoformat()
    total = 0
    page = 1

    while True:
        params = {
            "origin": origin,
            "departure_at": month,
            "one_way": "true",
            "currency": CURRENCY,
            "market": MARKET,
            "sorting": "price",
            "unique": "false",
            "limit": PAGE_SIZE,
            "page": page,
        }
        payload = get_json(url, params)
        rows = payload.get("data", [])

        conn.executemany(
            """INSERT OR REPLACE INTO fares
               (origin, destination, departure_at, price, currency, airline, flight_number,
                transfers, duration, link, fetched_at)
               VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)""",
            [
                (
                    r.get("origin"),
                    r.get("destination"),
                    r.get("departure_at"),
                    r.get("price"),
                    payload.get("currency", CURRENCY),
                    r.get("airline"),
                    str(r.get("flight_number")),
                    r.get("transfers"),
                    r.get("duration"),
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

    print(f"  {origin} {month}: {total} fares")
    return total


def main():
    if not TOKEN:
        raise SystemExit("Set TRAVELPAYOUTS_TOKEN first (see README).")

    conn = sqlite3.connect(DB_PATH)
    create_tables(conn)
    load_reference_data(conn)
    conn.commit()

    grand_total = 0
    for origin in ORIGINS:
        for month in MONTHS:
            grand_total += fetch_fares(conn, origin, month)
            conn.commit()
            time.sleep(0.3)

    conn.close()
    print(f"Done. {grand_total} fares saved to {DB_PATH}")


if __name__ == "__main__":
    main()
