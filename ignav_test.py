"""
One-off test of the ignav.com live flight-price API (at most 30 calls).

Questions it answers:
  1. Do Ryanair and Wizz Air fares show up?
  2. How do live ignav prices compare with our cached Aviasales prices for the
     same flight on the same day?
  3. Can ignav's cheapest-dates calendar fill the gaps in our data, including
     months further ahead?
  4. Where do its booking links go (airline or travel agency)?

    python ignav_test.py --dry-run   # show planned calls, make none (no key needed)
    python ignav_test.py             # run (needs IGNAV_API_KEY in .env)

Every response is saved in ignav_results/ (git-ignored). A rerun reuses the saved
files instead of calling the API again, so the free quota is only spent once.
"""

import argparse
import json
import os
import sqlite3
import time
from datetime import date, timedelta
from pathlib import Path
from urllib.parse import urlparse

import requests

from fetch_data import DB_PATH  # also loads .env

API = "https://ignav.com/api"
KEY = os.environ.get("IGNAV_API_KEY")
MARKET = "DK"            # Danish market: prices come back in DKK
DKK_PER_EUR = 7.46       # the krone is pegged to the euro (ERM II), so a fixed rate is fine
MAX_CALLS = 30           # hard cap on real API calls in one run
RESULTS = Path("ignav_results")

LOW_COST = {"FR": "Ryanair", "W6": "Wizz Air", "W4": "Wizz Air Malta", "W9": "Wizz Air UK"}

# Routes to price, with the airline whose cheapest direct Aviasales fare we compare against.
ONE_WAY_ROUTES = [
    # Ryanair
    ("CPH", "STN", "FR"), ("CPH", "BGY", "FR"), ("CPH", "KRK", "FR"),
    ("CPH", "BUD", "FR"), ("CPH", "AGP", "FR"), ("MMX", "STN", "FR"),
    # Wizz Air
    ("MMX", "BEG", "W6"), ("CPH", "WAW", "W6"), ("MMX", "TIA", "W4"), ("MMX", "CLJ", "W4"),
    # Control group: other airlines
    ("MMX", "ARN", "SK"), ("CPH", "FAE", "RC"), ("CPH", "BEG", "JU"),
    ("CPH", "OSL", "DY"), ("CPH", "LGW", "D8"), ("CPH", "ZRH", "WX"),
]

# Calendars: (origin, destination, start, end). Near = the next month, far = April.
TOMORROW = date.today() + timedelta(days=1)
CALENDARS = [
    ("CPH", "STN", TOMORROW, TOMORROW + timedelta(days=30), "near"),
    ("MMX", "BEG", TOMORROW, TOMORROW + timedelta(days=30), "near"),
    ("CPH", "BUD", TOMORROW, TOMORROW + timedelta(days=30), "near"),
    ("CPH", "STN", date(2027, 4, 1), date(2027, 4, 30), "far"),
    ("MMX", "BEG", date(2027, 4, 1), date(2027, 4, 30), "far"),
]

BOOKING_LINK_ROUTES = [("CPH", "STN"), ("MMX", "BEG")]  # one Ryanair, one Wizz

calls_made = 0


# ---------- API with saved results and a hard call cap ----------

def call_api(name, path, body, dry_run):
    """POST to ignav, or reuse ignav_results/<name>.json if we already have it.

    Returns the parsed JSON, or {"error": ...}. Retries once on the errors the
    docs say are worth retrying (424 unable_to_complete_request, 503).
    """
    global calls_made
    saved = RESULTS / f"{name}.json"
    if saved.exists():
        return json.loads(saved.read_text(encoding="utf-8"))
    if dry_run:
        print(f"    would call POST {path}  {json.dumps(body)}")
        calls_made += 1
        return None

    for attempt in (1, 2):
        if calls_made >= MAX_CALLS:
            print(f"  call cap ({MAX_CALLS}) reached, skipping {name}")
            return {"error": "call cap reached"}
        calls_made += 1
        r = requests.post(f"{API}{path}", json=body, headers={"X-Api-Key": KEY}, timeout=60)
        data = r.json() if r.headers.get("content-type", "").startswith("application/json") else {}
        code = (data.get("error") or {}).get("code")
        retry = r.status_code == 503 or (r.status_code == 424 and code == "unable_to_complete_request")
        if retry and attempt == 1:
            time.sleep(int(r.headers.get("Retry-After", 3)))
            continue
        break

    result = data if r.ok else {"error": data.get("error") or r.text[:200], "status": r.status_code}
    if r.status_code in (401, 402, 403, 429):  # key / billing problems: stop everything
        raise SystemExit(f"Stopping: HTTP {r.status_code} {result['error']}")
    saved.write_text(json.dumps(result, indent=1), encoding="utf-8")
    time.sleep(0.5)
    return result


