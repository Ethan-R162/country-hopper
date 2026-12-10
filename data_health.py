"""
Data health check: is the flight data complete, fresh and believable, and did the
latest daily run work?

    python data_health.py            # full report
    python data_health.py --summary  # one line, added to fetch.log by daily_fetch.bat

It reads data.db and fetch.log only: no API calls. It checks:
  - coverage per home and month: how many countries and days have flights out of home
  - stale data: calendars for upcoming months not refreshed for STALE_DAYS (the weekly
    schedule plus a day of slack)
  - price outliers: fares far from their route's median (likely bad cached data)
  - failed calls: steps of the latest daily run that exited with an error, Python errors
    in its log, ignav calls that didn't return 200, and the share of empty answers
  - the upload: whether the latest run uploaded site.db to the GitHub Release
"""

import argparse
import re
import sqlite3
import statistics
from collections import defaultdict
from datetime import datetime, timedelta, timezone
from pathlib import Path

from fetch_data import DB_PATH, MONTHS
from homes import HOMES

LOG_FILE = Path(__file__).parent / "fetch.log"
STALE_DAYS = 8         # weekly routes are refreshed every 7 days
WEAK_COUNTRIES = 10    # a month with flights to fewer countries than this is "thin"
LOW, HIGH = 0.2, 6.0   # a fare under 1/5 or over 6x its route's median is an outlier. Cheap ones
                       # matter (the planner picks them; may be stale), dear ones are never picked
MIN_ROUTE_FARES = 5    # need this many fares on a route to judge outliers
EMPTY_WARN = 0.5       # warn if more than half of the last day's calls came back empty


def coverage(conn, home, months=MONTHS):
    """Per month: (month, fares out, fares back, countries reachable, days with a flight out)."""
    ph = ",".join("?" * len(home.airports))
    rows = []
    for month in months:
        out = conn.execute(
            f"""SELECT COUNT(*), COUNT(DISTINCT p.country_code), COUNT(DISTINCT substr(f.departure_at, 1, 10))
                FROM current_fares f LEFT JOIN places p ON p.code = f.destination
                WHERE f.origin_airport IN ({ph}) AND substr(f.departure_at, 1, 7) = ?
                  AND f.departure_at >= date('now')""", (*home.airports, month)).fetchone()
        back = conn.execute(
            f"""SELECT COUNT(*) FROM current_fares
                WHERE destination_airport IN ({ph}) AND substr(departure_at, 1, 7) = ?
                  AND departure_at >= date('now')""", (*home.airports, month)).fetchone()[0]
        rows.append((month, out[0], back, out[1], out[2]))
    return rows


def homes_with_data(conn):
    """Homes in homes.py that have any fares in data.db (ready or not)."""
    found = []
    for home in HOMES.values():
        ph = ",".join("?" * len(home.airports))
        if conn.execute(f"SELECT 1 FROM fares WHERE origin_airport IN ({ph}) LIMIT 1",
                        home.airports).fetchone():
            found.append(home)
    return found


def stale_calls(conn, now=None, days=STALE_DAYS):
    """Calendars for upcoming months last fetched more than `days` ago: [(kind, origin,
    destination, month, fetched_at)], oldest first."""
    now = now or datetime.now(timezone.utc)
    cutoff = (now - timedelta(days=days)).isoformat()
    this_month = now.strftime("%Y-%m")
    return conn.execute(
        """SELECT kind, origin, destination, month, fetched_at FROM fetch_log
           WHERE kind IN ('calendar', 'dates') AND month >= ? AND fetched_at < ?
           ORDER BY fetched_at""", (this_month, cutoff)).fetchall()


def price_outliers(conn, low=LOW, high=HIGH):
    """Upcoming fares far from their route's median: [(origin, destination, day, price, median)]."""
    by_route = defaultdict(list)
    for o, d, dep, price in conn.execute(
            """SELECT origin, destination, substr(departure_at, 1, 10), price FROM current_fares
               WHERE departure_at >= date('now') AND price IS NOT NULL"""):
        by_route[(o, d)].append((dep, price))
    found = []
    for (o, d), fares in by_route.items():
        if len(fares) < MIN_ROUTE_FARES:
            continue
        med = statistics.median(p for _, p in fares)
        for dep, price in fares:
            if price <= 0 or price < low * med or price > high * med:
                found.append((o, d, dep, price, med))
    return sorted(found, key=lambda r: r[3] / r[4] if r[4] else 0)


def last_run(log_text):
    """The latest daily run's part of fetch.log (from its last '=====' header), or ''."""
    starts = [m.start() for m in re.finditer(r"^===== ", log_text, re.M)]
    return log_text[starts[-1]:] if starts else ""


def run_problems(run_text):
    """Steps of a run that exited with an error, and how many Python errors it logged."""
    failed = [m.group(1) or "fetch" for m in re.finditer(r"^(?:(\w+) )?exit code ([1-9]\d*)", run_text, re.M)]
    errors = len(re.findall(r"^Traceback \(most recent call last\)", run_text, re.M))
    return failed, errors


def upload_ok(run_text):
    """True if the run uploaded site.db, False if it tried and failed, None if no export ran."""
    if "Uploaded site.db" in run_text:
        return True
    return False if "export exit code" in run_text else None


