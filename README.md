# Country Hopper (working name)

[![tests](https://github.com/Ethan-R162/country-hopper/actions/workflows/tests.yml/badge.svg)](https://github.com/Ethan-R162/country-hopper/actions/workflows/tests.yml)

Find the cheapest new countries to visit, including ones you can add on a stopover.

## Setup (about 20 minutes)

1. Sign up at travelpayouts.com, then join the **Aviasales** program inside it.
2. Copy your API token from the developer / API page in your Travelpayouts account.
3. Read the Aviasales program terms and check that showing its cached prices in your own tool is allowed.
4. In this folder:

```bash
python -m venv .venv
source .venv/bin/activate        # Windows: .venv\Scripts\activate
pip install -r requirements.txt
```

5. Create a file called `.env` in this folder containing one line (it's git-ignored, so the token stays private):

```
TRAVELPAYOUTS_TOKEN=your_token_here
```

## Run

```bash
python fetch_data.py                   # builds data.db: places + cached fares out of and back into CPH/MMX
python explore.py                      # cheapest countries you haven't visited
python stopover_finder.py ATH          # new countries to add on the way to Athens
python fetch_links.py                  # city-to-city fares between destinations (for multi-country trips)
python maximizer.py --budget 3000      # the set of trips that adds the most new countries
python compare_markets.py              # how many fares each market returns
python -m pytest                       # run the tests (about 5 seconds, no API calls)
```

Put your own countries in `my_visited.py` (git-ignored; copy the `VISITED = {...}` format from
`visited.py`, which defaults to only DK and SE), and adjust the daily costs in `costs.csv`.
`AVOID` in `visited.py` (Russia and Belarus by default) lists countries that are never suggested.

`explore.py`, `stopover_finder.py` and `maximizer.py` take `--ignore-visited`, which treats
only the home countries (DK and SE) as visited, to show what a typical new user would see.

### Home airports

`homes.py` lists the homes the tools can plan from: CPH (Copenhagen + Malmö, the default),
Stockholm (STO: ARN, NYO) and Berlin (BER, since 9 Dec 2026) have data and are on the website;
Amsterdam (AMS) works in code but has **no data fetched yet**. `fetch_data.py`, `explore.py`,
`maximizer.py` and `stopover_finder.py` take `--home KEY`; the home's countries always count
as visited. The website shows a "Flying from" choice with every home marked `ready=True`
that has fares in `site.db` (today CPH, STO and BER), and puts it in share links (`h=STO`).

Calls a new home would need (Aviasales, free; from dry-runs on 8 Dec 2026):

| Home | `fetch_data.py --home X` | `maximizer.py --home X` route calendars | per stopover destination |
|---|---|---|---|
| STO (2 airports), **fetched 8 Dec 2026** | 24 | 252 (21 cities) | ~75 (not fetched) |
| BER, **fetched 9 Dec 2026** | 12 | 252 (21 cities; 202 made, 50 already fresh) | ~50 (not fetched) |
| AMS | 12 | ~260 once its fares are in (12 before) | ~45 |
| CPH, for comparison | 24 | 264 | |

The maximizer picks its cities from the home's fares, so its dry-run before `fetch_data.py`
undercounts; CPH's 264 (22 cities × 6 months × 2 directions) is the better guide. After the
first fill, `fetch_data.py --home X` in the daily run adds about 13 calls a day (24 calls, the
next 2 months daily and the rest every 3 days); its route calendars, like CPH's, are refreshed
when their routes are in `watched_routes` (`fetch_links.py --daily`). City-to-city links
(`fetch_links.py`) are shared by all homes. To add a home: run the dry-runs, fetch, set
`ready=True` in `homes.py` and add its steps to `daily_fetch.bat`.

`maximizer.py` also takes weekday rules (default: any day):
`--depart-days thu,fri,sat` (days you can leave home), `--return-days sun,mon` (days you can fly
home) and `--blocked-weekdays wed` (no trip may include that day, e.g. a weekly class).
The website has the same choices, plus a "Weekends only" button.

Every script that calls the API takes `--dry-run` (print the planned calls, make none)
and `--refresh` (don't skip recently made calls; see "Running it every day"). `stopover_finder.py` and
`maximizer.py` also take `--no-fetch` (use only what's already in `data.db`).

Stopover finder options: `--months 2027-03 2027-04`, `--max-extra 60` (€ above direct),
`--min-hours 24 --max-hours 72` (how long you stay in the hub), `--max-hubs 10`,
`--max-flight-hours 12` (drop any leg longer than this, connections included).

Maximizer options: `--start 2027-02-01 --end 2027-05-31` (default: today to the end of the
fetched months), `--min-nights 2 --max-nights 4`,
`--blocked 2027-03-15:2027-03-22` (dates to avoid), `--max-flight-hours 12`, `--max-countries 15`
and `--cities-per-country 2` (how many routes to fetch calendars for). It prints which countries
had no row in `costs.csv` and used the €60/day default.

### Multi-country trips

`maximizer.py --countries-per-trip 3` (default 3; 1 = round trips only) also builds trips like
CPH → Budapest → Vienna → Bratislava → CPH. Each new country counts once in the plan, however
many trips could reach it.

- `--min-nights 2 --max-nights 8` limit the whole trip; `--min-country-nights 1` is the least
  time in each country.
- Legs between cities come from cached Aviasales fares (`fetch_links.py`) and from
  `ground_links.csv`: neighbour pairs by train or bus, with a rough price labelled
  "estimated train/bus price" and a note. **Edit that file by hand** (from_city, to_city, eur,
  hours, note; city codes as in `places`); each row works in both directions.
- A multi-country trip is only kept when it's cheaper than visiting those countries on
  separate round trips. Every leg is a separate ticket, so each such trip shows a risk warning.
- `--ics plan.ics` saves the plan as a calendar file (one event per trip, flights and booking
  links in the description).

`fetch_links.py` fetches route calendars between the 30 cheapest destination cities (each
to its 6 nearest within 1,500 km, about 210 routes, 6 months). Options: `--dry-run`,
`--daily` (the lighter daily refresh, see below), `--rank` (the city pairs that show up most in
good plans) and `--ignav-top N` (live ignav calendars for the top N pairs, 2 months; always
run it with `--dry-run` first).

## Running it every day

Cached prices change daily, and the cache fills in as people search, so fetching once a day
keeps the data fresh. `fetch_data.py` is safe to run as often as you like:

- **Nothing is deleted.** New fares are added; a fare for the same flight updates its price.
  Flights that have already departed stay in `data.db`, and the scripts ignore them.
- **Next 2 months: refetched daily.** Calls for those months are skipped only if they were
  made in the last 20 hours, so a daily run always refreshes them.
- **Later months: every 3 days.** Their prices change slowly.
- **Reference data (countries, cities, airports): once a week.**
- The month window rolls forward by itself: always the current month + the next 5
  (`MONTHS_AHEAD` in `fetch_data.py`).
- `--dry-run` shows what a run would fetch; `--refresh` refetches everything.

`daily_fetch.bat` runs the fetch steps and appends their output (with a timestamp) to
`fetch.log`, which is git-ignored. It exits with 1 if any step failed. It also:

- first makes a **weekly backup** of `data.db` (`backup_db.py`: a consistent copy in the
  git-ignored `backups/`, keeping the last 4; restore by copying one over `data.db`);
- last appends a **one-line health check** (`data_health.py --summary`): coverage per home,
  stale calendars, price outliers, failed steps/calls, empty answers and whether the upload
  worked. `python data_health.py` prints the full report (per home and month).
The scheduled task runs it through `daily_task.py` with `pythonw.exe`, so **no window
appears**. `daily_task.py`:

- keeps the PC awake while it runs (a PC woken by the task would otherwise go back to sleep);
- retries the run up to 3 times, 15 minutes apart, if a step fails (recently made calls
  are skipped, so a retry only redoes what's missing);
- writes the date to `daily_done.txt` (git-ignored) when a run finishes, and does nothing if
  today's run is already done.

Set up the task once (or again after changes):

```powershell
powershell -ExecutionPolicy Bypass -File register_daily_task.ps1
```

It runs daily at 06:00 and **wakes the PC** for it, also starts at logon (to catch up on a
missed or interrupted run), keeps going on battery, and may run up to 3 hours. Waking needs
"Allow wake timers" on in the Windows power plan (on by default when plugged in; off on
battery). Run it now: `Start-ScheduledTask "Country Hopper fetch"` (or
`python daily_task.py --force`). Remove it: `Unregister-ScheduledTask "Country Hopper fetch"`.
It only runs while you're logged in (or at logon).

To refresh the route calendars as well, add `stopover_finder.py <city>` or
`maximizer.py --budget 3000` to the same command: they follow the same skip rules.

`daily_fetch.bat` also runs `fetch_links.py --daily` before exporting `site.db`. City pairs
in `watched_routes` or in multi-country trips of the top plans are refreshed on the normal
schedule; all other city-to-city routes once a week. That's about 450 Aviasales calls a day
(about 10 minutes) instead of about 700.

## Files

- `fetch_data.py`: fetches reference data and cached fares into `data.db`; shared fetch helpers
- `visited.py`: visited countries (default DK/SE), AVOID list, `is_new()`; `my_visited.py` (git-ignored) overrides it
- `homes.py`: home airports (`--home`; CPH is the default; CPH, STO and BER have data)
- `costs.csv`: rough daily cost per country in € (edit to match how you travel)
- `explore.py`: cheapest new countries from home
- `stopover_finder.py`: new countries to add as a stopover on the way to a destination
- `maximizer.py`: trips (single- or multi-country) that add the most new countries within a budget (OR-Tools)
- `fetch_links.py`: city-to-city fares between destinations; daily/weekly refresh; top-pair ranking
- `ground_links.csv`: hand-edited train/bus links between neighbour cities (estimated prices)
- `compare_markets.py`: compares how many fares each Aviasales market returns
- `daily_fetch.bat`: runs `fetch_data.py` and `fetch_links.py --daily`, exports `site.db`, logs to `fetch.log`
- `daily_task.py`, `register_daily_task.ps1`: the hidden scheduled run (wakes the PC, retries) and its setup
- `app.py`: the website (Streamlit); reads only `site.db`
- `run_site.py`: starts the website and warms it up in the background (Render's start command)
- `site_queries.py`, `site_plan_view.py`, `site_format.py`: the website's cached data reads, plan results and text helpers
- `share_card.py`, `make_world.py`, `data/world.json`, `fonts/`: the shareable map image (Pillow, Natural Earth outlines, Inter TTF)
- `country_stats.py`, `country_regions.csv`: the country counter (250 codes: ISO 3166-1 + XK; regions from UN M49)
- `data_health.py`: coverage, stale data, outliers, failed calls and upload check (full report or `--summary`)
- `backup_db.py`: weekly rotating backups of `data.db` in `backups/` (keeps 4)
- `site_data.py`: the website's data: downloads `site.db`, opens it read-only
- `site_map.py`: the world map on the plan tab (Plotly); `iso3.csv` maps country codes for it (XK → XKX)
- `site_ics.py`: builds the "Add to calendar" `.ics` file
- `hostels.py`: "Find a hostel" links (Hostelworld city page, Booking.com with dates) per stop
- `share.py`: puts the plan inputs in the URL and reads them back; saved-plan totals and `price_change()`
- `brand.py`, `make_brand_assets.py`, `static/`: the name and texts in one place; favicon, app icon, link-preview image, Inter font
- `site_style.py`: the website's CSS and HTML helpers (light and dark)
- `patch_streamlit_head.py`: title, description, link-preview tags and favicon in Streamlit's page (Render build)
- `trip_details.py`, `country_info.csv`: day-by-day itinerary; Schengen, currency and travel-advice links per country (with source and last-checked date; no visa rules)
- `site_chart.py`: the "What does more budget buy?" chart
- `quick_visited.py`: region shortcuts and pasted country names for the visited list
- `docs/`: research and plans (accommodation data, Streamlit design note, email alerts plan) and `decisions.md`, the log of decisions made while building
- `slow_cpu_check.py`: times a few plans on a throttled CPU (Windows), like a small server
- `tests/`, `pytest.ini`: tests for the core logic (`python -m pytest`); `.github/workflows/tests.yml` runs them on every push
- `export_site_db.py`: builds `site.db` from `data.db` and uploads it to the GitHub Release `data-latest`
- `render.yaml`, `requirements-site.txt`, `.streamlit/config.toml`: website hosting and settings (versions pinned; `requirements.txt` adds the local-only packages)
- `ignav.py`: ignav.com client: live cheapest-dates calendars (direct flights) into `fares`, with a free-quota guard
- `fill_ignav.py`: fills ignav calendars for home <-> 25 destinations (`--dry-run`, `--daily`, `--allow-paid`)
- `ignav_test.py`: one-off test of the ignav.com live-price API (max 30 calls; needs `IGNAV_API_KEY` in `.env`; saves responses to the git-ignored `ignav_results/`)

## Where the data comes from

- `prices_for_dates`: cached fares from one place to everywhere (or everywhere to one place),
  roughly one per day.
- `grouped_prices` ("route calendars"): the cheapest cached fare for each day on one route.
  The stopover finder and maximizer fetch these for the routes they need.
- The cache only holds what people have searched recently, so the next month or two are
  much fuller than months further ahead.
- Every call is recorded in the `fetch_log` table, which is how recent calls get skipped.

## Live prices from ignav

Aviasales gives cached prices for few days, mostly in the next month or two. ignav.com
gives a live price for (almost) every day, months ahead. Setup: put `IGNAV_API_KEY=...`
in `.env`. The first 1,000 requests are free (once); after that $2 per 1,000.

```bash
python fill_ignav.py --dry-run        # how many calls, and free requests left afterwards
python fill_ignav.py                  # home <-> 25 cheapest new-country cities, 6 months (~324 calls)
python stopover_finder.py ATH --ignav # also live calendars for hub -> ATH and home -> ATH (2 months)
```

- One call = one route for one month (up to 31 days), **direct flights only**.
- A run is refused if it would leave fewer than 100 free requests (`--allow-paid` overrides).
  A billing or key error stops the run at once.
- Prices go into `fares` with `source = 'ignav'` and `observed_at`. Scripts read the
  `current_fares` view: when ignav has a price for a route on a day, it replaces the
  Aviasales prices for that route and day.
- ignav prices have a date but no time, airline or duration. The route's usual direct
  flight time is copied from Aviasales data when known; a direct flight with unknown
  duration passes `--max-flight-hours`. With date-only legs the stopover stay is counted
  in nights instead of hours.
- Labels: "cached estimate" (Aviasales) or "live price, checked HH:MM (cheapest that day)"
  (ignav, Copenhagen time).
- Booking links always go to Aviasales, even for ignav prices.
  **They don't earn commission yet:** see `TODO(affiliate)` in `fetch_data.py`.
- Daily refresh of routes people used (`watched_routes`, next 2 months): set
  `IGNAV_DAILY = True` in `ignav.py` once billing is set up. About $0.12 per route and
  direction per month.

## The website

`app.py` is a Streamlit site with three tabs, hosted on Render (`render.yaml`):

- **Plan trips** (the maximizer): visited countries, budget, dates, nights, countries per trip,
  weekday pills with a "Weekends only" button, and busy dates. Visited countries can be added
  by region or pasted as a list ("Add many at once", `quick_visited.py`). The result shows:
  - the plan as stat boxes and a map (visited vs. planned countries);
  - one card per trip with a "Trip details" expander: the day-by-day plan, train/bus notes,
    booking and hostel links, and per country Schengen, currency and official travel-advice
    links (`trip_details.py`, `country_info.csv`);
  - "What does more budget buy?": new countries at ½× to 2× the budget, as quick estimates
    (`site_chart.py`, `maximizer.budget_curve`);
  - an "Add to calendar (.ics)" download that includes the day-by-day plan;
  - "Make an image of my map to share": a 1080×1350 PNG card of visited and planned countries
    with the counts and the site's name, drawn on the server with Pillow (`share_card.py`,
    outlines from Natural Earth in `data/world.json`, rebuilt with `make_world.py`; Inter TTF in
    `fonts/`), made on request and never stored;
  - the country counter: "You've visited 2 of the 250 countries we count (<1%)" under the
    visited list, and "This plan adds 16 → 18 of 250" with a bar per UN M49 region
    (`country_stats.py`, `country_regions.csv`);
  - a save/share link. All inputs go in the URL (no accounts). The save link also records
    the plan's total, date and countries, so opening it later shows "Saved on 8 Dec at
    €1,508 → now €1,451" and which countries changed. Nothing is stored on the server.
- **Cheapest flights**: the cheapest new countries from home as cards, with price label, date and
  booking link.
- **Stopovers**: the stopover finder.

**Look and feel.**
- `.streamlit/config.toml` holds the light and dark theme (teal accent; the visitor's device
  picks) and the self-hosted Inter font (`static/fonts`, so there are no Google Fonts calls).
- `site_style.py` has the CSS and HTML pieces (hero, stat boxes, trip headers, empty states).
- The name, headline and descriptions live in `brand.py`. After changing them, run
  `python make_brand_assets.py` to redraw the favicon and link-preview image in `static/`.
- Render's build runs `patch_streamlit_head.py`, which puts the title, description,
  link-preview (Open Graph) tags and favicon into Streamlit's page.
- The hero's example ("€1,500 → 16 new countries") is worked out by `export_site_db.py` and
  stored in `site.db`.
- `docs/streamlit_design_note.md` covers what Streamlit can't do and when to move off it.

**Code layout.** `app.py` is the page (form, tabs, About). `site_queries.py` has the cached
reads of `site.db`, `site_plan_view.py` the plan results (trip cards, details, map, counter,
share image, budget chart, save link) and `site_format.py` small text helpers.

**Fast first visit.** Render starts the site with `python run_site.py` (not `streamlit run`):
it starts Streamlit and, in the background, imports OR-Tools, downloads `site.db`, reads the
flights for every home and draws one map, so the first visitor after a deploy doesn't wait
for that (about 22 s → 14 s at 0.1 core). The flights are kept once per `site.db` in
`site_data.legs_for()`, shared by all visitors.

A plan is cut off after 6.5 seconds (`SITE_PLAN_SECONDS`); on a slow server, building trips
stops adding 2nd/3rd countries after 60% of that (`BUILD_SHARE`, cheapest trips first; the
solver then gets whatever time is left, at least 0.3 s), and
the site keeps the loaded flights in memory between visitors (the best plan found so far is shown). On Render,
`SOLVER_WORKERS=1` keeps the solver to one thread; `slow_cpu_check.py` checks that plans
stay under 10 seconds on a slow CPU. The site warns when `site.db` is more than 3 days old.

Every stop of a planned trip gets a **"Find a hostel in <city>"** button (Hostelworld) and a
smaller Booking.com link, also in the calendar file. Both are built by `hostel_link()` in
`hostels.py` (one place to switch to affiliate links: see its `TODO(affiliate)`).
Booking.com links carry the city and the check-in/check-out dates. Hostelworld links open the
city page, where you pick the dates: Hostelworld only takes dates with its own numeric city ID,
which we don't have. Stay costs in plans are rough daily budgets, not hostel prices.

At the bottom, a collapsible **About** section (text in `site_about.py`) explains how it works
and where prices come from, has a data coverage line (countries per home, months, last
update; worked out from `site.db`), the affiliate disclosure and a privacy note. The contact
line reads the `SITE_CONTACT` environment variable (set it in the Render dashboard, so your
email isn't in the public repo); without it, it says "Contact details coming soon."

- **It never calls an API.** It only reads `site.db`, opened read-only, and runs with
  `SITE_MODE=1`, which makes every API function refuse to run. The server has no API keys.
- **Data flow:** your computer fetches (`daily_fetch.bat`), then `export_site_db.py` builds
  `site.db` (upcoming fares only, ~11 MB) and uploads it to the GitHub Release `data-latest`,
  replacing the old copy. The site downloads it and checks for a new copy every 6 hours.
  Uploading needs `GITHUB_TOKEN` in `.env` (fine-grained, this repo only, Contents: read and write).
- **Stopover destinations** shown on the site: `POPULAR_DESTINATIONS` in `stopover_finder.py`.
  Fetch their data with `python stopover_finder.py <CODE> --ignore-visited`.

Run it locally:

```bash
python export_site_db.py --no-upload
set SITE_MODE=1
set SITE_DB_LOCAL=site.db
python run_site.py          # or: streamlit run app.py (no warm-up)
```

## Next steps

The stopover finder, the maximizer (with multi-country trips) and the website all work.

1. **Affiliate links.** Get a Travelpayouts project ID (the site is live now), then finish
   `partner_link()` in `fetch_data.py` (see its TODO).
2. **ground_links.csv.** Check the rough train/bus prices and add routes.
3. **ignav for top city pairs.** `python fetch_links.py --ignav-top 29 --dry-run`, then without
   `--dry-run` if the numbers look right.
