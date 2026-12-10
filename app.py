"""
Country Hopper website (Streamlit).

    streamlit run app.py

Reads ONLY site.db (see site_data.py). It never calls Aviasales/Travelpayouts or
ignav: run it with SITE_MODE=1 (render.yaml sets this) and every API function
refuses to run.

Local test with your own data:
    python export_site_db.py --no-upload
    set SITE_MODE=1 & set SITE_DB_LOCAL=site.db & streamlit run app.py
"""

import os
import sqlite3
from datetime import date, datetime, timedelta
from urllib.parse import urlencode

import streamlit as st

import brand
import country_stats
import quick_visited
import share
import share_card
import site_chart
import site_style as ui
import trip_details
import site_data
from site_about import ABOUT_TEXT, contact_line, coverage_note
from hostels import hostel_link, stays
from site_ics import plan_to_ics
from site_map import PLANNED_COLOR, PLANNED_COLOR_DARK, VISITED_COLOR, world_map
from fetch_data import MONTHS, USER_TZ, booking_link, price_label, upcoming_months
from explore import cheapest_new_countries
from maximizer import SITE_PLAN_SECONDS, last_day_of, plan_trips
from stopover_finder import POPULAR_DESTINATIONS, find_options
from homes import DEFAULT_HOME, get_home, site_homes
from visited import AVOID

st.set_page_config(page_title=brand.NAME, page_icon="static/favicon.png", layout="centered")
# The visitor's theme (light or dark, from their device); our CSS follows it.
THEME = getattr(getattr(st.context, "theme", None), "type", None) or "light"
st.markdown(ui.css(THEME), unsafe_allow_html=True)


def html_block(markup):
    st.markdown(markup, unsafe_allow_html=True)


HOME_NAMES = {"CPH": "Copenhagen", "MMX": "Malmö", "MMA": "Malmö",
              "ARN": "Stockholm Arlanda", "NYO": "Stockholm Skavsta"}

SEPARATE_TICKETS = (
    "**These are two separate tickets.** If your first flight is late and you miss the second, "
    "the second airline owes you nothing, and you may have to buy a new ticket. "
    "That's why every option includes a stay of at least a night in between."
)


# ---------- Data (cached) ----------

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


def count_section(visited_codes, plan_countries):
    """"This plan adds 16 → 18 of 250 (7%)" and, folded away, the count per region."""
    stats = country_stats.country_stats(visited_codes, plan_countries)
    with st.expander(country_stats.plan_line(stats) or country_stats.headline(stats)):
        planned_color = PLANNED_COLOR_DARK if THEME == "dark" else PLANNED_COLOR
        html_block(ui.region_bars(stats["by_region"], VISITED_COLOR, planned_color))
        st.caption(f"Grey: visited. Teal: new in this plan. We count {stats['total']} countries: "
                   "every ISO country code plus Kosovo, so territories like the Faroe Islands or "
                   "Gibraltar count on their own. Regions follow the UN's M49 standard.")


def share_card_section(visited_codes, plan_countries, budget):
    """A button that makes a PNG of the user's map, then shows it with a download button."""
    key = (tuple(sorted(visited_codes)), tuple(sorted(set(plan_countries))), int(budget), THEME)
    if st.button("🖼️ Make an image of my map to share", use_container_width=True,
                 help="A picture of your visited and planned countries, ready to post."):
        st.session_state["card"] = key
    if st.session_state.get("card") == key:
        with st.spinner("Drawing your map…"):
            png = cached_card(*key, version)
        st.image(png, width=360)  # full width on a phone, not huge on a laptop
        st.download_button("⬇️ Download the image (PNG)", png, file_name="my-country-map.png",
                           mime="image/png", use_container_width=True)
        st.caption("Made just now for you and not saved anywhere.")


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


# ---------- Small helpers ----------

DAY_NAMES = ["Mon", "Tue", "Wed", "Thu", "Fri", "Sat", "Sun"]


def home_changed():
    """Switching home: if the visited list is still the old home's default, use the new one's.
    A list the visitor edited is kept as it is."""
    old, new = get_home(st.session_state.get("prev_home")), get_home(st.session_state["home"])
    if sorted(st.session_state.get("visited", [])) == sorted(old.countries):
        st.session_state["visited"] = sorted(new.countries)
    st.session_state["prev_home"] = new.key