def failed_ignav(conn, now=None, days=7):
    now = now or datetime.now(timezone.utc)
    try:
        return conn.execute("SELECT COUNT(*) FROM ignav_usage WHERE status != 200 AND called_at >= ?",
                            ((now - timedelta(days=days)).isoformat(),)).fetchone()[0]
    except sqlite3.OperationalError:  # no ignav table yet
        return 0


def empty_share(conn, now=None):
    """(empty answers, calls) among the API calls of the last 24 hours."""
    now = now or datetime.now(timezone.utc)
    since = (now - timedelta(days=1)).isoformat()
    n, empty = conn.execute("SELECT COUNT(*), COALESCE(SUM(fares = 0), 0) FROM fetch_log "
                            "WHERE fetched_at >= ? AND kind IN ('calendar', 'dates')",
                            (since,)).fetchone()
    return empty, n


def check(conn, log_text):
    """Everything, as one dict (used by both the report and the summary line)."""
    run = last_run(log_text)
    failed_steps, py_errors = run_problems(run)
    empty, calls = empty_share(conn)
    homes = {h.key: coverage(conn, h) for h in homes_with_data(conn)}
    return {"homes": homes, "stale": stale_calls(conn), "outliers": price_outliers(conn),
            "failed_steps": failed_steps, "py_errors": py_errors, "ignav_failed": failed_ignav(conn),
            "empty": empty, "calls": calls, "upload": upload_ok(run)}


def thin_months(rows):
    return [r[0] for r in rows if r[3] < WEAK_COUNTRIES]


def cheap_dear(outliers):
    cheap = sum(1 for r in outliers if r[3] < r[4])
    return f"{cheap} cheap, {len(outliers) - cheap} dear"


def summary(h, now=None):
    """One line for fetch.log."""
    now = now or datetime.now()
    parts = []
    for key, rows in h["homes"].items():
        if not HOMES[key].ready:  # e.g. Berlin as a link city only: in the full report
            continue
        thin = thin_months(rows)
        best = max((r[3] for r in rows), default=0)
        parts.append(f"{key} {len(rows) - len(thin)}/{len(rows)} months ok, up to {best} countries"
                     + (f" (thin: {', '.join(thin)})" if thin else ""))
    problems = h["failed_steps"] + ([f"{h['py_errors']} errors"] if h["py_errors"] else [])
    if h["ignav_failed"]:
        problems.append(f"{h['ignav_failed']} ignav")
    upload = {True: "OK", False: "FAILED", None: "not run"}[h["upload"]]
    empty = f"{h['empty']}/{h['calls']}" if h["calls"] else "no calls"
    return (f"[health {now:%Y-%m-%d %H:%M}] {'; '.join(parts)} | stale {len(h['stale'])} | "
            f"outliers {cheap_dear(h['outliers'])} | failed: {', '.join(problems) or 'none'} | "
            f"empty answers {empty} | upload {upload}")


def report(h):
    lines = ["DATA HEALTH", ""]
    for key, rows in h["homes"].items():
        lines.append(f"Coverage from {HOMES[key].name} ({key}{'' if HOMES[key].ready else ', not on the site'}):")
        lines.append(f"  {'month':8} {'out':>6} {'back':>6} {'countries':>9} {'days':>5}")
        for month, out, back, n_countries, days in rows:
            flag = "  <- thin" if n_countries < WEAK_COUNTRIES else ""
            lines.append(f"  {month:8} {out:6} {back:6} {n_countries:9} {days:5}{flag}")
        lines.append("")
    lines.append(f"Stale calendars (upcoming months, not refreshed for {STALE_DAYS}+ days): {len(h['stale'])}")
    for kind, o, d, month, at in h["stale"][:5]:
        lines.append(f"  {kind} {o}->{d} {month}, last fetched {at[:10]}")
    lines.append(f"Price outliers (under {LOW:g}x or over {HIGH:g}x the route's median): {cheap_dear(h['outliers'])}")
    for o, d, day, price, med in h["outliers"][:3] + h["outliers"][-3:] if len(h["outliers"]) > 6 else h["outliers"]:
        lines.append(f"  {o}->{d} {day}: €{price:.0f} (median €{med:.0f})")
    lines.append(f"Latest daily run: failed steps {h['failed_steps'] or 'none'}, Python errors {h['py_errors']}")
    lines.append(f"ignav calls without a 200 in the last 7 days: {h['ignav_failed']}")
    if h["calls"]:
        share = h["empty"] / h["calls"]
        lines.append(f"Empty answers in the last 24 h: {h['empty']} of {h['calls']} calls ({share:.0%})"
                     + ("  <- unusually many" if share > EMPTY_WARN else ""))
    lines.append(f"Upload of site.db: {({True: 'OK', False: 'FAILED', None: 'no export in the latest run'})[h['upload']]}")
    return "\n".join(lines)


def main():
    p = argparse.ArgumentParser(description="Check the flight data and the latest daily run.")
    p.add_argument("--summary", action="store_true", help="one line, for fetch.log")
    args = p.parse_args()
    log_text = LOG_FILE.read_text(encoding="utf-8", errors="replace") if LOG_FILE.exists() else ""
    conn = sqlite3.connect(f"file:{Path(DB_PATH).as_posix()}?mode=ro", uri=True)
    h = check(conn, log_text)
    print(summary(h) if args.summary else report(h))


if __name__ == "__main__":
    main()
