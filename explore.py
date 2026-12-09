"""
"Which countries I haven't visited can I reach most cheaply from home?"

Run after fetch_data.py:
    python explore.py
    python explore.py --ignore-visited   # what a typical user (only DK/SE visited) would see
    python explore.py --home BER         # from another home (homes.py), once its data is fetched
"""

import argparse
import sqlite3

from fetch_data import DB_PATH, ORIGINS, create_tables, price_label
from homes import DEFAULT_HOME, HOMES, get_home, not_ready_note
from visited import is_new, visited_set

# {ph} becomes "?,?" placeholders, one per home airport
QUERY = """
SELECT
    p.country_code            AS country,
    c.name                    AS country_name,
    MIN(f.price)              AS cheapest,
    f.origin_airport          AS origin,
    f.destination             AS destination,
    p.name                    AS place_name,
    f.departure_at            AS departure_at,
    f.transfers               AS transfers,
    f.source                  AS source,
    f.observed_at             AS observed_at,
    f.link                    AS link
FROM current_fares f          -- ignav price wins over Aviasales for the same route and day
JOIN places p         ON p.code = f.destination
LEFT JOIN countries c ON c.code = p.country_code
WHERE (f.origin_airport IN ({ph}) OR f.origin IN ({ph}))
  AND f.departure_at >= date('now')     -- old fares are kept in the table; skip departed ones
GROUP BY p.country_code
ORDER BY cheapest
"""
# Why both origin_airport and origin: the API reports Malmö's city as MMA even
# though you asked for the airport MMX, so we match either one.
#
# SQLite quirk: with MIN() and GROUP BY, the other plain columns come from the
# row that had the minimum price. PostgreSQL doesn't allow this.


def query_for(origins):
    """QUERY with one placeholder per home airport, and its parameters."""
    return QUERY.format(ph=",".join("?" * len(origins))), tuple(origins) * 2


def cheapest_new_countries(conn, visited, origins=ORIGINS):
    """The cheapest one-way flight from home to each new country, cheapest first.

    Only READS the database (the website uses it too). Returns a list of dicts:
    country, country_name, price, origin, destination, place_name, departure_at,
    transfers, link, label.
    """
    rows = conn.execute(*query_for(origins)).fetchall()
    keys = ["country", "country_name", "price", "origin", "destination", "place_name",
            "departure_at", "transfers", "source", "observed_at", "link"]
    result = []
    for row in rows:
        r = dict(zip(keys, row))
        if is_new(r["country"], visited):
            r["label"] = price_label(r.pop("source"), r.pop("observed_at"))
            result.append(r)
    return result


def main():
    parser = argparse.ArgumentParser(description="Cheapest new countries from home.")
    parser.add_argument("--ignore-visited", action="store_true",
                        help="treat only the home countries as visited")
    parser.add_argument("--home", default=DEFAULT_HOME, help=f"home airports, one of {', '.join(HOMES)}")
    args = parser.parse_args()
    try:
        home = get_home(args.home)
    except ValueError as e:
        parser.error(str(e))
    visited = visited_set(args.ignore_visited, home.countries)
    if not_ready_note(home):
        print(not_ready_note(home))

    conn = sqlite3.connect(DB_PATH)
    create_tables(conn)  # makes sure the current_fares view exists
    sql, params = query_for(home.airports)
    total = conn.execute(f"SELECT COUNT(*) FROM ({sql})", params).fetchone()[0]
    new = cheapest_new_countries(conn, visited, home.airports)
    conn.close()
    if not total:
        print(f"No fares from {home.name} in {DB_PATH}. Run: python fetch_data.py --home {home.key}")
        return

    print(f"{len(new)} new countries reachable ({total} countries in the data)" + chr(10))
    print(f"{'Country':<24}{'From':<6}{'To':<22}{'Price':>6}  {'Date':<12}{'Stops':<7}Price type")
    for r in new[:40]:
        stops = r["transfers"] if r["transfers"] is not None else "-"
        print(f"{(r['country_name'] or r['country']):<24}{r['origin']:<6}"
              f"{(r['place_name'] or r['destination'])[:20]:<22}{r['price']:>5.0f}€  "
              f"{r['departure_at'][:10]:<12}{stops:<7}{r['label']}")

    print(chr(10) + "Cached estimates can be days old, and live prices change too. Check before booking.")


if __name__ == "__main__":
    main()
