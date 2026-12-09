"""
"Find a hostel" links for each stop of a trip: Hostelworld (main) and Booking.com (second).

All links are built by hostel_link(), so switching to affiliate links later is one change.

- Booking.com takes the city and the check-in/check-out dates in the URL
  (searchresults.html?ss=...&checkin=...&checkout=...).
- Hostelworld only takes dates on its search page, and that needs Hostelworld's own
  numeric city ID (/pwa/s?...&id=50&from=...&to=...), which we don't have. So we link to
  the city page (/hostels/europe/hungary/budapest/), where you pick the dates.
  The city-page path is built from the continent, country and city names; a few
  countries need overrides (below), checked by opening every link once (Dec 2026).
"""

import unicodedata
from urllib.parse import urlencode

HOSTELWORLD = "https://www.hostelworld.com"
BOOKING = "https://www.booking.com"

# Hostelworld's continent for countries outside Europe (everything else is "europe").
CONTINENT = {
    "US": "north-america", "CA": "north-america", "MX": "central-america",
    "MA": "africa", "EG": "africa", "TN": "africa",
    "IL": "asia", "JO": "asia", "AE": "asia", "QA": "asia",
}
# Hostelworld's country name where it differs from our countries table.
COUNTRY_SLUG = {
    "TR": "turkey", "US": "usa", "CZ": "czech-republic", "MK": "macedonia",
    "GB": "england", "BA": "bosnia-and-herzegovina",
}


def slug(text):
    """'Kraków' -> 'krakow', 'Cluj-Napoca' -> 'cluj-napoca', 'New York' -> 'new-york'."""
    plain = unicodedata.normalize("NFKD", text).encode("ascii", "ignore").decode()
    return "-".join("".join(c if c.isalnum() else " " for c in plain.lower()).split())


def hostel_link(site, city, country_code, country_name, check_in, check_out):
    """URL to find a hostel in `city` for the nights check_in -> check_out (dates).

    site: "hostelworld" (city page: no dates, see the module notes) or "booking"
    (city and dates prefilled, 1 adult, 1 room).

    TODO(affiliate): these are plain links and earn NO commission. When the Hostelworld
    and Booking.com programs are joined in Travelpayouts, wrap the URL here the same way
    as partner_link() in fetch_data.py (one place for every link on the site and in the
    .ics file).
    """
    if site == "hostelworld":
        continent = CONTINENT.get(country_code, "europe")
        country = COUNTRY_SLUG.get(country_code) or slug(country_name or country_code)
        return f"{HOSTELWORLD}/hostels/{continent}/{country}/{slug(city)}/"
    if site == "booking":
        params = {"ss": f"{city}, {country_name}" if country_name else city,
                  "checkin": check_in.isoformat(), "checkout": check_out.isoformat(),
                  "group_adults": 1, "no_rooms": 1, "group_children": 0}
        return f"{BOOKING}/searchresults.html?{urlencode(params)}"
    raise ValueError(f"unknown hostel site {site!r}")


def stays(trip):
    """(city, country, check_in, check_out) for each stop of a trip, in order.

    trip["legs"][i] arrives at stop i and trip["legs"][i + 1] leaves it, so you check in
    on the day leg i arrives (an overnight flight lands the next day) and check out on
    the day leg i + 1 leaves. Stops with no night (shouldn't happen) are skipped.
    """
    legs = trip["legs"]
    result = []
    for i, stop in enumerate(trip["stops"]):
        check_in, check_out = legs[i]["arr_day"], legs[i + 1]["dep_day"]
        if check_out > check_in:
            result.append((stop["city"], stop["country"], check_in, check_out))
    return result
