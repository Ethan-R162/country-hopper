"""Trip details: a day-by-day itinerary and per-country travel info (Schengen, currency, links).

Visa and entry rules depend on the traveller's passport and change often, so we never state
them: we only link to official sources (see country_info.csv: each row has a source URL and a
"last checked" date).
"""
import csv
from datetime import timedelta
from pathlib import Path

from hostels import stays

COUNTRY_INFO_FILE = Path(__file__).with_name("country_info.csv")

ENTRY_NOTICE = ("Visa and entry rules depend on your passport and can change. Check official "
                "sources for your passport before you book.")

# General official sources, shown with every trip's country info.
OFFICIAL_LINKS = [
    ("EU: Entry/Exit System (EES) and ETIAS, for non-EU travellers",
     "https://travel-europe.europa.eu/ees_en"),
    ("EU: travel documents for EU citizens (Your Europe)",
     "https://europa.eu/youreurope/citizens/travel/entry-exit/index_en.htm"),
    ("Denmark: Udenrigsministeriets rejsevejledninger", "https://um.dk/rejse-og-ophold/"),
    ("Sweden: UD:s reseinformation (Sweden Abroad)",
     "https://www.swedenabroad.se/sv/om-utlandet-f%C3%B6r-svenska-medborgare/reseinformation/"),
]

GROUND_EXPLAINER = ("This train/bus price is our own rough estimate, not a fare we found, and we "
                    "don't know the times. Buy the ticket from the train or bus company and check "
                    "the timetable before you book the flights around it.")


def load_country_info(path=COUNTRY_INFO_FILE):
    """{code: row} from country_info.csv; {} if the file is missing."""
    try:
        with open(path, encoding="utf-8", newline="") as f:
            return {row["code"]: row for row in csv.DictReader(f)}
    except FileNotFoundError:
        return {}


def leg_time(leg):
    """'07:15' if the leg's departure has a time, else None (many cached fares have only a date)."""
    dep = str(leg.get("dep") or "")
    return dep[11:16] if len(dep) >= 16 else None


def itinerary(trip):
    """One entry per day of the trip, first day to last day:
    {"day": date, "legs": [legs leaving that day], "night": city code or None}.
    "night" is where you sleep that night (None on the last day, or on board an overnight leg)."""
    nights = {}
    for city, _country, check_in, check_out in stays(trip):
        day = check_in
        while day < check_out:
            nights[day] = city
            day += timedelta(days=1)
    days, day = [], trip["first_day"]
    while day <= trip["last_day"]:
        days.append({"day": day, "legs": [leg for leg in trip["legs"] if leg["dep_day"] == day],
                     "night": nights.get(day)})
        day += timedelta(days=1)
    return days


def nights_per_city(trip):
    """[(city code, nights)] in trip order."""
    return [(city, (check_out - check_in).days) for city, _c, check_in, check_out in stays(trip)]


def leg_text(leg, place):
    """'Flight Copenhagen → Budapest 07:15, €17 (cached estimate)' style line."""
    route = f"{place(leg['from'])} → {place(leg['to'])}"
    time = leg_time(leg)
    if leg["kind"] == "ground":
        hours = f" (about {leg['hours']:g} h)" if leg.get("hours") else ""
        return f"Train/bus {route}{hours}, ≈ €{leg['price']:.0f} · {leg['label']}"
    return f"Flight {route}{' ' + time if time else ''}, €{leg['price']:.0f} · {leg['label']}"


def itinerary_lines(trip, place):
    """Plain-text day-by-day lines (for the .ics and the site)."""
    lines = []
    for d in itinerary(trip):
        parts = [leg_text(leg, place) for leg in d["legs"]]
        if d["night"]:
            parts.append(f"night in {place(d['night'])}")
        elif d["day"] != trip["last_day"]:
            parts.append("night travelling")
        else:
            parts.append("home")
        lines.append(f"{d['day']:%a %d %b}: " + "; ".join(parts))
    return lines


def country_facts(code, info):
    """Short facts for one country, or None if we have no row for it."""
    row = info.get(code)
    if not row:
        return None
    return {"schengen": row["schengen"] == "yes", "currency": row["currency"],
            "advice_url": row["travel_advice_url"], "note": row.get("note", ""),
            "source_url": row["source_url"], "last_checked": row["last_checked"]}
