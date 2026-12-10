"""Home airports the tools can plan from.

Each home is a key (used in --home and in the website's URL), a name, its airports and the
countries it's in (those always count as visited for someone living there).

CPH (Copenhagen + Malmö) and STO (Stockholm, since Dec 2026) are fetched daily: ready=True.
The others work in code but have NO full data yet (a few of their fares come in as
city-to-city links, which isn't enough), and nothing fetches them until you run, e.g.,
    python fetch_data.py --home BER --dry-run      (see the calls first)
    python fetch_data.py --home BER
    python maximizer.py --home BER --budget 3000 --ignore-visited --dry-run
then set ready=True below and add --home BER steps to daily_fetch.bat.
The website lists only ready homes that have fares in site.db.
To add a home: add a line below, then fetch its data as above.
"""
from dataclasses import dataclass


@dataclass(frozen=True)
class Home:
    key: str
    name: str
    airports: tuple    # IATA airport codes we fetch fares from/to
    countries: frozenset  # ISO codes: always "visited" for someone living here
    ready: bool = False   # True once its fares are fetched daily (shown on the website)


HOMES = {
    "CPH": Home("CPH", "Copenhagen / Malmö", ("CPH", "MMX"), frozenset({"DK", "SE"}), ready=True),
    "STO": Home("STO", "Stockholm", ("ARN", "NYO"), frozenset({"SE"}), ready=True),
    "BER": Home("BER", "Berlin", ("BER",), frozenset({"DE"}), ready=True),
    "AMS": Home("AMS", "Amsterdam", ("AMS",), frozenset({"NL"})),
}
DEFAULT_HOME = "CPH"


def get_home(key=None):
    """The Home for `key` (case-insensitive; None = the default). Clear error if unknown."""
    key = (key or DEFAULT_HOME).upper()
    if key not in HOMES:
        raise ValueError(f"Unknown home '{key}'. Choose one of: {', '.join(HOMES)} "
                         "(add new ones in homes.py).")
    return HOMES[key]


def not_ready_note(home):
    """A warning line for scripts when `home` isn't fetched yet, else ''."""
    if home.ready:
        return ""
    return (f"Note: {home.name} ({home.key}) isn't fetched yet (ready=False in homes.py), so "
            f"results use only the few fares already in data.db. See homes.py to add it.")


def site_homes(conn):
    """Ready homes with at least one upcoming fare out of their airports, in HOMES order."""
    found = []
    for home in HOMES.values():
        if not home.ready:
            continue
        ph = ",".join("?" * len(home.airports))
        row = conn.execute(
            f"SELECT 1 FROM current_fares WHERE origin_airport IN ({ph})"
            " AND departure_at >= date('now') LIMIT 1", home.airports).fetchone()
        if row:
            found.append(home)
    return found
