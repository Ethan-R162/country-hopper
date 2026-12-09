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

from datetime import date, datetime, timedelta

import streamlit as st

import site_data
from fetch_data import MONTHS, USER_TZ, booking_link, price_label, upcoming_months
from maximizer import last_day_of, plan_trips
from stopover_finder import POPULAR_DESTINATIONS, find_options
from visited import AVOID, TYPICAL_VISITED

st.set_page_config(page_title="Country Hopper", page_icon="✈️", layout="centered")
# Less empty space above the title (noticeable on phones).
st.markdown("<style>.block-container {padding-top: 2rem;}</style>", unsafe_allow_html=True)

HOME_NAMES = {"CPH": "Copenhagen", "MMX": "Malmö", "MMA": "Malmö"}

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


@st.cache_data(ttl=3600, show_spinner=False)
def cached_plan(visited, budget, start, end, min_nights, max_nights, blocked,
                depart_days, return_days, blocked_weekdays, version):
    conn = db()
    result = plan_trips(conn, set(visited), budget, start, end, min_nights, max_nights,
                        blocked=list(blocked), time_limit=10, depart_days=depart_days,
                        return_days=return_days, blocked_weekdays=blocked_weekdays)
    conn.close()
    return result


@st.cache_data(ttl=3600, show_spinner=False)
def cached_options(destination, visited, version):
    conn = db()
    baseline, options = find_options(conn, destination, set(visited), upcoming_months())
    conn.close()
    return (tuple(baseline) if baseline else None), [dict(r) for r in options]


@st.cache_data(ttl=3600, show_spinner=False)
def stopover_destinations(version):
    """The popular destinations that actually have data."""
    conn = db()
    have = {r[0] for r in conn.execute(
        "SELECT DISTINCT destination FROM current_fares WHERE origin_airport NOT IN ('CPH', 'MMX')")}
    conn.close()
    return [d for d in POPULAR_DESTINATIONS if d in have]


# ---------- Small helpers ----------

DAY_NAMES = ["Mon", "Tue", "Wed", "Thu", "Fri", "Sat", "Sun"]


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


def updated_text(info):
    exported = info.get("exported_at")
    if not exported:
        return ""
    t = datetime.fromisoformat(exported).astimezone(USER_TZ)
    return f"Flight data updated {t:%d %b, %H:%M} (Copenhagen time)."


# ---------- Page ----------

try:
    countries, places, info = reference(data_file())
except Exception:
    st.error("Flight data isn't available right now. Please try again in a few minutes.")
    st.stop()
version = info.get("exported_at", "")


def place(code):
    return HOME_NAMES.get(code) or places.get(code) or code


st.markdown("## ✈️ Country Hopper")
st.markdown("**Find the cheapest way to visit new countries from Copenhagen and Malmö**, "
            "including extra countries you can add on the way.")
st.caption("Prices are estimates: *cached estimates* can be days old, and even *live prices* "
           f"change quickly. Always check the price before you book. {updated_text(info)}")

codes = sorted(countries, key=lambda c: countries[c])
visited = st.multiselect(
    "Countries you've already visited",
    options=[c for c in codes if c not in AVOID],
    default=[c for c in sorted(TYPICAL_VISITED) if c in countries],
    format_func=lambda c: f"{flag(c)} {countries[c]}",
    placeholder="Type to search…",
)
visited_key = tuple(sorted(set(visited) | TYPICAL_VISITED))  # home countries always count

plan_tab, stopover_tab = st.tabs(["🗺️ Plan my trips", "🔀 Stopover finder"])

# ---------- Tab 1: maximizer ----------