def add_region():
    """A region shortcut: add its countries to the visited list (never removes any)."""
    region = st.session_state.get("region_pick")
    st.session_state["region_pick"] = None   # a shortcut, not a lasting choice
    if not region:
        return
    add = quick_visited.region_codes(region, set(countries), AVOID)
    st.session_state["visited"] = sorted(set(st.session_state.get("visited", [])) | set(add))
    st.session_state["quick_msg"] = f"Added {region}: {len(add)} countries."


def add_pasted():
    """The paste box: match the names and add them to the visited list."""
    matched, unmatched = quick_visited.match_names(st.session_state.get("pasted", ""), countries, AVOID)
    st.session_state["visited"] = sorted(set(st.session_state.get("visited", [])) | set(matched))
    msg = f"Added {len(matched)} {'country' if len(matched) == 1 else 'countries'}."
    if unmatched:
        msg += " Not recognised: " + ", ".join(unmatched[:10]) + ("…" if len(unmatched) > 10 else "")
    st.session_state["quick_msg"] = msg
    st.session_state["pasted"] = ""


def set_days(depart, back):
    """The 'Weekends only' / 'Any day' buttons: fill in the day pills."""
    st.session_state["depart_days"] = depart
    st.session_state["return_days"] = back


def day_numbers(key):
    """Selected day pills -> sorted weekday numbers (Mon = 0), as a tuple for caching."""
    return tuple(sorted(DAY_NAMES.index(d) for d in st.session_state.get(key) or []))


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


def why_text(t):
    """One line on why the planner picked this trip."""
    name = lambda k: countries.get(k, k)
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


def updated_text(info):
    exported = info.get("exported_at")
    if not exported:
        return ""
    t = datetime.fromisoformat(exported).astimezone(USER_TZ)
    return f"Flight data updated {t:%d %b, %H:%M} (Copenhagen time)."


def leg_line(i, leg, n_legs):
    """One line per leg: icon, price, route, day, price label."""
    if leg["kind"] == "ground":
        return (f"🚆 {euros(leg['price'])} · {place(leg['from'])} → {place(leg['to'])} · "
                f"{day_text(leg['dep'])} · train/bus ≈ {leg['hours']:g} h · *{leg['label']}*")
    icon = "🛫" if i == 0 else "🛬" if i == n_legs - 1 else "✈️"
    return (f"{icon} {euros(leg['price'])} · {place(leg['from'])} → {place(leg['to'])} · "
            f"{day_text(leg['dep'])} · *{leg['label']}*")


def show_map(visited_codes, plan):
    """Visited countries in grey, this plan's new countries in teal."""
    country_points, city_points = map_points(version)
    planned = {s["country"] for t in plan for s in t["stops"]}
    points = dict(country_points)
    for t in plan:  # zoom on the actual cities (country averages are off for e.g. France)
        for s in t["stops"]:
            if s["city"] in city_points:
                points[s["country"]] = city_points[s["city"]]
    whole = st.toggle("Show the whole world", key="whole_world")
    dark = THEME == "dark"
    fig = world_map(visited_codes, planned, countries, points, whole_world=whole, dark=dark)
    st.plotly_chart(fig, use_container_width=True,
                    config={"displayModeBar": False, "scrollZoom": False, "staticPlot": False})
    planned_color = PLANNED_COLOR_DARK if dark else PLANNED_COLOR
    html_block(f'<div class="ch-legend"><span class="sw" style="background:{planned_color}"></span>'
               f'New countries in this plan &nbsp;&nbsp; <span class="sw" style="background:'
               f'{VISITED_COLOR}"></span>Visited</div>')


def leg_row(i, leg, n_legs):
    """(icon, what, when, amount) for one leg in a trip card's list."""
    route = f"{place(leg['from'])} → {place(leg['to'])}"
    if leg["kind"] == "ground":
        return ("🚆", route, f"{day_text(leg['dep'])} · train/bus ≈ {leg['hours']:g} h · {leg['label']}",
                euros(leg["price"]))
    icon = "🛫" if i == 0 else "🛬" if i == n_legs - 1 else "✈️"
    return (icon, route, f"{day_text(leg['dep'])} · {leg['label']}", euros(leg["price"]))


def trip_title(t):
    return " + ".join(f"{flag(k)} {countries.get(k, k)}" for k in t["countries"])


