"""
Which "market" gives the most fares from home?

The Aviasales cache is split by market: the country whose users did the searches.
This pulls the same outbound fares (CPH/MMX -> everywhere, every month) once per
market and compares what each one returns. Everything it fetches is also saved
into data.db, so the calls aren't wasted.

    python compare_markets.py             # ~72 API calls
    python compare_markets.py --dry-run   # just count them

Use the result to choose MARKETS and CALENDAR_MARKET in fetch_data.py.
"""

import argparse
import sqlite3
import time

from fetch_data import (DB_PATH, MONTHS, ORIGINS, SLEEP_SECONDS, create_tables, describe,
                        fetch_fares, require_token)
from visited import VISITED, is_new

MARKETS_TO_TEST = ["dk", "se", "no", "gb", "de", "us"]


def fare_key(r):
    """Same fields as the fares table's PRIMARY KEY: identifies one flight."""
    return (r.get("origin_airport"), r.get("destination_airport"), r.get("departure_at"),
            r.get("airline"), str(r.get("flight_number")))


def main():
    parser = argparse.ArgumentParser(description="Compare how many fares each market returns.")
    parser.add_argument("--dry-run", action="store_true")
    args = parser.parse_args()

    calls = [("dates", home, None, month, market)
             for market in MARKETS_TO_TEST for home in ORIGINS for month in MONTHS]
    print(f"API calls: {len(calls)} (~{len(calls) * 1.2 / 60:.1f} min)")
    if args.dry_run:
        for c in calls[:12]:
            print("   ", describe(c))
        print(f"    ... and {len(calls) - 12} more\nDry run: no calls made.")
        return

    require_token()
    conn = sqlite3.connect(DB_PATH)
    create_tables(conn)
    country_of = dict(conn.execute("SELECT code, country_code FROM places"))

    # For each market: the set of flights, destinations and countries it returned.
    results = {}
    for market in MARKETS_TO_TEST:
        keys, dests, errors = set(), set(), 0
        for home in ORIGINS:
            for month in MONTHS:
                try:
                    rows = fetch_fares(conn, month, origin=home, market=market)
                except Exception as e:  # e.g. the API rejects an unknown market code
                    errors += 1
                    print(f"  {market} {home} {month}: error {e}")
                    rows = []
                conn.commit()
                keys |= {fare_key(r) for r in rows}
                dests |= {r.get("destination") for r in rows}
                time.sleep(SLEEP_SECONDS)
        countries = {country_of.get(d) for d in dests} - {None}
        results[market] = {"keys": keys, "dests": dests, "countries": countries, "errors": errors}
        print(f"  {market}: {len(keys)} fares")
    conn.close()

    print(f"\n{'Market':<8}{'Fares':>7}{'Dests':>7}{'Countries':>11}{'New ctry':>10}{'Only here':>11}")
    for market, r in results.items():
        others = set().union(*(o["keys"] for m, o in results.items() if m != market))
        only_here = len(r["keys"] - others)
        new = sum(is_new(c, VISITED) for c in r["countries"])
        err = f"  ({r['errors']} errors)" if r["errors"] else ""
        print(f"{market:<8}{len(r['keys']):>7}{len(r['dests']):>7}{len(r['countries']):>11}{new:>10}{only_here:>11}{err}")

    all_keys = set().union(*(r["keys"] for r in results.values()))
    all_countries = set().union(*(r["countries"] for r in results.values()))
    print(f"\nAll markets merged: {len(all_keys)} fares, {sum(is_new(c, VISITED) for c in all_countries)} new countries")
    print("'Only here' = flights no other market returned: a market with 0 adds nothing.")


if __name__ == "__main__":
    main()
