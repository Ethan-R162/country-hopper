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
from datetime import date, timedelta
from urllib.parse import urlencode

import streamlit as st

import brand
import country_stats
import quick_visited
import share
import site_data
import site_style as ui
from fetch_data import MONTHS, booking_link, price_label
from homes import DEFAULT_HOME, get_home
from maximizer import last_day_of
from site_about import ABOUT_TEXT, contact_line, coverage_note
from site_format import DAY_NAMES, data_age_days, day_text, euros, flag, nights_text, updated_text
from site_ics import plan_to_ics
from site_plan_view import (View, budget_section, count_section, html_block, save_link_section,
                            saved_comparison, share_card_section, show_map, stay_links, trip_card)
from site_queries import (cached_cheapest, cached_options, cached_plan, data_coverage, data_file,
                          offered_homes, reference, stopover_destinations)
from visited import AVOID

st.set_page_config(page_title=brand.NAME, page_icon="static/favicon.png", layout="centered")
# The visitor's theme (light or dark, from their device); our CSS follows it.
THEME = getattr(getattr(st.context, "theme", None), "type", None) or "light"
st.markdown(ui.css(THEME), unsafe_allow_html=True)

SEPARATE_TICKETS = (
    "**These are two separate tickets.** If your first flight is late and you miss the second, "
    "the second airline owes you nothing, and you may have to buy a new ticket. "
    "That's why every option includes a stay of at least a night in between."
)


# ---------- Form callbacks ----------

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


# ---------- Page ----------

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
view = View(countries, places, version, THEME)
place = view.place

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
            count_section(view, args[0], plan_countries)
            if st.session_state.get("saved"):
                saved_comparison(view, st.session_state["saved"], result["spent"], plan_countries)
            show_map(view, set(args[0]), plan)
            ics = plan_to_ics(plan, place, lambda c: countries.get(c, c), booking_link,
                              "Separate tickets: if one flight or bus is late and you miss the "
                              "next, nobody owes you a new ticket.", lambda t: stay_links(view, t))
            st.download_button("📅 Add to calendar (.ics)", ics, file_name="country-hopper-plan.ics",
                               mime="text/calendar", use_container_width=True,
                               help="One event per trip, with the flights and booking links.")
            share_card_section(view, set(args[0]), plan_countries, budget)
            if st.session_state.get("share_url"):
                save_link_section(st.session_state["share_url"], result["spent"], plan_countries)
            html_block(ui.section("Your trips"))
            for t in plan:
                trip_card(view, t)
            st.caption(f"Remaining budget: about {euros(budget - result['spent'])}. "
                       "Every flight is a separate one-way ticket.")
            if result.get("curve"):
                budget_section(view, result["curve"], int(budget))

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