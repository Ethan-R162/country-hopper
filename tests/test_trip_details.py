"""Trip details: day-by-day itinerary, nights per city, country info."""
import csv
from datetime import date

import trip_details as td
from site_ics import plan_to_ics
from test_hostels import TRIP, leg
from visited import AVOID


def place(code):
    return {"CPH": "Copenhagen", "BUD": "Budapest", "VIE": "Vienna"}.get(code, code)


def test_itinerary_has_every_day_and_where_you_sleep():
    days = td.itinerary(TRIP)
    assert [d["day"] for d in days] == [date(2027, 1, d) for d in range(14, 19)]
    # overnight flight: the night of the 14th is spent travelling
    assert [d["night"] for d in days] == [None, "BUD", "BUD", "VIE", None]
    assert [len(d["legs"]) for d in days] == [1, 0, 0, 1, 1]


def test_itinerary_lines():
    lines = td.itinerary_lines(TRIP, place)
    assert lines[0].startswith("Thu 14 Jan: Flight Copenhagen → Budapest, €20 · cached estimate")
    assert lines[0].endswith("night travelling")
    assert "Train/bus Budapest → Vienna, ≈ €20" in lines[3] and lines[3].endswith("night in Vienna")
    assert lines[-1].endswith("home")


def test_flight_times_only_when_known():
    timed = dict(leg("CPH", "BUD", date(2027, 1, 14)), dep="2027-01-14T07:15:00+01:00")
    assert td.leg_time(timed) == "07:15"
    assert td.leg_time(leg("CPH", "BUD", date(2027, 1, 14))) is None
    assert "Budapest 07:15," in td.leg_text(timed, place)


def test_nights_per_city():
    assert td.nights_per_city(TRIP) == [("BUD", 2), ("VIE", 1)]


def test_country_info_file_is_complete_and_sourced():
    rows = list(csv.DictReader(open(td.COUNTRY_INFO_FILE, encoding="utf-8")))
    codes = [r["code"] for r in rows]
    assert len(codes) == len(set(codes)) and not set(codes) & AVOID
    for r in rows:
        assert r["schengen"] in ("yes", "no") and r["currency"]
        assert r["source_url"].startswith("https://") and len(r["last_checked"]) == 10
        assert not r["travel_advice_url"] or r["travel_advice_url"].startswith("https://www.gov.uk/")
    info = td.load_country_info()
    assert td.country_facts("AT", info)["schengen"] and not td.country_facts("GB", info)["schengen"]
    assert td.country_facts("BG", info)["currency"].startswith("EUR")
    assert td.country_facts("ZZ", info) is None


def test_no_visa_claims():
    text = open(td.COUNTRY_INFO_FILE, encoding="utf-8").read().lower()
    assert "visa-free" not in text and "no visa" not in text and "visa required" not in text


def test_ics_has_the_itinerary():
    ics = plan_to_ics([TRIP], place, lambda c: c, lambda *a: "https://example.com", "Separate tickets.")
    flat = ics.replace("\r\n ", "")
    assert "Day by day:" in flat and "night in Vienna" in flat and "check official" in flat.lower()
