"""
Build site.db (the website's read-only data) and upload it to GitHub.

Runs on YOUR computer after the daily fetch (daily_fetch.bat does this):
    python export_site_db.py              # build site.db and upload it
    python export_site_db.py --no-upload  # only build it (for testing the site locally)

site.db holds only what the website reads:
    current_fares  upcoming fares, Aviasales and ignav already merged (a table, not a view)
    places         the cities/airports those fares use
    countries      all countries (for the "visited" picker)
    meta           when it was exported

It's uploaded as the file "site.db" on a GitHub Release called "data-latest",
replacing the previous copy (so the git history doesn't grow). The website
downloads it from there. Uploading needs GITHUB_TOKEN in .env: a fine-grained
token for this repo only, with "Contents: read and write".
"""

import argparse
import csv
import os
import re
import sqlite3
import subprocess
from datetime import datetime, timezone
from pathlib import Path

import requests

from fetch_data import DB_PATH, create_tables  # also loads .env

SITE_DB = Path("site.db")
RELEASE_TAG = "data-latest"
ASSET_NAME = "site.db"
MIN_UPLOAD_FARES = 1000  # never replace the website's data with a nearly empty file


def build(path=SITE_DB):
    if not Path(DB_PATH).exists():
        raise SystemExit(f"No {DB_PATH} here ({Path.cwd()}). Run fetch_data.py first, "
                         "from the project folder.")
    src = sqlite3.connect(DB_PATH)
    create_tables(src)  # make sure the current_fares view is up to date
    src.close()

    if path.exists():
        path.unlink()
    out = sqlite3.connect(path)
    out.execute(f"ATTACH DATABASE '{DB_PATH}' AS src")
    out.executescript(
        """
        CREATE TABLE current_fares AS
            SELECT * FROM src.current_fares WHERE departure_at >= date('now');
        CREATE TABLE countries AS SELECT * FROM src.countries;
        CREATE TABLE places AS
            SELECT * FROM src.places WHERE code IN (
                SELECT origin FROM current_fares UNION SELECT destination FROM current_fares
                UNION SELECT origin_airport FROM current_fares
                UNION SELECT destination_airport FROM current_fares);
        CREATE TABLE country_points AS                -- for the map: dots on small countries
            SELECT country_code, AVG(lat) AS lat, AVG(lon) AS lon FROM src.places
            WHERE kind = 'city' AND lat IS NOT NULL GROUP BY country_code;
        CREATE INDEX fares_route ON current_fares (origin, destination, departure_at);
        CREATE INDEX fares_origin_airport ON current_fares (origin_airport);
        CREATE INDEX places_code ON places (code);
        CREATE TABLE meta (key TEXT PRIMARY KEY, value TEXT);
        """
    )
    # Cities only reachable by train/bus (ground_links.csv) need their country too.
    with open(Path(__file__).with_name("ground_links.csv"), newline="", encoding="utf-8") as f:
        ground = {row[k].strip() for row in csv.DictReader(f) for k in ("from_city", "to_city")}
    out.execute("INSERT INTO places SELECT * FROM src.places WHERE kind = 'city' AND code IN (%s) "
                "AND code NOT IN (SELECT code FROM places)" % ",".join("?" * len(ground)), sorted(ground))
    known = {r[0] for r in out.execute("SELECT code FROM places")}
    if ground - known:
        print(f"Warning: ground_links.csv has city codes not in places (rows ignored on the map "
              f"and in trip names): {', '.join(sorted(ground - known))}")
    n = out.execute("SELECT COUNT(*) FROM current_fares").fetchone()[0]
    out.executemany("INSERT INTO meta VALUES (?, ?)", [
        ("exported_at", datetime.now(timezone.utc).isoformat()),
        ("fares", str(n)),
    ])
    out.commit()
    out.execute("DETACH DATABASE src")
    out.executemany("INSERT INTO meta VALUES (?, ?)", example_plans(out))
    out.commit()
    out.execute("VACUUM")
    out.close()
    print(f"Built {path}: {n} fares, {path.stat().st_size / 1e6:.1f} MB")
    return path