def eur(price):
    """ignav price object -> euros."""
    if not price:
        return None
    amount, currency = price["amount"], price["currency"]
    return amount / DKK_PER_EUR if currency == "DKK" else amount if currency == "EUR" else None


# ---------- The Aviasales side, from data.db ----------

def aviasales_fare(conn, origin, dest, airline):
    """Cheapest direct cached fare on this route with this airline in the next 60 days."""
    return conn.execute(
        """SELECT substr(departure_at, 1, 10), price, flight_number, airline, fetched_at
           FROM fares
           WHERE origin_airport = ? AND destination_airport = ? AND airline = ? AND transfers = 0
             AND departure_at >= date('now', '+1 day') AND departure_at < date('now', '+60 day')
           ORDER BY price LIMIT 1""",
        (origin, dest, airline),
    ).fetchone()


def aviasales_days(conn, origin, dest, start, end):
    """How many days in the window have at least one cached fare (any airline)."""
    return conn.execute(
        """SELECT COUNT(DISTINCT substr(departure_at, 1, 10)) FROM fares
           WHERE origin_airport = ? AND destination_airport = ?
             AND substr(departure_at, 1, 10) BETWEEN ? AND ?""",
        (origin, dest, start.isoformat(), end.isoformat()),
    ).fetchone()[0]


# ---------- Tests ----------

def first_segment(itinerary):
    segs = itinerary.get("outbound", {}).get("segments") or [{}]
    return segs[0]


def test_one_way(conn, dry_run):
    print("\n1) One-way searches: same route and date as a cached Aviasales fare")
    rows = []
    for origin, dest, airline in ONE_WAY_ROUTES:
        fare = aviasales_fare(conn, origin, dest, airline)
        if not fare:
            print(f"  {origin}-{dest} {airline}: no cached direct fare in the next 60 days, skipped")
            continue
        day, av_price, flight_no, _, _ = fare
        body = {"origin": origin, "destination": dest, "departure_date": day, "market": MARKET}
        res = call_api(f"oneway_{origin}_{dest}_{day}", "/fares/one-way", body, dry_run)
        if res is None or "error" in res:
            rows.append((origin, dest, day, airline, flight_no, av_price, None, None, None, None,
                         (res or {}).get("error")))
            continue

        its = res.get("itineraries", [])
        carriers = {first_segment(i).get("marketing_carrier_code") for i in its}
        cheapest = min(its, key=lambda i: i["price"]["amount"], default=None)
        same = [i for i in its
                if first_segment(i).get("marketing_carrier_code") == airline
                and str(first_segment(i).get("flight_number", "")).lstrip("0") == str(flight_no).lstrip("0")
                and len(i["outbound"].get("segments", [])) == 1]
        same_price = min((eur(i["price"]) for i in same), default=None)
        low_cost_seen = sorted(c for c in carriers if c in LOW_COST)
        rows.append((origin, dest, day, airline, flight_no, av_price,
                     eur(cheapest["price"]) if cheapest else None,
                     first_segment(cheapest).get("marketing_carrier_code") if cheapest else None,
                     same_price, low_cost_seen, None))
    return rows


def test_calendars(conn, dry_run):
    print("\n2) Cheapest-dates calendars vs days with an Aviasales fare")
    rows = []
    for origin, dest, start, end, label in CALENDARS:
        body = {"origin": origin, "destination": dest, "market": MARKET,
                "departure_date_range": {"start": start.isoformat(), "end": end.isoformat()}}
        res = call_api(f"calendar_{origin}_{dest}_{start}", "/fares/cheapest-dates", body, dry_run)
        n_days = (end - start).days + 1
        av = aviasales_days(conn, origin, dest, start, end)
        if res is None or "error" in res:
            rows.append((origin, dest, label, start, end, n_days, None, av, (res or {}).get("error")))
            continue
        priced = sum(1 for d in res.get("dates", []) if d.get("status") == "priced")
        rows.append((origin, dest, label, start, end, n_days, priced, av, None))
    return rows