with plan_tab:
    st.markdown("Pick a budget and dates, and we'll choose the round trips from home that "
                "add the **most new countries**.")
    data_end = last_day_of(MONTHS[-1])
    tomorrow = date.today() + timedelta(days=1)
    budget = st.number_input("Total budget in € (flights + stay)", min_value=100, max_value=20000,
                             value=1500, step=100)
    window = st.date_input("When can you travel?", value=(tomorrow, data_end),
                           min_value=tomorrow, max_value=data_end, format="DD/MM/YYYY")
    nights = st.slider("Nights per trip", min_value=1, max_value=7, value=(2, 4))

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
            r = st.date_input(f"Busy period {i + 1}", value=(), min_value=tomorrow,
                              max_value=data_end, format="DD/MM/YYYY", key=f"blocked{i}")
            if isinstance(r, (tuple, list)) and len(r) == 2:
                blocked.append((r[0], r[1]))

    if st.button("Plan my trips", type="primary", use_container_width=True):
        if not (isinstance(window, (tuple, list)) and len(window) == 2):
            st.warning("Pick both a start and an end date.")
        else:
            # Remember what was asked, so the results stay while you edit the form.
            st.session_state["plan_args"] = (
                visited_key, float(budget), window[0], window[1], nights[0], nights[1],
                tuple(blocked), day_numbers("depart_days"), day_numbers("return_days"),
                day_numbers("never_days"))

    if "plan_args" in st.session_state:
        args = st.session_state["plan_args"]
        budget = args[1]
        with st.spinner("Finding the best set of trips…"):
            result = cached_plan(*args, version)
        plan = result["plan"]
        if result["weekday_rules_block"]:
            st.info("No trips fit your day choices. Try allowing more departure or return days.")
        elif not result["candidates"]:
            st.info("No round trips found for those dates. Try a wider date range.")
        elif not plan:
            st.info("Nothing fits that budget. Try a bigger budget or more flexible dates.")
        else:
            st.success(f"**{len(plan)} new countries** for about **{euros(result['spent'])}** "
                       f"of your {euros(budget)}")
            for t in plan:
                with st.container(border=True):
                    st.markdown(f"#### {flag(t['country'])} {countries.get(t['country'], t['country'])}"
                                f" · {place(t['city'])}")
                    st.markdown(f"{t['first_day']:%a %d %b} → {t['last_day']:%a %d %b} · "
                                f"**{nights_text(t['nights'])}** · about **{euros(t['total'])}**")
                    st.caption(f"Flights {euros(t['out_price'] + t['ret_price'])} + "
                               f"stay ≈ {euros(t['stay_cost'])} (rough daily budget)")
                    st.markdown(
                        f"🛫 {euros(t['out_price'])} · {place(t['home_out'])} → {place(t['city'])} · "
                        f"*{t['out_label']}*  \n"
                        f"🛬 {euros(t['ret_price'])} · {place(t['city'])} → {place(t['home_back'])} · "
                        f"*{t['ret_label']}*")
                    c1, c2 = st.columns(2)
                    c1.link_button("Book outbound", booking_link(
                        t["out_link"], t["home_out"], t["city"], str(t["out_dep"])), use_container_width=True)
                    c2.link_button("Book return", booking_link(
                        t["ret_link"], t["city"], t["home_back"], str(t["ret_dep"])), use_container_width=True)
            st.caption(f"Remaining budget: about {euros(budget - result['spent'])}. "
                       "Each trip is booked as two one-way tickets.")

# ---------- Tab 2: stopover finder ----------

with stopover_tab:
    st.markdown("Already going somewhere? Stop for a night or more in a **new country on the way**, "
                "often for little or no extra cost.")
    dests = stopover_destinations(version)
    if not dests:
        st.info("No stopover data right now.")
    else:
        dest = st.selectbox("Where are you going?", dests,
                            format_func=lambda d: f"{place(d)} ({d})")
        st.warning(SEPARATE_TICKETS, icon="⚠️")
        baseline, options = cached_options(dest, visited_key, version)
        if baseline:
            st.markdown(f"Flying from home to {place(dest)}: from **{euros(baseline[0])}** "
                        f"({price_label(baseline[1], baseline[2])}).")
        if not options:
            st.info("No stopovers in new countries found for this destination right now.")
        for o in options:
            with st.container(border=True):
                diff = ""
                if baseline:
                    d = o["total"] - baseline[0]
                    diff = (f" · **{euros(-d)} cheaper** than flying direct" if d < 0
                            else f" · {euros(d)} more than flying direct")
                st.markdown(f"#### {flag(o['hub_country'])} {o['hub_country_name'] or o['hub_country']}"
                            f" via {o['hub_name'] or o['hub']}")
                stay = f"{o['stop_hours']:.0f} hours" if o["in_hours"] else nights_text(o["stop_nights"])
                st.markdown(f"Total **{euros(o['total'])}**{diff} · stay {stay}")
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
