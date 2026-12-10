"""The plan tab's results: trip cards, trip details, map, country count, share image,
budget chart and the saved-plan comparison.

Each function takes a View: the page's data and the visitor's theme. It's passed in rather
than kept in module globals because Streamlit serves many visitors at once from one process,
and each has their own theme.
"""

from dataclasses import dataclass
from datetime import date
from urllib.parse import urlencode

import streamlit as st

import country_stats
import share
import site_chart
import site_style as ui
import trip_details
from fetch_data import booking_link
from hostels import hostel_link, stays
from site_format import HOME_NAMES, day_text, euros, flag, nights_text, why_text
from site_map import PLANNED_COLOR, PLANNED_COLOR_DARK, VISITED_COLOR, world_map
from site_queries import cached_card, country_info, map_points


@dataclass(frozen=True)
class View:
    countries: dict   # code -> country name
    places: dict      # IATA code -> city/airport name
    version: str      # site.db export time (cache key)
    theme: str        # "light" or "dark"

    @property
    def dark(self):
        return self.theme == "dark"

    @property
    def planned_color(self):
        return PLANNED_COLOR_DARK if self.dark else PLANNED_COLOR

    def place(self, code):
        return HOME_NAMES.get(code) or self.places.get(code) or code

    def name(self, code):
        return self.countries.get(code, code)


def html_block(markup):
    st.markdown(markup, unsafe_allow_html=True)


def show_map(v, visited_codes, plan):
    """Visited countries in grey, this plan's new countries in teal."""
    country_points, city_points = map_points(v.version)
    planned = {s["country"] for t in plan for s in t["stops"]}
    points = dict(country_points)
    for t in plan:  # zoom on the actual cities (country averages are off for e.g. France)
        for s in t["stops"]:
            if s["city"] in city_points:
                points[s["country"]] = city_points[s["city"]]
    whole = st.toggle("Show the whole world", key="whole_world")
    fig = world_map(visited_codes, planned, v.countries, points, whole_world=whole, dark=v.dark)
    st.plotly_chart(fig, use_container_width=True,
                    config={"displayModeBar": False, "scrollZoom": False, "staticPlot": False})
    html_block(f'<div class="ch-legend"><span class="sw" style="background:{v.planned_color}"></span>'
               f'New countries in this plan &nbsp;&nbsp; <span class="sw" style="background:'
               f'{VISITED_COLOR}"></span>Visited</div>')


def count_section(v, visited_codes, plan_countries):
    """"This plan adds 16 → 18 of 250 (7%)" and, folded away, the count per region."""
    stats = country_stats.country_stats(visited_codes, plan_countries)
    with st.expander(country_stats.plan_line(stats) or country_stats.headline(stats)):
        html_block(ui.region_bars(stats["by_region"], VISITED_COLOR, v.planned_color))
        st.caption(f"Grey: visited. Teal: new in this plan. We count {stats['total']} countries: "
                   "every ISO country code plus Kosovo, so territories like the Faroe Islands or "
                   "Gibraltar count on their own. Regions follow the UN's M49 standard.")


def share_card_section(v, visited_codes, plan_countries, budget):
    """A button that makes a PNG of the user's map, then shows it with a download button."""
    key = (tuple(sorted(visited_codes)), tuple(sorted(set(plan_countries))), int(budget), v.theme)
    if st.button("🖼️ Make an image of my map to share", use_container_width=True,
                 help="A picture of your visited and planned countries, ready to post."):
        st.session_state["card"] = key
    if st.session_state.get("card") == key:
        with st.spinner("Drawing your map…"):
            png = cached_card(*key, v.version)
        st.image(png, width=360)  # full width on a phone, not huge on a laptop
        st.download_button("⬇️ Download the image (PNG)", png, file_name="my-country-map.png",
                           mime="image/png", use_container_width=True)
        st.caption("Made just now for you and not saved anywhere.")


def leg_row(v, i, leg, n_legs):
    """(icon, what, when, amount) for one leg in a trip card's list."""
    route = f"{v.place(leg['from'])} → {v.place(leg['to'])}"
    if leg["kind"] == "ground":
        return ("🚆", route, f"{day_text(leg['dep'])} · train/bus ≈ {leg['hours']:g} h · {leg['label']}",
                euros(leg["price"]))
    icon = "🛫" if i == 0 else "🛬" if i == n_legs - 1 else "✈️"
    return (icon, route, f"{day_text(leg['dep'])} · {leg['label']}", euros(leg["price"]))


def trip_title(v, t):
    return " + ".join(f"{flag(k)} {v.name(k)}" for k in t["countries"])


def trip_card(v, t):
    """A trip: 1 country (round trip) or 2-3 countries (flights and train/bus between them)."""
    stops, legs = t["stops"], t["legs"]
    multi = len(stops) > 1
    with st.container(border=True):
        html_block(ui.trip_head(trip_title(v, t), euros(t["total"])))
        cities = " → ".join(v.place(s["city"]) for s in stops)
        html_block(f'<div class="ch-meta">{ui.e(cities)}<br>{t["first_day"]:%a %d %b} – '
                   f'{t["last_day"]:%a %d %b} · {nights_text(t["nights"])}</div>')
        html_block(ui.legs_list([leg_row(v, i, leg, len(legs)) for i, leg in enumerate(legs)]))
        parts = [f"Flights {euros(t['flight_cost'])}"]
        if t["ground_cost"]:
            parts.append(f"train/bus ≈ {euros(t['ground_cost'])}")
        parts.append(f"stay ≈ {euros(t['stay_cost'])} (rough daily budget)")
        st.caption(" + ".join(parts))
        html_block(f'<div class="ch-why">{ui.e(why_text(t, v.name))}</div>')
        if multi:
            st.warning("**Separate tickets.** If one flight or bus is late and you miss the next, "
                       "nobody owes you a new ticket. Leave time between legs.", icon="⚠️")
        with st.expander("Trip details: day by day, booking and hostels"):
            trip_details_view(v, t)


