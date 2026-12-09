# Country Hopper (working name)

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
python maximizer.py --budget 3000      # the set of trips that adds the most new countries
python compare_markets.py              # how many fares each market returns
```

Put your own countries in `my_visited.py` (git-ignored; copy the `VISITED = {...}` format from
`visited.py`, which defaults to only DK and SE), and adjust the daily costs in `costs.csv`.
`AVOID` in `visited.py` (Russia and Belarus by default) lists countries that are never suggested.

`explore.py`, `stopover_finder.py` and `maximizer.py` take `--ignore-visited`, which treats
only DK and SE as visited, to show what a typical new user would see.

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

`daily_fetch.bat` runs `fetch_data.py` and appends its output (with a timestamp) to
`fetch.log`, which is git-ignored. To schedule it every day at 06:00 in PowerShell
(if the computer is asleep at 06:00, it runs as soon as it wakes):

```powershell
$action   = New-ScheduledTaskAction -Execute "C:\dev\country-hopper\daily_fetch.bat" -WorkingDirectory "C:\dev\country-hopper"
$trigger  = New-ScheduledTaskTrigger -Daily -At 6:00am
$settings = New-ScheduledTaskSettingsSet -StartWhenAvailable -AllowStartIfOnBatteries
Register-ScheduledTask -TaskName "Country Hopper fetch" -Action $action -Trigger $trigger -Settings $settings
```

Run it now: `Start-ScheduledTask "Country Hopper fetch"`. Remove it:
`Unregister-ScheduledTask "Country Hopper fetch"`. It only runs while you're logged in.

To refresh the route calendars as well, add `stopover_finder.py <city>` or
`maximizer.py --budget 3000` to the same command: they follow the same skip rules.

## Files

- `fetch_data.py`: fetches reference data and cached fares into `data.db`; shared fetch helpers
- `visited.py`: visited countries (default DK/SE), AVOID list, `is_new()`; `my_visited.py` (git-ignored) overrides it
- `costs.csv`: rough daily cost per country in € (edit to match how you travel)
- `explore.py`: cheapest new countries from home
- `stopover_finder.py`: new countries to add as a stopover on the way to a destination
- `maximizer.py`: trips that add the most new countries within a budget (OR-Tools)
- `compare_markets.py`: compares how many fares each Aviasales market returns
- `daily_fetch.bat`: runs `fetch_data.py` and logs to `fetch.log` (used by the scheduled task)
- `app.py`: the website (Streamlit); reads only `site.db`
- `site_data.py`: the website's data: downloads `site.db`, opens it read-only
- `export_site_db.py`: builds `site.db` from `data.db` and uploads it to the GitHub Release `data-latest`
- `render.yaml`, `requirements-site.txt`, `.streamlit/config.toml`: website hosting and settings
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

`app.py` is a Streamlit site with two tabs: "Plan my trips" (the maximizer) and
"Stopover finder". It's hosted on Render (`render.yaml`).

- **It never calls an API.** It only reads `site.db`, opened read-only, and runs with
  `SITE_MODE=1`, which makes every API function refuse to run. The server has no API keys.
- **Data flow:** your computer fetches (`daily_fetch.bat`), then `export_site_db.py` builds
  `site.db` (upcoming fares only, ~2 MB) and uploads it to the GitHub Release `data-latest`,
  replacing the old copy. The site downloads it and checks for a new copy every 6 hours.
  Uploading needs `GITHUB_TOKEN` in `.env` (fine-grained, this repo only, Contents: read and write).
- **Stopover destinations** shown on the site: `POPULAR_DESTINATIONS` in `stopover_finder.py`.
  Fetch their data with `python stopover_finder.py <CODE> --ignore-visited`.

Run it locally:

```bash
python export_site_db.py --no-upload
set SITE_MODE=1
set SITE_DB_LOCAL=site.db
streamlit run app.py
```

## Next steps

The stopover finder and the country maximizer both work.

1. **Affiliate links.** Get a Travelpayouts project ID (needs a live site), then finish
   `partner_link()` in `fetch_data.py` (see its TODO).
2. **The website.** Put the tools behind a simple web page (FastAPI + React
   or Streamlit), hosted on Render.
