"""
Countries you've already been to, as two-letter ISO codes (DE, FR, ES, ...).
Every script reads this list, so you only maintain it here.
Include your home countries (DK, SE) so they never show up as "new".

What counts as a "country": every ISO 3166-1 alpha-2 code is its own country.
That means territories with their own code count separately from their
sovereign state: Faroe Islands (FO) is not Denmark (DK), Hong Kong (HK) is not
China (CN), Gibraltar (GI) is not the UK (GB). Places WITHOUT their own code
count as their parent: the Canary Islands are Spain (ES). Kosovo uses XK.
"""

# The repo default: only the home countries. Put your own list in my_visited.py
# (git-ignored, so it stays on your computer); it replaces this one automatically.
VISITED = {"DK", "SE"}

try:
    from my_visited import VISITED  # noqa: F811  (your real list, if the file exists)
except ImportError:
    pass

# Countries never suggested, even if you haven't been: flights from the EU need
# connections through third countries, and visa / travel-advisory issues apply.
AVOID = {
    "RU",  # Russia
    "BY",  # Belarus
}

# --ignore-visited pretends you've only been to your home countries, to show what
# a typical new user would see.
TYPICAL_VISITED = {"DK", "SE"}


def visited_set(ignore_visited=False, home_countries=None):
    """The visited list a script should use.

    home_countries: the countries of the chosen home (homes.py); they always count as
    visited. With ignore_visited, they're the whole list (a typical user from that home).
    None means the default home (DK, SE).
    """
    home = set(TYPICAL_VISITED if home_countries is None else home_countries)
    return home if ignore_visited else set(VISITED) | home


def is_new(country, visited):
    """True if `country` counts as a new country to suggest."""
    return bool(country) and country not in visited and country not in AVOID
