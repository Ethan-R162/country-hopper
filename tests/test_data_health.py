"""Data health check: coverage, stale calendars, outliers, the daily log and the upload."""
import sqlite3
from datetime import datetime, timedelta, timezone

import data_health as dh
from homes import HOMES
from site_about import coverage_note

NOW = datetime(2026, 12, 9, 12, tzinfo=timezone.utc)


def make_db():
    conn = sqlite3.connect(":memory:")
    conn.executescript("""
        CREATE TABLE places (code TEXT, name TEXT, country_code TEXT, kind TEXT);
        CREATE TABLE current_fares (origin TEXT, origin_airport TEXT, destination TEXT,
            destination_airport TEXT, departure_at TEXT, price REAL);
        CREATE TABLE fares AS SELECT * FROM current_fares;
        CREATE TABLE fetch_log (kind TEXT, origin TEXT, destination TEXT, month TEXT, market TEXT,
            fares INTEGER, fetched_at TEXT);
        INSERT INTO places VALUES ('PRG', 'Prague', 'CZ', 'city'), ('BUD', 'Budapest', 'HU', 'city');
    """)
    return conn


def test_coverage_counts_countries_and_days():
    conn = make_db()
    future = (datetime.now() + timedelta(days=40)).strftime("%Y-%m")
    rows = [("CPH", "CPH", "PRG", "PRG", f"{future}-0{d}T10:00", 50) for d in (1, 2)]
    rows += [("CPH", "CPH", "BUD", "BUD", f"{future}-03T10:00", 60), ("PRG", "PRG", "CPH", "CPH", f"{future}-05", 40)]
    conn.executemany("INSERT INTO current_fares VALUES (?,?,?,?,?,?)", rows)
    conn.execute("INSERT INTO fares SELECT * FROM current_fares")
    (month, out, back, n_countries, days), = dh.coverage(conn, HOMES["CPH"], [future])
    assert (out, back, n_countries, days) == (3, 1, 2, 3)
    assert [h.key for h in dh.homes_with_data(conn)] == ["CPH"]


def test_stale_calls_only_upcoming_months():
    conn = make_db()
    old = (NOW - timedelta(days=10)).isoformat()
    conn.executemany("INSERT INTO fetch_log VALUES (?,?,?,?,?,?,?)", [
        ("calendar", "CPH", "PRG", "2027-01", "dk", 5, old),            # stale
        ("calendar", "CPH", "BUD", "2026-11", "dk", 5, old),            # past month: ignored
        ("calendar", "CPH", "VIE", "2027-01", "dk", 5, NOW.isoformat()),  # fresh
    ])
    assert [r[2] for r in dh.stale_calls(conn, NOW)] == ["PRG"]


def test_outliers():
    conn = make_db()
    future = (datetime.now() + timedelta(days=40)).strftime("%Y-%m")
    prices = [50, 52, 48, 55, 51, 5, 900]
    conn.executemany("INSERT INTO current_fares VALUES (?,?,?,?,?,?)",
                     [("CPH", "CPH", "PRG", "PRG", f"{future}-{i + 1:02d}", p) for i, p in enumerate(prices)])
    found = dh.price_outliers(conn)
    assert sorted(r[3] for r in found) == [5, 900]
    assert dh.cheap_dear(found) == "1 cheap, 1 dear"


LOG = """===== Mon 12/07/2026 =====
exit code 0
links exit code 1
Uploaded site.db to release
===== Wed 12/09/2026 15:38 =====
exit code 0
stockholm exit code 2
Traceback (most recent call last):
export exit code 1
"""


def test_log_parsing_uses_the_latest_run_only():
    run = dh.last_run(LOG)
    assert run.startswith("===== Wed")
    assert dh.run_problems(run) == (["stockholm", "export"], 1)
    assert dh.upload_ok(run) is False
    assert dh.upload_ok(dh.last_run("===== x\nexit code 0\nUploaded site.db\nexport exit code 0")) is True
    assert dh.upload_ok("") is None


def test_summary_line_mentions_everything():
    h = {"homes": {"CPH": [("2027-01", 10, 10, 25, 30), ("2027-02", 1, 1, 3, 2)]}, "stale": [],
         "outliers": [], "failed_steps": ["links"], "py_errors": 0, "ignav_failed": 0,
         "empty": 4, "calls": 100, "upload": True}
    line = dh.summary(h, datetime(2026, 12, 9, 15, 46))
    assert line.startswith("[health 2026-12-09 15:46] CPH 1/2 months ok, up to 25 countries (thin: 2027-02)")
    assert "failed: links" in line and "empty answers 4/100" in line and line.endswith("upload OK")


def test_coverage_note():
    note = coverage_note([("Copenhagen / Malmö", 30)], ("2026-12", "2027-05"), "2026-12-09")
    assert "flights to 30 countries" in note and "Dec 2026 to May 2027" in note and "2026-12-09" in note
    assert coverage_note([], ("2026-12", "2027-05"), "x") == ""
