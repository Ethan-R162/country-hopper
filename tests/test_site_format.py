"""Text helpers moved out of app.py (no Streamlit needed)."""
from datetime import datetime, timedelta, timezone

import site_format as f


def test_flag_and_small_texts():
    assert f.flag("dk") == "🇩🇰" and f.flag("") == "" and f.flag("D1") == ""
    assert f.nights_text(1) == "1 night" and f.nights_text(3.0) == "3 nights"
    assert f.euros(1234.6) == "€1,235"
    assert f.day_text("2027-01-12") == "Tue 12 Jan"
    assert f.day_text("2027-01-12T06:55:00+01:00") == "Tue 12 Jan 06:55"


def test_data_age_and_updated_text():
    two_days_ago = (datetime.now(timezone.utc) - timedelta(days=2)).isoformat()
    assert 1.9 < f.data_age_days({"exported_at": two_days_ago}) < 2.1
    assert f.data_age_days({}) is None and f.updated_text({}) == ""
    assert f.updated_text({"exported_at": "2026-12-09T23:53:00+00:00"}) == \
        "Flight data updated 10 Dec, 00:53 (Copenhagen time)."


def test_why_text():
    name = {"AL": "Albania", "ME": "Montenegro"}.get
    multi = {"countries": ["AL", "ME"], "alone": {"AL": 200, "ME": 180}, "total": 300}
    assert f.why_text(multi, name) == "💡 2 countries in one go: about €80 less than 2 separate round trips."
    missing = {"countries": ["AL", "ME"], "alone": {"AL": 200}, "total": 300}
    assert f.why_text(missing, name).startswith("💡 Montenegro has no round trip")
    single = {"countries": ["AL"], "alone": {"AL": 100}, "total": 100}
    assert f.why_text(single, name) == "💡 The cheapest round trip to Albania that fits your dates."
    clash = {"countries": ["AL"], "alone": {"AL": 100}, "total": 140}
    assert "clashes with another trip" in f.why_text(clash, name)