EXAMPLE_BUDGET = 1500


def example_plans(conn):
    """The website's headline example ("€1,500 -> 16 new countries"), per ready home: the
    typical user's plan, worked out here at full speed so visitors never wait for it.
    Returns meta rows ("example_CPH", "1500|16|6"): budget | new countries | trips."""
    from datetime import date, timedelta
    from homes import site_homes
    from maximizer import MONTHS, last_day_of, plan_trips
    rows = []
    for home in site_homes(conn):
        r = plan_trips(conn, set(home.countries), EXAMPLE_BUDGET, date.today() + timedelta(days=1),
                       last_day_of(MONTHS[-1]), time_limit=20, origins=home.airports)
        n = sum(len(t["countries"]) for t in r["plan"])
        if n:
            rows.append((f"example_{home.key}", f"{EXAMPLE_BUDGET}|{n}|{len(r['plan'])}"))
            print(f"Example for the website: {home.name}, €{EXAMPLE_BUDGET} -> {n} new countries")
    return rows


def repo_slug():
    """'owner/name' from the git remote, e.g. Ethan-R162/country-hopper."""
    url = subprocess.run(["git", "remote", "get-url", "origin"], capture_output=True, text=True).stdout
    m = re.search(r"github\.com[:/](.+?)(?:\.git)?\s*$", url)
    if not m:
        raise SystemExit(f"Couldn't read the GitHub repo from the git remote: {url!r}")
    return m.group(1)


def upload(path, token):
    """Replace site.db on the 'data-latest' release (creating the release if needed)."""
    api = f"https://api.github.com/repos/{repo_slug()}"
    headers = {"Authorization": f"Bearer {token}", "Accept": "application/vnd.github+json"}

    r = requests.get(f"{api}/releases/tags/{RELEASE_TAG}", headers=headers, timeout=30)
    if r.status_code == 404:
        r = requests.post(f"{api}/releases", headers=headers, timeout=30, json={
            "tag_name": RELEASE_TAG, "name": "Website data (latest)", "make_latest": "false",
            "body": "site.db for the website. Replaced automatically by export_site_db.py."})
    r.raise_for_status()
    release = r.json()

    for asset in release.get("assets", []):
        if asset["name"] == ASSET_NAME:
            requests.delete(f"{api}/releases/assets/{asset['id']}", headers=headers, timeout=30).raise_for_status()

    upload_url = release["upload_url"].split("{")[0]
    with open(path, "rb") as f:
        r = requests.post(upload_url, params={"name": ASSET_NAME}, data=f, timeout=120,
                          headers={**headers, "Content-Type": "application/octet-stream"})
    r.raise_for_status()
    print(f"Uploaded {ASSET_NAME} to release '{RELEASE_TAG}': {r.json()['browser_download_url']}")


def main():
    p = argparse.ArgumentParser(description="Build site.db and upload it for the website.")
    p.add_argument("--no-upload", action="store_true", help="only build site.db")
    args = p.parse_args()

    path = build()
    if args.no_upload:
        return
    conn = sqlite3.connect(path)
    n = int(dict(conn.execute("SELECT key, value FROM meta").fetchall())["fares"])
    conn.close()
    if n < MIN_UPLOAD_FARES:
        raise SystemExit(f"Only {n} upcoming fares in {path}: not uploading, so the website keeps "
                         f"its current data. Check that fetch_data.py ran (at least "
                         f"{MIN_UPLOAD_FARES} fares needed).")
    token = os.environ.get("GITHUB_TOKEN")
    if not token:
        print("No GITHUB_TOKEN in .env, so site.db was built but not uploaded.")
        return
    upload(path, token)


if __name__ == "__main__":
    main()