def test_booking_links(dry_run):
    print("\n3) Booking links: where do they point?")
    out = []
    for origin, dest in BOOKING_LINK_ROUTES:
        saved = sorted(RESULTS.glob(f"oneway_{origin}_{dest}_*.json"))
        if dry_run and not saved:
            print(f"    would call POST /fares/booking-links  (ignav_id from the {origin}-{dest} search)")
            global calls_made
            calls_made += 1
            continue
        if not saved:
            continue
        res = json.loads(saved[0].read_text(encoding="utf-8"))
        its = res.get("itineraries", [])
        if not its:
            continue
        cheapest = min(its, key=lambda i: i["price"]["amount"])
        links = call_api(f"links_{origin}_{dest}", "/fares/booking-links",
                         {"ignav_id": cheapest["ignav_id"]}, dry_run)
        if links and "error" not in links:
            for opt in links.get("booking_options", []):
                for link in opt.get("links", []):
                    out.append((origin, dest, link.get("provider_name"), link.get("provider_type"),
                                urlparse(link.get("url") or "").netloc or (link.get("url") or "").split("/")[0],
                                link.get("specificity")))
        else:
            out.append((origin, dest, "-", "error", str((links or {}).get("error"))[:40], None))
    return out


# ---------- Report ----------

def fmt(x, width=7):
    return f"{x:>{width}.0f}" if isinstance(x, (int, float)) else f"{'-':>{width}}"


def report(one_way, calendars, links):
    print("\n" + "=" * 100)
    print("ONE-WAY: Aviasales cached (cheapest direct, that airline) vs ignav live, prices in €")
    print(f"{'Route':<9}{'Date':<12}{'Airline':<8}{'Flight':<8}{'Aviasales':>10}{'ignav min':>10}"
          f"{'(by)':>6}{'Same fl.':>10}{'Diff':>8}  Low-cost carriers seen")
    for o, d, day, al, fl, av, ig_min, ig_by, same, lcc, err in one_way:
        if err:
            print(f"{o}-{d:<5}{day:<12}{al:<8}{fl:<8}{fmt(av, 10)}  error: {str(err)[:50]}")
            continue
        diff = f"{(same - av) / av * 100:+.0f}%" if same and av else "-"
        print(f"{o}-{d:<5}{day:<12}{al:<8}{fl:<8}{fmt(av, 10)}{fmt(ig_min, 10)}{(ig_by or '-'):>6}"
              f"{fmt(same, 10)}{diff:>8}  {', '.join(lcc or []) or 'none'}")

    print("\nCALENDARS: days with a price in the window")
    print(f"{'Route':<9}{'When':<6}{'Window':<25}{'Days':>5}{'ignav':>7}{'Aviasales':>11}")
    for o, d, label, s, e, n, ig, av, err in calendars:
        tail = f"  error: {str(err)[:50]}" if err else ""
        print(f"{o}-{d:<5}{label:<6}{f'{s} to {e}':<25}{n:>5}{fmt(ig)}{fmt(av, 11)}{tail}")

    if links:
        print("\nBOOKING LINKS")
        for o, d, name, ptype, domain, spec in links:
            print(f"{o}-{d}  {name} ({ptype})  {domain}  {spec or ''}")

    print(f"\nReal API calls this run: {calls_made} (cap {MAX_CALLS}). DKK converted at {DKK_PER_EUR}/€.")
    print("Aviasales prices are cached estimates; ignav prices are live (reused up to 30 min).")


def main():
    parser = argparse.ArgumentParser(description="Test the ignav live-price API (max 30 calls).")
    parser.add_argument("--dry-run", action="store_true", help="show planned calls, make none")
    args = parser.parse_args()

    if not args.dry_run and not KEY:
        raise SystemExit("Put IGNAV_API_KEY=... in .env first.")
    RESULTS.mkdir(exist_ok=True)
    conn = sqlite3.connect(DB_PATH)

    one_way = test_one_way(conn, args.dry_run)
    calendars = test_calendars(conn, args.dry_run)
    links = test_booking_links(args.dry_run)
    conn.close()

    if args.dry_run:
        print(f"\nDry run: {calls_made} calls planned (cap {MAX_CALLS}, plus up to "
              f"{MAX_CALLS - calls_made} retries). Nothing was sent.")
        return
    report(one_way, calendars, links)


if __name__ == "__main__":
    main()
