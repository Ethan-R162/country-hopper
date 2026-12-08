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
export TRAVELPAYOUTS_TOKEN=your_token_here   # Windows: set TRAVELPAYOUTS_TOKEN=...
```

## Run

```bash
python fetch_data.py   # builds data.db (cities, airports, cached fares from CPH and MMX)
python explore.py      # cheapest countries you haven't visited
```

Edit `VISITED` in `explore.py` with your own countries first.

## Things to try once it runs

- Change `MARKET` in `fetch_data.py` ("dk", "se", "gb", ...) and compare how many fares each returns.
- Open `data.db` in a free viewer like DB Browser for SQLite and look around.
- Note how old the fares are: these are cached prices, so treat them as estimates.

## Next step

The stopover finder: for a trip A → C, find a hub B in a new country where
A → B plus B → C costs only a little more than A → C.