def trip_card(t):
    """A trip: 1 country (round trip) or 2-3 countries (flights and train/bus between them)."""
    stops, legs = t["stops"], t["legs"]
    multi = len(stops) > 1
    with st.container(border=True):
        html_block(ui.trip_head(trip_title(t), euros(t["total"])))
        cities = " → ".join(place(s["city"]) for s in stops)
        html_block(f'<div class="ch-meta">{ui.e(cities)}<br>{t["first_day"]:%a %d %b} – '
                   f'{t["last_day"]:%a %d %b} · {nights_text(t["nights"])}</div>')
        html_block(ui.legs_list([leg_row(i, leg, len(legs)) for i, leg in enumerate(legs)]))
        parts = [f"Flights {euros(t['flight_cost'])}"]
        if t["ground_cost"]:
            parts.append(f"train/bus ≈ {euros(t['ground_cost'])}")
        parts.append(f"stay ≈ {euros(t['stay_cost'])} (rough daily budget)")
        st.caption(" + ".join(parts))
        html_block(f'<div class="ch-why">{ui.e(why_text(t))}</div>')
        if multi:
            st.warning("**Separate tickets.** If one flight or bus is late and you miss the next, "
                       "nobody owes you a new ticket. Leave time between legs.", icon="⚠️")
        with st.expander("Trip details: day by day, booking and hostels"):
            trip_details_view(t)


@st.cache_data
def country_info():
    return trip_details.load_country_info()


def trip_details_view(t):
    """Inside a trip card: itinerary, booking, train/bus notes, hostels, country info."""
    legs, multi = t["legs"], len(t["stops"]) > 1
    html_block(ui.section("Day by day", small=True))
    st.markdown(chr(10).join(f"- {line}" for line in trip_details.itinerary_lines(t, place)))
    st.caption("Flight times show when we know them; most cached prices only give the day. "
               + " · ".join(f"{place(c)}: {nights_text(n)}" for c, n in trip_details.nights_per_city(t)))

    ground = [leg for leg in legs if leg["kind"] == "ground"]
    if ground:
        html_block(ui.section("Train and bus", small=True))
        st.caption(trip_details.GROUND_EXPLAINER)
        for leg in ground:
            st.markdown(f"- **{place(leg['from'])} → {place(leg['to'])}**: {leg.get('note') or ''}")

    html_block(ui.section("Book", small=True))
    flights = [leg for leg in legs if leg["kind"] == "flight"]
    names = (["Book outbound", "Book return"] if len(flights) == 2 and not multi
             else [f"Book flight {i + 1}" for i in range(len(flights))])
    cols = st.columns(len(flights))
    for col, name, leg in zip(cols, names, flights):
        col.link_button(name, booking_link(leg["link"], leg["from"], leg["to"], str(leg["dep"])),
                        use_container_width=True)
    for city, check_in, check_out, hostelworld, booking in stay_links(t):
        st.link_button(f"🛏️ Find a hostel in {city}", hostelworld, use_container_width=True)
        st.caption(f"{check_in:%a %d %b} → {check_out:%a %d %b} · pick these dates on "
                   f"Hostelworld · or [search Booking.com with the dates]({booking})")
    st.caption("Stay costs in the plan are rough daily budgets, not hostel prices.")

    html_block(ui.section("Countries on this trip", small=True))
    info = country_info()
    for code in t["countries"]:
        facts = trip_details.country_facts(code, info)
        name = f"{flag(code)} **{countries.get(code, code)}**"
        if not facts:
            st.markdown(f"{name}: no country info yet.")
            continue
        schengen = "in the Schengen area" if facts["schengen"] else "not in the Schengen area"
        advice = (f" · [UK travel advice]({facts['advice_url']})" if facts["advice_url"] else "")
        st.markdown(f"{name}: {schengen} · currency {facts['currency']}{advice}"
                    + ("  " + chr(10) + facts["note"] if facts["note"] else ""))
    st.info(trip_details.ENTRY_NOTICE + " Official sources: "
            + " · ".join(f"[{label}]({url})" for label, url in trip_details.OFFICIAL_LINKS)
            + ". The UK advice pages are written for British passports but also cover safety "
              "and local laws.", icon="🛂")
    checked = max((info[c]["last_checked"] for c in t["countries"] if c in info), default=None)
    if checked:
        st.caption(f"Schengen and currency last checked {checked} against the EU and ECB websites.")


