"""
Step 2: your first real result.
"Which countries I haven't visited can I reach most cheaply from home?"

Run after fetch_data.py:
    python explore.py
"""

import sqlite3

DB_PATH = "data.db"
# The API stores origins as CITY codes, not airport codes: Malmö airport is MMX,
# but Malmö the city is MMA. (CPH happens to be both the city and airport code.)
ORIGINS = ("CPH", "MMA")

# Countries already visited, as two-letter ISO codes.
VISITED = {"DK", "SE"}

QUERY = """
SELECT
    p.country_code            AS country,
    c.name                    AS country_name,
    MIN(f.price)              AS cheapest,
    f.origin                  AS origin,
    f.destination             AS destination,
    p.name                    AS place_name,
    f.departure_at            AS departure_at,
    f.transfers               AS transfers
FROM fares f
JOIN places p      ON p.code = f.destination
LEFT JOIN countries c ON c.code = p.country_code
WHERE f.origin IN (?, ?)
GROUP BY p.country_code
ORDER BY cheapest
"""
# SQLite quirk worth knowing: when you use MIN() with GROUP BY, the other plain
# columns (origin, destination, departure_at...) come from the row that had the
# minimum price. Most other databases (e.g. PostgreSQL) don't allow this, so
# you'd rewrite it with a window function if you switch later.


def main():
    conn = sqlite3.connect(DB_PATH)
    rows = conn.execute(QUERY, ORIGINS).fetchall()
    conn.close()

    new = [r for r in rows if r[0] and r[0] not in VISITED]
    print(f"{len(new)} new countries reachable ({len(rows)} countries in the data)\n")
    print(f"{'Country':<24}{'From':<6}{'To':<22}{'Price':>8}  {'Date':<12}Stops")
    for country, name, price, origin, dest, place, dep, transfers in new[:40]:
        print(f"{(name or country):<24}{origin:<6}{(place or dest)[:20]:<22}{price:>7.0f}€  {dep[:10]:<12}{transfers}")


if __name__ == "__main__":
    main()
