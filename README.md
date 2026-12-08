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
python fetch_data.py            # builds data.db (cities, airports, cached fares from CPH and MMX)
python explore.py               # cheapest countries you haven't visited
python stopover_finder.py ATH   # new countries to add on the way to Athens
```

Put your own countries in `visited.py` first.

Stopover finder options: `--months 2027-03 2027-04`, `--max-extra 60` (€ above direct),
`--min-hours 24 --max-hours 72` (how long you stay in the hub), `--no-fetch` (reuse saved data).

## Things to try once it runs

- Change `MARKET` in `fetch_data.py` ("dk", "se", "gb", ...) and compare how many fares each returns.
- Open `data.db` in a free viewer like DB Browser for SQLite and look around.
- Note how old the fares are: these are cached prices, so treat them as estimates.

## Next steps

The stopover finder (`stopover_finder.py`) works. The country maximizer
(choose the set of trips that adds the most new countries within a budget,
using OR-Tools) is planned.

1. **Denser fare data.** The cache returns only about one fare per day per
   query, so the stopover finder rarely finds a home → hub and a hub → destination
   flight a day or two apart. Compare markets (`MARKET` in `fetch_data.py`)
   and other permitted endpoints to get more fares.
2. **The website.** Put the tools behind a simple web page (FastAPI + React
   or Streamlit), hosted on Render.
