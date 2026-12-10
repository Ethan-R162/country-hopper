"""Home airports (homes.py): choosing a home changes where trips start and what counts as visited."""
from datetime import timedelta

import pytest

import maximizer as m
from explore import cheapest_new_countries
from homes import DEFAULT_HOME, HOMES, get_home, site_homes
from visited import TYPICAL_VISITED, VISITED, visited_set
from tests.test_core import MON, day, fixture_db


def berlin_db():
    """CPH and BER both fly to AAA (country XA); BER also flies to CPH (Denmark)."""
    conn = fixture_db([
        ("CPH", "AAA", day(0), 30), ("AAA", "CPH", day(3), 30),
        ("BER", "AAA", day(0), 20), ("AAA", "BER", day(3), 20),
        ("BER", "CPH", day(10), 25), ("CPH", "BER", day(13), 25),
    ])
    conn.execute("INSERT INTO places VALUES ('BER', 'Berlin', 'DE', 'city', 'BER', 0, 0)")
    conn.execute("CREATE TABLE countries (code TEXT, name TEXT)")
    return conn


def test_get_home():
    assert get_home() is HOMES[DEFAULT_HOME]
    assert get_home("ber").airports == ("BER",)
    with pytest.raises(ValueError, match="Unknown home 'XYZ'"):
        get_home("xyz")


def test_default_home_matches_old_settings():
    home = get_home()
    assert home.airports == ("CPH", "MMX") and home.ready
    assert home.countries == TYPICAL_VISITED


def test_visited_set_uses_home_countries():
    assert visited_set(True, {"DE"}) == {"DE"}              # typical Berlin user
    assert visited_set(True) == TYPICAL_VISITED             # default home
    assert visited_set(False, {"DE"}) == set(VISITED) | {"DE"}


def test_site_offers_only_ready_homes_with_fares():
    conn = berlin_db()
    # BER has fares and is ready (fetched daily since 9 Dec 2026): offered
    assert [h.key for h in site_homes(conn)] == ["CPH", "BER"]
    # AMS has a fare, but isn't ready (not fetched daily): not offered
    conn.execute("INSERT INTO current_fares (origin, origin_airport, destination, destination_airport, "
                 "departure_at, price) VALUES ('AMS', 'AMS', 'AAA', 'AAA', ?, 30)", (day(1).isoformat(),))
    assert [h.key for h in site_homes(conn)] == ["CPH", "BER"]
    empty = fixture_db([])
    assert site_homes(empty) == []


def test_cheapest_from_another_home():
    conn = berlin_db()
    rows = cheapest_new_countries(conn, {"DE"}, origins=("BER",))
    assert {r["country"]: r["price"] for r in rows} == {"XA": 20, "DK": 25}  # Denmark is new from Berlin
    rows = cheapest_new_countries(conn, {"DK", "SE"})                          # default home
    assert {r["country"]: r["price"] for r in rows} == {"XA": 30, "DE": 25}   # Germany is new from CPH


def test_plan_from_another_home():
    conn = berlin_db()
    r = m.plan_trips(conn, {"DE"}, 2000, MON - timedelta(days=1), MON + timedelta(days=30),
                     countries_per_trip=1, gap_days=0, time_limit=5, origins=("BER",))
    assert sorted(c for t in r["plan"] for c in t["countries"]) == ["DK", "XA"]
    first = r["plan"][0]
    assert first["legs"][0]["from"] == "BER" and first["legs"][-1]["to"] == "BER"


def test_no_data_for_home_gives_no_candidates():
    conn = berlin_db()
    r = m.plan_trips(conn, {"NL"}, 2000, MON - timedelta(days=1), MON + timedelta(days=30),
                     countries_per_trip=1, time_limit=5, origins=("AMS",))
    assert r["candidates"] == 0 and r["plan"] == []


def test_stockholm_offered_once_it_has_fares():
    conn = berlin_db()
    conn.execute("INSERT INTO current_fares (origin, origin_airport, destination, destination_airport, "
                 "departure_at, price) VALUES ('STO', 'ARN', 'AAA', 'AAA', ?, 30)", (day(1).isoformat(),))
    assert [h.key for h in site_homes(conn)] == ["CPH", "STO", "BER"]
