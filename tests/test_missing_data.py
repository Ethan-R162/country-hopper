"""Missing or broken data gives a clear message, not a crash deep inside."""
import pytest

import maximizer as m
import site_data


def test_costs_missing_file_uses_defaults(tmp_path):
    assert m.load_daily_costs(tmp_path / "nope.csv") == {}


def test_costs_bad_row_names_the_line(tmp_path):
    path = tmp_path / "costs.csv"
    path.write_text("country_code,daily_eur\nFR,70\nDE,lots\n", encoding="utf-8")
    with pytest.raises(ValueError, match="line 3"):
        m.load_daily_costs(path)


def test_real_costs_file_loads():
    costs = m.load_daily_costs()
    assert costs and all(v > 0 for v in costs.values())


def test_site_local_db_missing(monkeypatch, tmp_path):
    monkeypatch.setattr(site_data, "LOCAL", str(tmp_path / "site.db"))
    with pytest.raises(site_data.DataUnavailable, match="export_site_db.py"):
        site_data.db_path()


def test_site_download_fails_without_cache(monkeypatch, tmp_path):
    monkeypatch.setattr(site_data, "LOCAL", None)
    monkeypatch.setattr(site_data, "CACHE", tmp_path / "cache.db")

    def fail(*args, **kwargs):
        raise site_data.requests.ConnectionError("offline")

    monkeypatch.setattr(site_data.requests, "get", fail)
    with pytest.raises(site_data.DataUnavailable, match="try again"):
        site_data.db_path()


def test_site_download_fails_keeps_old_copy(monkeypatch, tmp_path):
    cache = tmp_path / "cache.db"
    cache.write_bytes(b"old")
    old = cache.stat().st_mtime - 7 * 3600  # older than REFRESH_HOURS
    import os
    os.utime(cache, (old, old))
    monkeypatch.setattr(site_data, "LOCAL", None)
    monkeypatch.setattr(site_data, "CACHE", cache)
    monkeypatch.setattr(site_data.requests, "get",
                        lambda *a, **k: (_ for _ in ()).throw(site_data.requests.Timeout()))
    assert site_data.db_path() == cache


def test_legs_read_once_per_file_and_reread_after_new_data(monkeypatch, tmp_path):
    """Flights are read once per site.db file (shared by the warm-up and all visitors)."""
    import os
    import sqlite3
    calls = []
    monkeypatch.setattr(m, "load_legs", lambda conn, minutes, origins: calls.append(origins) or ([], [], []))
    path = tmp_path / "site.db"
    sqlite3.connect(path).close()
    site_data.legs_for(path, ("CPH", "MMX"))
    site_data.legs_for(path, ["CPH", "MMX"])  # same home: no second read
    site_data.legs_for(path, ("ARN", "NYO"))
    assert calls == [("CPH", "MMX"), ("ARN", "NYO")]
    st = path.stat()
    os.utime(path, ns=(st.st_atime_ns, st.st_mtime_ns + 10**9))  # a newer download
    site_data.legs_for(path, ("CPH", "MMX"))
    assert len(calls) == 3
    assert len(site_data._legs) == 1  # the old file's legs were dropped


def test_warm_up_never_raises(monkeypatch):
    import run_site
    monkeypatch.setattr(site_data, "db_path", lambda: (_ for _ in ()).throw(site_data.DataUnavailable("offline")))
    run_site.warm_up()  # prints "warm-up skipped", doesn't crash the server