def stay_links(trip):
    """[(city name, check_in, check_out, Hostelworld URL, Booking.com URL)] for each stop."""
    links = []
    for city, country, check_in, check_out in stays(trip):
        name, country_name = place(city), countries.get(country, country)
        links.append((name, check_in, check_out,
                      hostel_link("hostelworld", name, country, country_name, check_in, check_out),
                      hostel_link("booking", name, country, country_name, check_in, check_out)))
    return links


# ---------- Page ----------

try:
    countries, places, info = reference(data_file())
except site_data.DataUnavailable as e:
    st.error(str(e))
    st.stop()
except Exception:  # e.g. a damaged or old site.db
    st.error("Flight data isn't available right now. Please try again in a few minutes.")
    st.stop()
version = info.get("exported_at", "")


def try_budget(b):
    st.session_state["budget"] = b
    st.session_state["auto_plan"] = True
    st.session_state.pop("saved", None)


def budget_section(curve, budget):
    """'What does more budget buy?': a small chart and buttons to re-plan at another budget."""
    html_block(ui.section("What does more budget buy?"))
    line = site_chart.takeaway(curve, budget)
    if line:
        html_block(f'<div class="ch-meta"><b>{ui.e(line)}</b></div>')
    st.plotly_chart(site_chart.budget_chart(curve, budget, dark=THEME == "dark"),
                    use_container_width=True, config={"displayModeBar": False})
    st.caption("Other budgets are quick estimates from the same trips (at least this many "
               "countries): plan with that budget to see the full plan.")
    bigger = [b for b, _, _ in curve if b > budget][:3]
    if bigger:
        cols = st.columns(len(bigger))
        for col, b in zip(cols, bigger):
            col.button(f"Plan with €{b:,}", key=f"try_{b}", on_click=try_budget, args=(b,),
                       use_container_width=True)


def saved_comparison(saved, spent, plan_countries):
    """'Saved on 8 Dec at €1,442 -> now €1,398' and what changed, for a saved plan link."""
    change = share.price_change(saved, spent, plan_countries)
    diff = change["diff"]
    trend = ("cheaper" if diff < 0 else "more expensive") if diff else "the same price"
    lines = [f"**Saved on {saved['date'].day} {saved['date']:%b} at {euros(saved['total'])} → now {euros(spent)}** "
             + (f"({euros(abs(diff))} {trend})" if diff else "(same price)")]
    names = lambda codes: ", ".join(f"{flag(c)} {countries.get(c, c)}" for c in codes)
    if change["added"]:
        lines.append(f"New in the plan: {names(change['added'])}")
    if change["dropped"]:
        lines.append(f"No longer in the plan: {names(change['dropped'])}")
    if not change["added"] and not change["dropped"] and saved["countries"]:
        lines.append("Same countries as when you saved it.")
    lines.append("Prices are estimates and change often; the trips below use the latest data.")
    st.info(("  " + chr(10)).join(lines), icon="🔔" if diff < 0 else "📈" if diff > 0 else "✅")


def place(code):
    return HOME_NAMES.get(code) or places.get(code) or code


html_block(ui.brand_bar())
example = ui.parse_example(info.get(f"example_{DEFAULT_HOME}"))
html_block(ui.hero(example + (get_home(DEFAULT_HOME).name,) if example else None))
html_block('<div class="ch-note">Prices are estimates: <i>cached estimates</i> can be days old, '
           'and even <i>live prices</i> change quickly. Always check the price before you book. '
           f'{ui.e(updated_text(info))}</div>')
age = data_age_days(info)
if age is not None and age > 3:
    st.warning(f"The flight data is {age:.0f} days old, so prices and dates may have changed a lot. "
               "Check every price on the booking site.", icon="⏳")

codes = sorted(countries, key=lambda c: countries[c])
home_keys = offered_homes(version)
data_end = last_day_of(MONTHS[-1])
tomorrow = date.today() + timedelta(days=1)

# A shared link (?v=...&b=...): fill in the form from it, once per visit.
if "url_loaded" not in st.session_state:
    st.session_state["url_loaded"] = True
    from_url = share.decode(st.query_params.to_dict(), set(countries) - AVOID, tomorrow, data_end,
                            homes=set(home_keys))
    for key in ("home", "visited", "budget", "window", "nights", "per_trip", "min_country",
                "depart_days", "return_days", "never_days"):
        if key in from_url:
            st.session_state[key] = from_url[key]
    for i, period in enumerate(from_url.get("blocked", [])):
        st.session_state[f"blocked{i}"] = period
    st.session_state["auto_plan"] = from_url["go"]
    if "saved" in from_url:
        st.session_state["saved"] = from_url["saved"]

