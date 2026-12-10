"""
Calendar export: a plan as an .ics file (iCalendar, RFC 5545) that phones and Google/Outlook
calendars can import. One all-day event per trip; the flights, train/bus legs, prices (with
their labels) and booking links go in the description.
"""

import hashlib
from datetime import datetime, timedelta, timezone

from trip_details import ENTRY_NOTICE, GROUND_EXPLAINER, itinerary_lines

CRLF = "\r\n"


def escape(text):
    """Escape text for an iCalendar value: backslash, semicolon, comma and line breaks."""
    return (str(text).replace("\\", "\\\\").replace(";", "\\;").replace(",", "\\,")
            .replace("\r\n", "\\n").replace("\n", "\\n"))


def fold(line):
    """Lines may be at most 75 bytes; longer ones continue on the next line after a space."""
    out, current = [], b""
    for ch in line:
        b = ch.encode("utf-8")
        if len(current) + len(b) > (75 if not out else 74):
            out.append(current.decode("utf-8"))
            current = b""
        current += b
    out.append(current.decode("utf-8"))
    return (CRLF + " ").join(out)


def plan_to_ics(plan, place, country_name, booking_link, warning, stay_links=None):
    """The .ics text for a plan.

    place(code) -> city name; country_name(code) -> country name;
    booking_link(link, origin, destination, departure) -> URL; warning: separate-ticket text;
    stay_links(trip) -> [(city name, check_in, check_out, hostelworld URL, booking.com URL)],
    optional: "find a hostel" links per stop.
    """
    stamp = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%SZ")
    lines = ["BEGIN:VCALENDAR", "VERSION:2.0", "PRODID:-//Country Hopper//Trip plan//EN",
             "CALSCALE:GREGORIAN", "METHOD:PUBLISH"]
    for trip in plan:
        countries = " + ".join(country_name(s["country"]) for s in trip["stops"])
        cities = " → ".join(place(s["city"]) for s in trip["stops"])
        desc = [f"{cities}, {trip['nights']} nights, about €{trip['total']:.0f} "
                f"(flights €{trip['flight_cost']:.0f}"
                + (f" + train/bus ≈ €{trip['ground_cost']:.0f}" if trip["ground_cost"] else "")
                + f" + stay ≈ €{trip['stay_cost']:.0f}).", ""]
        for leg in trip["legs"]:
            when = str(leg["dep"])[:16].replace("T", " ")
            route = f"{place(leg['from'])} → {place(leg['to'])}"
            if leg["kind"] == "ground":
                desc.append(f"Train/bus €{leg['price']:.0f}, {route}, {when}, {leg['label']}. "
                            f"{leg.get('note', '')}")
            else:
                desc.append(f"Flight €{leg['price']:.0f}, {route}, {when}, {leg['label']}.")
                desc.append("Book: " + booking_link(leg["link"], leg["from"], leg["to"], str(leg["dep"])))
        desc += ["", "Day by day:"] + itinerary_lines(trip, place)
        if any(leg["kind"] == "ground" for leg in trip["legs"]):
            desc.append(GROUND_EXPLAINER)
        desc.append(ENTRY_NOTICE)
        if stay_links:
            desc.append("")
            for city, check_in, check_out, hostelworld, booking in stay_links(trip):
                desc.append(f"Find a hostel in {city} ({check_in:%d %b} to {check_out:%d %b}): "
                            f"Hostelworld {hostelworld} or Booking.com {booking}")
            desc.append("Stay costs in the plan are rough daily budgets, not hostel prices.")
        desc += ["", "Prices are estimates: check them before you book.", warning]
        uid = hashlib.sha1(f"{cities}{trip['first_day']}{trip['last_day']}".encode()).hexdigest()[:16]
        lines += [
            "BEGIN:VEVENT",
            f"UID:{uid}@country-hopper",
            f"DTSTAMP:{stamp}",
            f"DTSTART;VALUE=DATE:{trip['first_day']:%Y%m%d}",
            # all-day events end on the day AFTER the last day
            f"DTEND;VALUE=DATE:{trip['last_day'] + timedelta(days=1):%Y%m%d}",
            f"SUMMARY:{escape('Trip: ' + countries)}",
            f"LOCATION:{escape(cities)}",
            f"DESCRIPTION:{escape(chr(10).join(desc))}",
            "TRANSP:TRANSPARENT",
            "END:VEVENT",
        ]
    lines.append("END:VCALENDAR")
    return CRLF.join(fold(line) for line in lines) + CRLF
