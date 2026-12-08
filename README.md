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

Put your own countries in `visited.py` first, and adjust the daily costs in `costs.csv`.

Every script that calls the API takes `--dry-run` (print the planned calls, make none)
and `--refresh` (don't skip calls made in the last 3 days). `stopover_finder.py` and
`maximizer.py` also take `--no-fetch` (use only what's already in `data.db`).

Stopover finder options: `--months 2027-03 2027-04`, `--max-extra 60` (€ above direct),
`--min-hours 24 --max-hours 72` (how long you stay in the hub), `--max-hubs 10`.

Maximizer options: `--start 2027-02-01 --end 2027-05-31`, `--min-nights 2 --max-nights 4`,
`--blocked 2027-03-15:2027-03-22` (dates to avoid), `--max-countries 15`
and `--cities-per-country 2` (how many routes to fetch calendars for).

## Files

- `fetch_data.py`: fetches reference data and cached fares into `data.db`; shared fetch helpers
- `visited.py`: your visited countries (shared by all scripts)
- `costs.csv`: rough daily cost per country in € (edit to match how you travel)
- `explore.py`: cheapest new countries from home
- `stopover_finder.py`: new countries to add as a stopover on the way to a destination
- `maximizer.py`: trips that add the most new countries within a budget (OR-Tools)
- `compare_markets.py`: compares how many fares each Aviasales market returns

## Where the data comes from

- `prices_for_dates`: cached fares from one place to everywhere (or everywhere to one place),
  roughly one per day.
- `grouped_prices` ("route calendars"): the cheapest cached fare for each day on one route.
  The stopover finder and maximizer fetch these for the routes they need.
- The cache only holds what people have searched recently, so the next month or two are
  much fuller than months further ahead.
- Every call is recorded in the `fetch_log` table and skipped for 3 days afterwards.

## Next steps

The stopover finder and the country maximizer both work.

1. **Denser fare data.** Route calendars helped, but months further ahead are still thin,
   and comparing markets added almost nothing (all six returned the same fares).
   Next ideas: search a few more permitted routes or endpoints, and refetch regularly as
   the cache fills in.
2. **The website.** Put the tools behind a simple web page (FastAPI + React
   or Streamlit), hosted on Render.
