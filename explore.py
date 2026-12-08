"""
"Which countries I haven't visited can I reach most cheaply from home?"

Run after fetch_data.py:
    python explore.py
    python explore.py --ignore-visited   # what a typical user (only DK/SE visited) would see
"""

import argparse
import sqlite3

from fetch_data import DB_PATH, ORIGINS
from visited import is_new, visited_set

ph = ",".join("?" * len(ORIGINS))  # "?,?" placeholders for the origin list

QUERY = f"""
SELECT
    p.country_code            AS country,
    c.name                    AS country_name,
    MIN(f.price)              AS cheapest,
    f.origin_airport          AS origin,
    f.destination             AS destination,
    p.name                    AS place_name,
    f.departure_at            AS departure_at,
    f.transfers               AS transfers
FROM fares f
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


def main():
    parser = argparse.ArgumentParser(description="Cheapest new countries from home.")
    parser.add_argument("--ignore-visited", action="store_true", help="treat only DK and SE as visited")
    args = parser.parse_args()
    visited = visited_set(args.ignore_visited)

    conn = sqlite3.connect(DB_PATH)
    rows = conn.execute(QUERY, ORIGINS + ORIGINS).fetchall()
    conn.close()

    new = [r for r in rows if is_new(r[0], visited)]
    print(f"{len(new)} new countries reachable ({len(rows)} countries in the data)\n")
    print(f"{'Country':<24}{'From':<6}{'To':<22}{'Est. price*':>12}  {'Date':<12}Stops")
    for country, name, price, origin, dest, place, dep, transfers in new[:40]:
        print(f"{(name or country):<24}{origin:<6}{(place or dest)[:20]:<22}{price:>11.0f}€  {dep[:10]:<12}{transfers}")

    print("\n* Prices are cached estimates, often days old. Check them before booking.")


if __name__ == "__main__":
    main()