if st.session_state.get("home") not in home_keys:
    st.session_state["home"] = home_keys[0]
home_key = st.selectbox("Flying from", home_keys, key="home",
                        format_func=lambda k: f"{get_home(k).name} ({', '.join(get_home(k).airports)})",
                        on_change=home_changed, help="More home airports can be added later.")
home = get_home(home_key)
st.session_state["prev_home"] = home.key
st.session_state.setdefault("visited", [c for c in sorted(home.countries) if c in countries])
visited = st.multiselect(
    "Countries you've already visited",
    options=[c for c in codes if c not in AVOID],
    format_func=lambda c: f"{flag(c)} {countries[c]}",
    placeholder="Type to search…",
    key="visited",
)
with st.expander("Add many at once: regions or a pasted list"):
    st.caption("Tap a region to add all its countries; remove any you haven't been to above.")
    st.pills("Add a region", list(quick_visited.REGIONS), key="region_pick", on_change=add_region,
             label_visibility="collapsed")
    st.text_area("Or paste country names", key="pasted", height=90,
                 placeholder="France, Germany, Czech Republic, UK…",
                 help="Commas, new lines or 'and' between names. Common names like UK, "
                      "Holland or USA work too.")
    st.button("Add these countries", on_click=add_pasted, use_container_width=True)
    if st.session_state.get("quick_msg"):
        st.caption(st.session_state.pop("quick_msg"))
visited_key = tuple(sorted(set(visited) | home.countries))  # home countries always count
st.caption(country_stats.headline(country_stats.country_stats(visited_key)))

plan_tab, cheapest_tab, stopover_tab = st.tabs(["Plan trips", "Cheapest flights", "Stopovers"])

# ---------- Tab 1: maximizer ----------

