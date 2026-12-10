"""Small text helpers for the website (no Streamlit, so they're easy to test)."""

from datetime import date, datetime

from fetch_data import USER_TZ

DAY_NAMES = ["Mon", "Tue", "Wed", "Thu", "Fri", "Sat", "Sun"]

HOME_NAMES = {"CPH": "Copenhagen", "MMX": "Malmö", "MMA": "Malmö",
              "ARN": "Stockholm Arlanda", "NYO": "Stockholm Skavsta"}


def flag(code):
    """Two-letter country code -> flag emoji (shows letters where there's no flag)."""
    if not code or len(code) != 2 or not code.isalpha():
        return ""
    return "".join(chr(0x1F1E6 + ord(c) - ord("A")) for c in code.upper())


def nights_text(n):
    n = int(n)
    return f"{n} night" if n == 1 else f"{n} nights"


def day_text(departure_at):
    """'2027-01-12' or '2027-01-12T06:55:00+01:00' -> 'Tue 12 Jan' (plus time if known)."""
    d = date.fromisoformat(departure_at[:10])
    when = f"{d:%a %d %b}"
    return when + (f" {departure_at[11:16]}" if len(departure_at) > 10 else "")


def euros(x):
    return f"€{x:,.0f}"


def data_age_days(info):
    """How many days old site.db is (None if unknown)."""
    exported = info.get("exported_at")
    if not exported:
        return None
    return (datetime.now(datetime.fromisoformat(exported).tzinfo)
            - datetime.fromisoformat(exported)).total_seconds() / 86400


def updated_text(info):
    exported = info.get("exported_at")
    if not exported:
        return ""
    t = datetime.fromisoformat(exported).astimezone(USER_TZ)
    return f"Flight data updated {t:%d %b, %H:%M} (Copenhagen time)."


def why_text(t, name):
    """One line on why the planner picked this trip. name: country code -> country name."""
    alone = t.get("alone") or {}
    ks = t["countries"]
    if len(ks) > 1:
        missing = [k for k in ks if alone.get(k) is None]
        if missing:
            return (f"💡 {' and '.join(name(k) for k in missing)} "
                    f"{'has' if len(missing) == 1 else 'have'} no round trip from home in our "
                    "data for your dates: this route is the cheapest way to add "
                    f"{'it' if len(missing) == 1 else 'them'}.")
        saving = sum(alone[k] for k in ks) - t["total"]
        return (f"💡 {len(ks)} countries in one go: about {euros(saving)} less than "
                f"{len(ks)} separate round trips.")
    k = ks[0]
    if alone.get(k) is not None and t["total"] > alone[k] + 0.5:
        return (f"💡 The cheapest {name(k)} trip ({euros(alone[k])}) clashes with another trip "
                "in this plan, so this is the best date that fits.")
    return f"💡 The cheapest round trip to {name(k)} that fits your dates."