def trip_details_view(v, t):
    """Inside a trip card: itinerary, booking, train/bus notes, hostels, country info."""
    legs, multi = t["legs"], len(t["stops"]) > 1
    html_block(ui.section("Day by day", small=True))
    st.markdown(chr(10).join(f"- {line}" for line in trip_details.itinerary_lines(t, v.place)))
    st.caption("Flight times show when we know them; most cached prices only give the day. "
               + " · ".join(f"{v.place(c)}: {nights_text(n)}" for c, n in trip_details.nights_per_city(t)))

    ground = [leg for leg in legs if leg["kind"] == "ground"]
    if ground:
        html_block(ui.section("Train and bus", small=True))
        st.caption(trip_details.GROUND_EXPLAINER)
        for leg in ground:
            st.markdown(f"- **{v.place(leg['from'])} → {v.place(leg['to'])}**: {leg.get('note') or ''}")

    html_block(ui.section("Book", small=True))
    flights = [leg for leg in legs if leg["kind"] == "flight"]
    names = (["Book outbound", "Book return"] if len(flights) == 2 and not multi
             else [f"Book flight {i + 1}" for i in range(len(flights))])
    cols = st.columns(len(flights))
    for col, name, leg in zip(cols, names, flights):
        col.link_button(name, booking_link(leg["link"], leg["from"], leg["to"], str(leg["dep"])),
                        use_container_width=True)
    for city, check_in, check_out, hostelworld, booking in stay_links(v, t):
        st.link_button(f"🛏️ Find a hostel in {city}", hostelworld, use_container_width=True)
        st.caption(f"{check_in:%a %d %b} → {check_out:%a %d %b} · pick these dates on "
                   f"Hostelworld · or [search Booking.com with the dates]({booking})")
    st.caption("Stay costs in the plan are rough daily budgets, not hostel prices.")

    html_block(ui.section("Countries on this trip", small=True))
    info = country_info()
    for code in t["countries"]:
        facts = trip_details.country_facts(code, info)
        name = f"{flag(code)} **{v.name(code)}**"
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


def stay_links(v, trip):
    """[(city name, check_in, check_out, Hostelworld URL, Booking.com URL)] for each stop."""
    links = []
    for city, country, check_in, check_out in stays(trip):
        name, country_name = v.place(city), v.name(country)
        links.append((name, check_in, check_out,
                      hostel_link("hostelworld", name, country, country_name, check_in, check_out),
                      hostel_link("booking", name, country, country_name, check_in, check_out)))
    return links


def try_budget(b):
    st.session_state["budget"] = b
    st.session_state["auto_plan"] = True
    st.session_state.pop("saved", None)


def budget_section(v, curve, budget):
    """'What does more budget buy?': a small chart and buttons to re-plan at another budget."""
    html_block(ui.section("What does more budget buy?"))
    line = site_chart.takeaway(curve, budget)
    if line:
        html_block(f'<div class="ch-meta"><b>{ui.e(line)}</b></div>')
    st.plotly_chart(site_chart.budget_chart(curve, budget, dark=v.dark),
                    use_container_width=True, config={"displayModeBar": False})
    st.caption("Other budgets are quick estimates from the same trips (at least this many "
               "countries): plan with that budget to see the full plan.")
    bigger = [b for b, _, _ in curve if b > budget][:3]
    if bigger:
        cols = st.columns(len(bigger))
        for col, b in zip(cols, bigger):
            col.button(f"Plan with €{b:,}", key=f"try_{b}", on_click=try_budget, args=(b,),
                       use_container_width=True)


def saved_comparison(v, saved, spent, plan_countries):
    """'Saved on 8 Dec at €1,442 -> now €1,398' and what changed, for a saved plan link."""
    change = share.price_change(saved, spent, plan_countries)
    diff = change["diff"]
    trend = ("cheaper" if diff < 0 else "more expensive") if diff else "the same price"
    lines = [f"**Saved on {saved['date'].day} {saved['date']:%b} at {euros(saved['total'])} → now {euros(spent)}** "
             + (f"({euros(abs(diff))} {trend})" if diff else "(same price)")]
    names = lambda codes: ", ".join(f"{flag(c)} {v.name(c)}" for c in codes)
    if change["added"]:
        lines.append(f"New in the plan: {names(change['added'])}")
    if change["dropped"]:
        lines.append(f"No longer in the plan: {names(change['dropped'])}")
    if not change["added"] and not change["dropped"] and saved["countries"]:
        lines.append("Same countries as when you saved it.")
    lines.append("Prices are estimates and change often; the trips below use the latest data.")
    st.info(("  " + chr(10)).join(lines), icon="🔔" if diff < 0 else "📈" if diff > 0 else "✅")


def save_link_section(share_url, spent, plan_countries):
    """The 'Save or share this plan' link, with the total and today's date in it."""
    with st.expander("🔗 Save or share this plan"):
        save_url = (share_url + "&" + urlencode(
            share.saved_params(spent, plan_countries, date.today()), safe=","))
        st.code(save_url, language=None, wrap_lines=True)
        st.caption(f"Bookmark this link to check prices later: it plans again with the "
                   f"latest flight data and shows what changed since today "
                   f"({euros(spent)}). The link holds your choices and this "
                   "total only; nothing is stored on our server.")
