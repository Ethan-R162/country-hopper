"""The calendar export (.ics) is valid iCalendar: folded lines, escaped text, one event per trip."""

from datetime import date

from site_ics import escape, plan_to_ics


def trip(first, last):
    leg = {"kind": "flight", "from": "CPH", "to": "AAA", "dep": first.isoformat(), "price": 20,
           "link": None, "label": "cached estimate"}
    ground = {"kind": "ground", "from": "AAA", "to": "BBB", "dep": first.isoformat(), "price": 15,
              "label": "estimated train/bus price", "note": "Bus, rough estimate; check the times"}
    return {"stops": [{"city": "AAA", "country": "XA", "nights": 1},
                      {"city": "BBB", "country": "XB", "nights": 1}],
            "legs": [leg, ground], "first_day": first, "last_day": last, "nights": 2,
            "total": 155.5, "flight_cost": 20, "ground_cost": 15, "stay_cost": 120.5}


def test_escape():
    # In the .ics text: comma -> \,  semicolon -> \;  backslash -> \\  line break -> \n
    assert escape(r"a, b; c\d" + chr(10) + "e") == r"a\, b\; c\\d\ne"


def test_plan_to_ics():
    text = plan_to_ics([trip(date(2027, 1, 5), date(2027, 1, 7)), trip(date(2027, 2, 1), date(2027, 2, 3))],
                       place=lambda c: c, country_name=lambda c: c,
                       booking_link=lambda link, o, d, dep: f"https://example.com/{o}{d}",
                       warning="Separate tickets.")
    raw = text.encode("utf-8")
    assert raw.startswith(b"BEGIN:VCALENDAR\r\n") and raw.endswith(b"END:VCALENDAR\r\n")
    assert text.count("BEGIN:VEVENT") == 2
    assert max(len(line) for line in raw.split(b"\r\n")) <= 75          # folded
    assert "DTSTART;VALUE=DATE:20270105" in text
    assert "DTEND;VALUE=DATE:20270108" in text                          # the day after the last day
    unfolded = text.replace("\r\n ", "")
    assert "https://example.com/CPHAAA" in unfolded
    assert "estimated train/bus price" in unfolded