with plan_tab:
    st.caption("Pick a budget and dates, and we'll choose the trips from home that "
               "add the most new countries, including trips through 2 or 3 countries.")
    for key, default in (("budget", 1500), ("window", (tomorrow, data_end)), ("nights", (2, 8)),
                         ("per_trip", 3), ("min_country", 1)):
        st.session_state.setdefault(key, default)
    budget = st.number_input("Total budget in € (flights + stay)", min_value=100, max_value=20000,
                             step=100, key="budget")
    window = st.date_input("When can you travel?", min_value=tomorrow, max_value=data_end,
                           format="DD/MM/YYYY", key="window")
    nights = st.slider("Nights per trip (in total)", min_value=1, max_value=14, key="nights")
    per_trip = st.segmented_control(
        "Countries per trip", [1, 2, 3], key="per_trip",
        format_func=lambda n: "1 (round trips)" if n == 1 else f"Up to {n}")
    min_country_nights = st.number_input(
        "Nights in each country, at least", min_value=1, max_value=7, key="min_country",
        disabled=(per_trip or 3) == 1,
        help="For trips through several countries: the shortest stay in each one.")

    with st.expander("Which days? (optional)"):
        for key in ("depart_days", "return_days", "never_days"):
            st.session_state.setdefault(key, [])
        b1, b2 = st.columns(2)
        b1.button("Weekends only", on_click=set_days, args=(["Thu", "Fri", "Sat"], ["Sun", "Mon"]),
                  use_container_width=True)
        b2.button("Any day", on_click=set_days, args=([], []), use_container_width=True)
        st.pills("Leave home on", DAY_NAMES, selection_mode="multi", key="depart_days")
        st.pills("Fly home on", DAY_NAMES, selection_mode="multi", key="return_days")
        st.pills("Never travel on", DAY_NAMES, selection_mode="multi", key="never_days",
                 help="For example a weekly class: no trip will include that day.")
        st.caption("Nothing selected means any day.")

    with st.expander("Dates you can't travel (optional)"):
        blocked = []
        for i in range(3):
            st.session_state.setdefault(f"blocked{i}", ())
            r = st.date_input(f"Busy period {i + 1}", min_value=tomorrow,
                              max_value=data_end, format="DD/MM/YYYY", key=f"blocked{i}")
            if isinstance(r, (tuple, list)) and len(r) == 2:
                blocked.append((r[0], r[1]))

    clicked = st.button("Plan my trips", type="primary", use_container_width=True)
    if clicked:
        st.session_state.pop("saved", None)  # new choices: the saved link's numbers no longer apply
    if clicked or st.session_state.pop("auto_plan", False):  # a shared link plans straight away
        if not (isinstance(window, (tuple, list)) and len(window) == 2):
            st.warning("Pick both a start and an end date.")
        else:
            # Remember what was asked, so the results stay while you edit the form.
            st.session_state["plan_args"] = (
                visited_key, float(budget), window[0], window[1], nights[0], nights[1],
                tuple(blocked), day_numbers("depart_days"), day_numbers("return_days"),
                day_numbers("never_days"), per_trip or 3, int(min_country_nights), home.airports)
            # Put the inputs in the address bar, so the plan can be bookmarked or shared.
            params = share.encode({
                "home": home.key, "visited": visited, "budget": budget, "window": window, "nights": nights,
                "per_trip": per_trip or 3, "min_country": int(min_country_nights),
                "depart_days": st.session_state["depart_days"],
                "return_days": st.session_state["return_days"],
                "never_days": st.session_state["never_days"], "blocked": blocked})
            st.query_params.from_dict(params)
            st.session_state["share_url"] = st.context.url.split("?")[0] + "?" + urlencode(params, safe=",")

    if "plan_args" in st.session_state:
        args = st.session_state["plan_args"]
        budget = args[1]
        with st.spinner("Finding the best set of trips…"):
            result = cached_plan(*args, version)
        plan = result["plan"]
        if result["weekday_rules_block"]:
            html_block(ui.empty_state("📅", "No trips fit those days",
                                      "Try allowing more departure or return days."))
        elif not result["candidates"]:
            html_block(ui.empty_state("🔍", "No trips found for those dates",
                                      "Try a wider date range, or fewer countries on your visited list."))
        elif not plan:
            html_block(ui.empty_state("💶", "Nothing fits that budget yet",
                                      "Try a bigger budget or more flexible dates."))
        else:
            n_countries = sum(len(t["countries"]) for t in plan)
            html_block(ui.section("Your plan"))
            html_block(ui.stats([(str(n_countries), "new countries", True),
                                 (str(len(plan)), "trips" if len(plan) != 1 else "trip", False),
                                 (euros(result["spent"]), f"of your {euros(budget)}", False)]))
            plan_countries = [c for t in plan for c in t["countries"]]
            count_section(args[0], plan_countries)
            if st.session_state.get("saved"):
                saved_comparison(st.session_state["saved"], result["spent"], plan_countries)
            show_map(set(args[0]), plan)
            ics = plan_to_ics(plan, place, lambda c: countries.get(c, c), booking_link,
                              "Separate tickets: if one flight or bus is late and you miss the "
                              "next, nobody owes you a new ticket.", stay_links)
            st.download_button("📅 Add to calendar (.ics)", ics, file_name="country-hopper-plan.ics",
                               mime="text/calendar", use_container_width=True,
                               help="One event per trip, with the flights and booking links.")
            share_card_section(set(args[0]), plan_countries, budget)
            if st.session_state.get("share_url"):
                with st.expander("🔗 Save or share this plan"):
                    save_url = (st.session_state["share_url"] + "&" + urlencode(
                        share.saved_params(result["spent"], plan_countries, date.today()), safe=","))
                    st.code(save_url, language=None, wrap_lines=True)
                    st.caption(f"Bookmark this link to check prices later: it plans again with the "
                               f"latest flight data and shows what changed since today "
                               f"({euros(result['spent'])}). The link holds your choices and this "
                               "total only; nothing is stored on our server.")
            html_block(ui.section("Your trips"))
            for t in plan:
                trip_card(t)
            st.caption(f"Remaining budget: about {euros(budget - result['spent'])}. "
                       "Every flight is a separate one-way ticket.")
            if result.get("curve"):
                budget_section(result["curve"], int(budget))

# ---------- Tab 2: cheapest new countries ----------

