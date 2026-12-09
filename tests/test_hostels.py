"""'Find a hostel' links: right city, right dates, and the same links in the .ics file."""
from datetime import date
from urllib.parse import parse_qs, urlparse

import pytest

from hostels import hostel_link, slug, stays
from site_ics import plan_to_ics

D1, D2 = date(2027, 1, 14), date(2027, 1, 17)


def test_slug():
    assert slug("Kraków") == "krakow"
    assert slug("Cluj-Napoca") == "cluj-napoca"
    assert slug("New York") == "new-york"
    assert slug("Newcastle upon Tyne") == "newcastle-upon-tyne"


def test_hostelworld_city_page():
    assert (hostel_link("hostelworld", "Budapest", "HU", "Hungary", D1, D2)
            == "https://www.hostelworld.com/hostels/europe/hungary/budapest/")
    # overrides: Hostelworld's own country names and continents
    assert "/europe/turkey/istanbul/" in hostel_link("hostelworld", "Istanbul", "TR", "Turkiye", D1, D2)
    assert "/europe/england/london/" in hostel_link("hostelworld", "London", "GB", "United Kingdom", D1, D2)
    assert "/north-america/usa/new-york/" in hostel_link("hostelworld", "New York", "US",
                                                         "United States", D1, D2)
    assert "/europe/kosovo/pristina/" in hostel_link("hostelworld", "Pristina", "XK", "Kosovo", D1, D2)


def test_booking_has_city_and_dates():
    url = hostel_link("booking", "Pristina", "XK", "Kosovo", D1, D2)
    q = parse_qs(urlparse(url).query)
    assert url.startswith("https://www.booking.com/searchresults.html?")
    assert q["ss"] == ["Pristina, Kosovo"]
    assert q["checkin"] == ["2027-01-14"] and q["checkout"] == ["2027-01-17"]
    assert q["group_adults"] == ["1"] and q["no_rooms"] == ["1"]


def test_unknown_site():
    with pytest.raises(ValueError):
        hostel_link("airbnb", "Rome", "IT", "Italy", D1, D2)


def leg(frm, to, dep, arr=None, kind="flight"):
    return {"kind": kind, "from": frm, "to": to, "dep": dep.isoformat(), "dep_day": dep,
            "arr_day": arr or dep, "price": 20, "link": None, "label": "cached estimate"}


TRIP = {  # CPH -> BUD (overnight, lands the 15th) -> train -> VIE -> CPH
    "stops": [{"city": "BUD", "country": "HU", "nights": 2}, {"city": "VIE", "country": "AT", "nights": 1}],
    "legs": [leg("CPH", "BUD", date(2027, 1, 14), date(2027, 1, 15)),
             leg("BUD", "VIE", date(2027, 1, 17), kind="ground"),
             leg("VIE", "CPH", date(2027, 1, 18))],
    "countries": ["HU", "AT"], "first_day": date(2027, 1, 14), "last_day": date(2027, 1, 18),
    "nights": 3, "flight_cost": 40, "ground_cost": 20, "stay_cost": 180, "total": 240,
}


def test_stays_follow_the_legs():
    assert stays(TRIP) == [("BUD", "HU", date(2027, 1, 15), date(2027, 1, 17)),   # checks in on arrival
                           ("VIE", "AT", date(2027, 1, 17), date(2027, 1, 18))]


def test_ics_has_hostel_links():
    def links(trip):
        return [(c, a, b, f"https://hw/{c}", f"https://bk/{c}") for c, _k, a, b in stays(trip)]

    ics = plan_to_ics([TRIP], lambda c: c, lambda c: c, lambda *a: "https://example.com/flight",
                      "Separate tickets.", links)
    unfolded = ics.replace("\r\n ", "")
    assert "Find a hostel in BUD (15 Jan to 17 Jan): Hostelworld https://hw/BUD" in unfolded
    assert "Booking.com https://bk/VIE" in unfolded
    assert "rough daily budgets\\, not hostel prices" in unfolded
