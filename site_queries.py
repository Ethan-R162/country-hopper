"""The website's data: cached reads of site.db (see site_data.py), shared by all visitors.

Every function takes the data `version` (site.db's export time) so a new site.db gets
fresh results. Nothing here calls an API: SITE_MODE=1 makes every API function refuse.
"""

import sqlite3

import streamlit as st

import share_card
import site_chart
import site_data
import trip_details
from explore import cheapest_new_countries
from fetch_data import upcoming_months
from homes import DEFAULT_HOME, site_homes
from maximizer import SITE_PLAN_SECONDS, plan_trips
from stopover_finder import POPULAR_DESTINATIONS, find_options


@st.cache_resource(ttl=site_data.REFRESH_HOURS * 3600, show_spinner="Loading flight data…")
def data_file():
    """Path to site.db; re-checked for a newer copy every few hours."""
    return str(site_data.db_path())


def db():
    """A fresh read-only connection per use (cheap, and safe with many visitors)."""
    return site_data.connect(data_file())


@st.cache_data(ttl=3600, show_spinner=False)
def reference(version):
    conn = db()
    countries = dict(conn.execute("SELECT code, name FROM countries WHERE name IS NOT NULL"))
    places = dict(conn.execute("SELECT code, name FROM places"))
    info = site_data.meta(conn)
    conn.close()
    return countries, places, info


def cached_legs(origins, version):
    """Flights from site.db, read once per home and data file and shared by all visitors.
    run_site.py usually reads them at server start, before the first visitor arrives."""
    return site_data.legs_for(data_file(), origins)


@st.cache_data(ttl=3600, show_spinner=False)
def cached_plan(visited, budget, start, end, min_nights, max_nights, blocked,
                depart_days, return_days, blocked_weekdays, countries_per_trip,
                min_country_nights, origins, version):
    conn = db()
    result = plan_trips(conn, set(visited), budget, start, end, min_nights, max_nights,
                        blocked=list(blocked), time_limit=SITE_PLAN_SECONDS, depart_days=depart_days,
                        return_days=return_days, blocked_weekdays=blocked_weekdays,
                        countries_per_trip=countries_per_trip,
                        min_country_nights=min_country_nights, origins=origins,
                        legs=cached_legs(origins, version),
                        curve_budgets=site_chart.curve_budgets(budget))
    conn.close()
    return result


@st.cache_data(ttl=3600, show_spinner=False, max_entries=50)
def cached_card(visited, planned, budget, theme, version):
    """The shareable map image (PNG bytes), made on request and never stored on disk."""
    return share_card.make_card(set(visited), set(planned), map_points(version)[0], budget, theme)


@st.cache_data(ttl=3600, show_spinner=False)
def map_points(version):
    """{country: (lat, lon)} for the map's dots, and {city: (lat, lon)} to zoom on a plan."""
    conn = db()
    try:
        countries = {c: (lat, lon) for c, lat, lon in conn.execute("SELECT * FROM country_points")}
        cities = {c: (lat, lon) for c, lat, lon in conn.execute(
            "SELECT code, lat, lon FROM places WHERE lat IS NOT NULL")}
    except sqlite3.OperationalError:  # an older site.db without coordinates: map without dots/zoom
        countries, cities = {}, {}
    conn.close()
    return countries, cities


@st.cache_data(ttl=3600, show_spinner=False)
def cached_cheapest(visited, origins, version):
    conn = db()
    rows = cheapest_new_countries(conn, set(visited), origins)
    conn.close()
    return rows


@st.cache_data(ttl=3600, show_spinner=False)
def cached_options(destination, visited, origins, version):
    conn = db()
    baseline, options = find_options(conn, destination, set(visited), upcoming_months(),
                                     origins=origins)
    conn.close()
    return (tuple(baseline) if baseline else None), [dict(r) for r in options]


@st.cache_data(ttl=3600, show_spinner=False)
def stopover_destinations(origins, version):
    """The popular destinations that actually have data (flights into them from a hub)."""
    conn = db()
    ph = ",".join("?" * len(origins))
    have = {r[0] for r in conn.execute(
        f"SELECT DISTINCT destination FROM current_fares WHERE origin_airport NOT IN ({ph})",
        origins)}
    conn.close()
    return [d for d in POPULAR_DESTINATIONS if d in have]


@st.cache_data(ttl=3600, show_spinner=False)
def data_coverage(version):
    """[(home name, countries with upcoming flights out)], (first month, last month)."""
    conn = db()
    rows = []
    for home in site_homes(conn):
        ph = ",".join("?" * len(home.airports))
        n = conn.execute(f"""SELECT COUNT(DISTINCT p.country_code) FROM current_fares f
                             JOIN places p ON p.code = f.destination
                             WHERE f.origin_airport IN ({ph}) AND f.departure_at >= date('now')""",
                         home.airports).fetchone()[0]
        rows.append((home.name, n))
    months = conn.execute("SELECT MIN(substr(departure_at, 1, 7)), MAX(substr(departure_at, 1, 7)) "
                          "FROM current_fares WHERE departure_at >= date('now')").fetchone()
    conn.close()
    return rows, months


@st.cache_data(ttl=3600, show_spinner=False)
def offered_homes(version):
    """Keys of the home airports the site offers: ready in homes.py and with fares in site.db."""
    conn = db()
    keys = [h.key for h in site_homes(conn)]
    conn.close()
    return keys or [DEFAULT_HOME]


@st.cache_data
def country_info():
    return trip_details.load_country_info()