with cheapest_tab:
    st.caption(f"The cheapest one-way flight from {home.name} to each country "
               "you haven't visited yet, cheapest first.")
    with st.spinner("Finding the cheapest flights…"):
        cheapest = cached_cheapest(visited_key, home.airports, version)
    if not cheapest:
        html_block(ui.empty_state("🧭", "No flights to new countries right now",
                                  "Try removing a country from your visited list."))
    shown = 20
    for i, r in enumerate(cheapest):
        if i == shown:
            more = st.expander(f"Show {len(cheapest) - shown} more countries")
        box = more if i >= shown else st
        with box.container(border=True):
            name = r["country_name"] or countries.get(r["country"], r["country"])
            stops = ""
            if r["transfers"] is not None:
                stops = {0: "direct", 1: "1 stop"}.get(r["transfers"], f"{r['transfers']} stops")
            html_block(ui.trip_head(f"{flag(r['country'])} {name}", euros(r["price"]), "one-way from"))
            html_block(f'<div class="ch-meta">{ui.e(place(r["origin"]))} → '
                       f'{ui.e(place(r["destination"]))} · {ui.e(day_text(r["departure_at"]))}'
                       + (f" · {ui.e(stops)}" if stops else "") + f"<br>{ui.e(r['label'])}</div>")
            st.link_button("Book", booking_link(r["link"], r["origin"], r["destination"],
                                                r["departure_at"]), use_container_width=True)
    if cheapest:
        st.caption("One-way prices for the cheapest day we know of. The trip planner adds "
                   "the flight home and a rough daily budget.")

# ---------- Tab 3: stopover finder ----------

with stopover_tab:
    st.caption("Already going somewhere? Stop for a night or more in a new country on the way, "
               "often for little or no extra cost.")
    dests = stopover_destinations(home.airports, version)
    if not dests:
        html_block(ui.empty_state("🛬", "No stopover data right now", "Please check back later."))
    else:
        dest = st.selectbox("Where are you going?", dests,
                            format_func=lambda d: f"{place(d)} ({d})")
        st.warning(SEPARATE_TICKETS, icon="⚠️")
        with st.spinner("Looking for stopovers…"):
            baseline, options = cached_options(dest, visited_key, home.airports, version)
        if baseline:
            st.markdown(f"Flying from home to {place(dest)}: from **{euros(baseline[0])}** "
                        f"({price_label(baseline[1], baseline[2])}).")
        if not options:
            html_block(ui.empty_state("🧳", f"No new-country stopovers on the way to {place(dest)}",
                                      "Try another destination, or check your visited list: "
                                      "countries you've been to are skipped."))
        for o in options:
            with st.container(border=True):
                diff = ""
                if baseline:
                    d = o["total"] - baseline[0]
                    diff = (f" · **{euros(-d)} cheaper** than flying direct" if d < 0
                            else f" · {euros(d)} more than flying direct")
                stay = f"{o['stop_hours']:.0f} hours" if o["in_hours"] else nights_text(o["stop_nights"])
                html_block(ui.trip_head(f"{flag(o['hub_country'])} {o['hub_country_name'] or o['hub_country']}"
                                        f" via {o['hub_name'] or o['hub']}", euros(o["total"]), "total"))
                st.markdown(f"Stay {stay}{diff}")
                st.markdown(
                    f"1️⃣ {euros(o['leg1_price'])} · {place(o['home'])} → {place(o['hub'])} · "
                    f"{day_text(o['leg1_departs'])} · *{price_label(o['leg1_source'], o['leg1_observed'])}*  \n"
                    f"2️⃣ {euros(o['leg2_price'])} · {place(o['hub'])} → {place(dest)} · "
                    f"{day_text(o['leg2_departs'])} · *{price_label(o['leg2_source'], o['leg2_observed'])}*")
                c1, c2 = st.columns(2)
                c1.link_button("Book flight 1", booking_link(o["leg1_link"], o["home"], o["hub"],
                                                             o["leg1_departs"]), use_container_width=True)
                c2.link_button("Book flight 2", booking_link(o["leg2_link"], o["hub_origin"], dest,
                                                             o["leg2_departs"]), use_container_width=True)

st.divider()
st.caption("Booking links go to Aviasales. Prices come from Aviasales (cached) and ignav (live) "
           "and are estimates, not offers. Stay costs are rough daily budgets. "
           "We don't suggest Russia or Belarus.")

with st.expander(f"About {brand.NAME}"):
    st.markdown(ABOUT_TEXT)
    cov_rows, cov_months = data_coverage(version)
    if cov_rows and cov_months[0]:
        st.markdown(coverage_note(cov_rows, cov_months, version[:10]))
    st.markdown(contact_line(os.environ.get("SITE_CONTACT", "")))
