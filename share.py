"""
Shareable plans: the planner's inputs as URL query parameters, so a plan can be
bookmarked or sent to a friend. No accounts, nothing stored on the server.

    ?v=FR,DE&b=1500&d=2027-01-10_2027-05-31&n=2-8&c=3&mc=1&dep=thu,fri&ret=sun,mon
     &never=wed&busy=2027-03-15_2027-03-22&go=1

h home (a key from homes.py, e.g. CPH), v visited countries, b budget (€), d travel window, n nights per trip (min-max),
c countries per trip, mc nights in each country (at least), dep/ret/never weekdays,
busy up to 3 date ranges, go=1 shows the plan straight away.

A *saved* plan link also records what the plan looked like that day, so opening it later can
say what changed (prices are re-checked with the latest data; nothing is stored on the server):
st total in € on the save day, sd the save date, sc the new countries in the plan.

decode() never trusts the URL: unknown codes are dropped, numbers are clamped and
dates kept inside the window the data covers.
"""

from datetime import date

DAY_NAMES = ["Mon", "Tue", "Wed", "Thu", "Fri", "Sat", "Sun"]
MAX_BUSY = 3


def _dates(text):
    a, b = text.split("_")
    return date.fromisoformat(a), date.fromisoformat(b)


def _clamp(x, low, high):
    return max(low, min(high, x))


def encode(state):
    """Form state (the site's session_state keys) -> query parameters (dict of strings)."""
    params = {
        "v": ",".join(sorted(state["visited"])),
        "b": str(int(state["budget"])),
        "d": f"{state['window'][0]:%Y-%m-%d}_{state['window'][1]:%Y-%m-%d}",
        "n": f"{state['nights'][0]}-{state['nights'][1]}",
        "c": str(state["per_trip"]),
        "mc": str(state["min_country"]),
    }
    if state.get("home"):
        params = {"h": state["home"], **params}
    for key, param in (("depart_days", "dep"), ("return_days", "ret"), ("never_days", "never")):
        if state.get(key):
            params[param] = ",".join(d.lower() for d in state[key])
    busy = [f"{a:%Y-%m-%d}_{b:%Y-%m-%d}" for a, b in state.get("blocked", [])]
    if busy:
        params["busy"] = ",".join(busy)
    params["go"] = "1"
    return params


def saved_params(total, plan_countries, day):
    """The extra query parameters of a "save this plan" link."""
    return {"st": str(round(total)), "sd": f"{day:%Y-%m-%d}", "sc": ",".join(sorted(plan_countries))}


def price_change(saved, total, plan_countries):
    """Compare a saved plan with today's plan for the same choices.
    Returns {"diff": € now minus then, "added": [codes], "dropped": [codes]}."""
    now, then = set(plan_countries), set(saved["countries"])
    return {"diff": round(total) - saved["total"], "added": sorted(now - then),
            "dropped": sorted(then - now)}


def decode(params, countries, first_day, last_day, homes=()):
    """Query parameters -> form state, keeping only what's valid.

    countries: the country codes the visited list may contain.
    first_day, last_day: the dates the data covers.
    homes: the home keys the site offers (others are dropped).
    Returns a dict with only the keys present (and valid) in the URL.
    """
    state = {}

    def get(name):
        value = params.get(name)
        return value[0] if isinstance(value, list) else value

    try:
        if get("h") and get("h").upper() in homes:
            state["home"] = get("h").upper()
        if get("v") is not None:
            state["visited"] = [c for c in get("v").upper().split(",") if c in countries]
        if get("b"):
            state["budget"] = _clamp(int(float(get("b"))), 100, 20000)
        if get("d"):
            a, b = _dates(get("d"))
            a, b = _clamp(a, first_day, last_day), _clamp(b, first_day, last_day)
            if a <= b:
                state["window"] = (a, b)
        if get("n"):
            lo, hi = (int(x) for x in get("n").split("-"))
            lo, hi = _clamp(lo, 1, 14), _clamp(hi, 1, 14)
            state["nights"] = (min(lo, hi), max(lo, hi))
        if get("c"):
            state["per_trip"] = _clamp(int(get("c")), 1, 3)
        if get("mc"):
            state["min_country"] = _clamp(int(get("mc")), 1, 7)
        for param, key in (("dep", "depart_days"), ("ret", "return_days"), ("never", "never_days")):
            if get(param):
                names = {d.strip().capitalize()[:3] for d in get(param).split(",")}
                state[key] = [d for d in DAY_NAMES if d in names]
        if get("busy"):
            busy = []
            for part in get("busy").split(",")[:MAX_BUSY]:
                a, b = _dates(part)
                if first_day <= a <= b <= last_day:
                    busy.append((a, b))
            state["blocked"] = busy
    except (ValueError, TypeError):
        pass  # a broken link: keep whatever was valid before the error
    try:
        if get("st") and get("sd"):
            saved_day = date.fromisoformat(get("sd"))
            if saved_day <= date.today():
                state["saved"] = {"total": _clamp(int(float(get("st"))), 0, 100000), "date": saved_day,
                                  "countries": [c for c in (get("sc") or "").upper().split(",")
                                                if c in countries]}
    except (ValueError, TypeError):
        pass
    state["go"] = get("go") == "1"
    return state
