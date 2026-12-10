"""Shareable plan links: inputs -> URL -> inputs, and broken or hostile links are cleaned up."""

from datetime import date

import share
from share import decode, encode

FIRST, LAST = date(2027, 1, 1), date(2027, 5, 31)
COUNTRIES = {"DK", "SE", "FR", "DE", "XK"}


def test_round_trip():
    state = {"visited": ["DK", "SE", "XK"], "budget": 1500, "window": (date(2027, 1, 10), date(2027, 4, 30)),
             "nights": (2, 8), "per_trip": 3, "min_country": 1, "depart_days": ["Thu", "Fri", "Sat"],
             "return_days": ["Sun", "Mon"], "never_days": [],
             "blocked": [(date(2027, 3, 15), date(2027, 3, 22))]}
    back = decode(encode(state), COUNTRIES, FIRST, LAST)
    assert back.pop("go") is True
    assert back.pop("blocked") == state.pop("blocked")
    state.pop("never_days")  # empty lists aren't put in the link
    assert back == {**state, "return_days": ["Mon", "Sun"]}  # days come back in week order


def test_bad_values_are_cleaned():
    params = {"v": "fr,ZZ,ru", "b": "999999", "d": "2026-01-01_2030-01-01", "n": "9-0",
              "c": "7", "mc": "0", "dep": "thursday,funday", "busy": "2027-02-01_2027-02-03,2031-01-01_2031-01-02"}
    s = decode(params, COUNTRIES, FIRST, LAST)
    assert s["visited"] == ["FR"]                      # unknown and avoided codes dropped
    assert s["budget"] == 20000                        # clamped
    assert s["window"] == (FIRST, LAST)                # kept inside the data
    assert s["nights"] == (1, 9)
    assert s["per_trip"] == 3 and s["min_country"] == 1
    assert s["depart_days"] == ["Thu"]
    assert s["blocked"] == [(date(2027, 2, 1), date(2027, 2, 3))]
    assert s["go"] is False


def test_broken_link_keeps_what_was_valid():
    s = decode({"b": "800", "d": "not-a-date"}, COUNTRIES, FIRST, LAST)
    assert s["budget"] == 800 and "window" not in s


def test_home_param():
    state = {"home": "CPH", "visited": ["DK"], "budget": 900, "window": (FIRST, LAST),
             "nights": (2, 4), "per_trip": 1, "min_country": 1}
    params = encode(state)
    assert params["h"] == "CPH"
    assert decode(params, COUNTRIES, FIRST, LAST, homes={"CPH"})["home"] == "CPH"
    assert "home" not in decode({"h": "xyz"}, COUNTRIES, FIRST, LAST, homes={"CPH"})
    assert "home" not in decode({"h": "BER"}, COUNTRIES, FIRST, LAST, homes={"CPH"})  # not offered


def test_saved_plan_round_trip():
    from datetime import timedelta
    day = date.today() - timedelta(days=3)
    params = share.saved_params(1442.4, ["FR", "AT", "HU"], day)
    assert params == {"st": "1442", "sd": f"{day:%Y-%m-%d}", "sc": "AT,FR,HU"}
    state = share.decode(params, {"FR", "AT", "HU", "DE"}, date(2027, 1, 1), date(2027, 5, 31))
    assert state["saved"] == {"total": 1442, "date": day, "countries": ["AT", "FR", "HU"]}


def test_saved_plan_never_trusts_the_url():
    window = (date(2027, 1, 1), date(2027, 5, 31))
    future = share.decode({"st": "100", "sd": "2999-01-01"}, {"FR"}, *window)
    assert "saved" not in future
    junk = share.decode({"st": "abc", "sd": "2026-01-01"}, {"FR"}, *window)
    assert "saved" not in junk
    odd = share.decode({"st": "100", "sd": "2026-01-01", "sc": "FR,ZZ,<b>"}, {"FR"}, *window)
    assert odd["saved"]["countries"] == ["FR"]


def test_price_change():
    saved = {"total": 1442, "date": date(2026, 12, 8), "countries": ["AT", "FR", "HU"]}
    change = share.price_change(saved, 1398.2, ["AT", "HU", "PL"])
    assert change == {"diff": -44, "added": ["PL"], "dropped": ["FR"]}
