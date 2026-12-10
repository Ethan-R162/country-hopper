# Decisions log

Decisions made while building, newest queue last. Appended to after each task.


# Queue 2 (multi-country trips)
## Task 1: multi-country trips
- Gap fill uses one Aviasales calendar per route per month. A "from anywhere" search returned 0 days for BUD->PRG; a route calendar returned 26. Tested with 3 free Aviasales calls (said 1).
- Link cities: the 30 cheapest new-country cities from home for a typical DK/SE user, 1 per country, each linked to its 6 nearest cities in other countries within 1,500 km, both directions = 212 routes. New York gets no links (too far).
- City coordinates come from the free Travelpayouts cities.json (new lat/lon columns in places).
- "Nights per trip" now means TOTAL nights (default 2-8, per your decision); the round-trip-only baseline uses the old 2-4 for the before/after.
- Countries per trip: CLI --countries-per-trip (default 3); site segmented control (default "Up to 3").
- Speed: multi-country trips are kept only if cheaper than separate round trips to the same countries; cheapest 3 per set of countries; only the cheapest 15 partial trips per city pair get a 3rd country. The solver first solves round trips only and uses that plan as a hint; if the full solve runs out of time with fewer countries, the round-trip plan is shown.
- ground_links.csv: 25 neighbour pairs with rough prices (bus/train/ferry), a note column, labelled "estimated train/bus price". Ground legs can be taken any day, arrive the same day, no booking link.
- Multi-country cards show a separate-ticket st.warning; buttons "Book flight 1..n" (round trips keep "Book outbound/return").
- --daily: "hot" = city-to-city routes in watched_routes or used by multi-country trips in the top plans (typical user at €500/800/1200/1500/2000/3000, any day and weekends only, plus your own list at €1500/3000). Hot = normal schedule, the rest weekly.
- Speed on a slow server: Render free = 0.1 CPU core. Measured with a Windows CPU cap (slow_cpu_check.py). Changes: first-step pruning (cheapest 15 outbound per city may go on to another country) cut the 3-country build from 13.2 s to 4.8 s at 0.1 core; an instant greedy plan is the solver's hint and fallback; time_limit is now a deadline for the whole plan_trips() call; the site uses 9 s. Cost: €3,000 plan has 25 countries instead of 26 (full CPU, proven best within the pruned candidates).
- Daily refresh: hot routes keep the normal schedule for ALL months (next 2 daily, later every 3 days), the rest weekly. About 450 calls/day steady state (~9 min). Top-plan selection adds ~50 s to the daily task.
- site.db now also contains places for train/bus-only cities (Pristina, Tivat, ...), so ground legs work on the site.
- ignav dry-run: top 29 pairs (all pairs used by top plans) x Jan + Feb 2027 = 58 calls (563 -> 505). Command for you: python fetch_links.py --ignav-top 29 --dry-run, then without --dry-run. The bottom of the ranking shifts slightly between runs (10 s solver).

# Queue 3 (redesign etc.), started 15:41 PST 9 Dec
## Task 1: redesign
- Palette: teal accent (#0F766E light / #2DD4BF dark), slate text, white/navy backgrounds. Light and dark follow the visitor's device (no base= in config).
- Font: Inter (OFL), self-hosted in static/fonts. No Google Fonts calls, so visitor IPs don't go to Google (GDPR).
- The name lives only in brand.py (name, headline, tagline, description, URL); make_brand_assets.py redraws the favicon, the 180 px icon and the 1200x630 preview image from it.
- Link previews: Streamlit's index.html has no meta tags and no setting for them. patch_streamlit_head.py patches it at Render build time (title, description, og:*, twitter:*, favicon). It is idempotent and tested.
- Hero example "€1,500 → 16 new countries" is computed in export_site_db (full CPU, 20 s) and stored in site.db meta, so visitors never wait for it. It is shown for the default home (CPH).
- Contrast: all text ≥ 4.5:1 in both themes. Dark mode's bright teal buttons and chips had white text (1.9:1); they now use dark navy text (10:1).
- Flags show as letters (DK, SE) on Windows only: Windows has no flag emoji. Phones and Macs show real flags.
- Emoji removed from tabs ("Plan trips", "Cheapest flights", "Stopovers") for a calmer look; kept in the leg lists as icons.
## Task 2: trip details
- "Tapping a trip" = an expander on each trip card ("Trip details: day by day, booking and hostels"). Streamlit has no per-trip pages. It replaces the old "Book flights and find a hostel" expander, so the card stays short.
- country_info.csv: 55 countries (all in costs.csv except RU). Columns: schengen yes/no, currency, gov.uk travel advice link, source URLs, last_checked 2026-12-09, note.
- Schengen list checked on the European Commission page (29 members; BG and RO since 1 Jan 2025; CY and IE not members). Euro list from the ECB (21 countries; BG since 1 Jan 2026). Non-euro currencies: ISO 4217 codes (SIX).
- No visa or entry rules stated anywhere. A notice says rules depend on your passport, with links to the EU EES/ETIAS site, Your Europe, Denmark's um.dk travel advice and Sweden Abroad's reseinformation (all checked: HTTP 200). um.dk/rejsevejledninger returns 404, so it's not used.
- Per-country link: UK FCDO travel advice (stable URLs, all 54 checked: HTTP 200), with a label saying it's written for British passports. FO links to the Denmark page; GB has no link.
- Flight times: most fares carry only a date, so times show only when the data has them.
- .ics: each trip's description now has the day-by-day plan, the train/bus explanation and the entry notice.
## Task 3: saved plans and price changes
- The "Save or share this plan" link carries the choices plus st (total in €, rounded), sd (save date) and sc (the plan's new countries). Nothing is stored on the server and there's no personal data. The visited list was already in share links.
- Opening it re-plans with the latest data and shows "Saved on 8 Dec at €1,508 → now €1,451 (€57 cheaper)", which countries are new or gone, and an estimate disclaimer.
- The comparison disappears as soon as the visitor changes the form and plans again (the numbers no longer apply).
- The address bar keeps the plain link (no saved numbers), so a reload doesn't show "saved today, no change". The save link is the one in the expander.
- A future save date or a broken total in the URL is ignored. Unknown country codes are dropped.
## Task 4: what does more budget buy?
- Budgets: 0.5, 0.75, 1.25, 1.5 and 2 × the user's budget, rounded to €50, within €100–20,000 (at most 5 extra).
- No extra solver runs. Trip building doesn't depend on the budget, so the curve reuses the trips already built. For a bigger budget it keeps the plan and adds trips greedily (or uses a fresh greedy plan if that does better); for a smaller one it drops the worst-value trips, then fills the gap. The curve is forced to be consistent: more money never shows fewer countries, and it always agrees with the plan on screen.
- Accuracy against full re-plans (CPH, typical user): exact at €400–1,200 and €1,100–2,250. Low at 2×: €1,600 shows 16 vs 17; €3,000 shows 22–23 vs 26. So the chart says "at least" and has "Plan with €X" buttons that re-plan properly at a bigger budget (€1,900 → 19 countries in 6.2 s locally).
- Slow CPU (0.1 core, curve included): 4.1 / 6.5 / 6.5 / 6.5 s, under 10 s. slow_cpu_check.py now asks for the curve too.
- Chart: one series, so no legend. The user's budget is in the accent colour with its number on top, the other bars are grey, and hover shows the numbers. There's a one-line takeaway above ("+€400 → at least 3 more countries (19 in total)").
## Task 5: faster visited entry
- An expander under the multiselect, "Add many at once: regions or a pasted list". The multiselect is unchanged and stays the place to remove countries.
- Regions are shortcuts that only add countries. There are 9: Nordics, Baltics, Western Europe, Southern Europe, Central & Eastern Europe, Balkans, Caucasus & Turkey, North Africa & Middle East, EU (all 27). They're shown as wrapping pills; nine full-width buttons were too tall on a phone. RU and BY are never in a region.
- Paste box: commas, semicolons, new lines, "and" or "&" separate names. "Bosnia and Herzegovina" stays one name. It accepts names without accents (Türkiye → turkiye), ISO codes, common aliases (UK, England, Holland, Czech Republic, USA, Macedonia, ...) and small typos (difflib, cutoff 0.8, only when nothing matches exactly). Unrecognised entries and AVOID countries are listed back to the user.
## Task 6: email alerts
- Plan only (docs/email_alerts_plan.md), not built. Recommended: Tally form (EU) → local alerts.db on the home PC → Mailjet (EU, free 6,000/month). The website stays read-only and keyless. Waiting for the owner's OK.
## Task 7: docs
- README and CLAUDE.md updated for the new files and features.

# Queue 4 (speed, sharing, data health, Berlin, CI, maintenance), started 17:19 PST 9 Dec
## Task 0
- This log moved from a temporary scratchpad into docs/decisions.md so it survives.
## Task 1: faster cold start
- Profile of a cold first plan at 0.1 core (Render free), one step at a time: import Streamlit 6.3 s (happens before the port opens), import OR-Tools 4.8 s, project modules 0.6 s, read flights 1.2 s, first Plotly map 1.2 s, the plan itself 6.6 s (the site deadline). Downloading site.db (10.7 MB) takes ~1 s, so shrinking it wasn't worth it.
- Fix: run_site.py starts Streamlit and, in a background thread, does the first visitor's slow work: OR-Tools and planner imports, site.db download, flights for every ready home, one map and one bar chart. Render's start command is now `python run_site.py ...` (render.yaml). If the warm-up fails, the site works as before.
- Flights are now cached in site_data.legs_for() (one copy per site.db file, shared by the warm-up and all visitors, with a lock so they're never read twice at once). site.db downloads have a lock too.
- Measured end to end (Playwright, phone size, server capped at 0.1 core, site.db deleted first). "Visitor waits" = page load + first plan:
  - before: 21.8 s (and 21.8 s when the visitor arrives 30 s after the server starts)
  - after, visitor arrives 30 s after start (the normal case after a deploy): 13.3-14.4 s, about the same as any later plan
  - after, visitor arrives the moment the server answers (wake-up from sleep): 19.2-19.7 s; the warm-up is still running then, so the gain is small
  - full CPU: 6.6 s → 5.6 s
- Not done: a precomputed default plan in site.db. The form's dates start today and site.db is built once a day, so it would rarely match exactly. The free plan's sleep (~50 s wake-up) can't be fixed in code; the paid plan doesn't sleep.
## Task 2: shareable map image
- Drawn with Pillow (already installed with Streamlit). Plotly's own image export needs a Chrome browser (kaleido), which Render's Python runtime doesn't have.
- Card: 1080×1350 portrait (fills a phone feed on Instagram, X and Threads). Name from brand.py, "31 countries" (visited, home countries included, our ISO-code rule), "16 more planned for €1,500" (the plan's budget), map, legend with counts, site address. Light or dark follows the visitor's theme.
- Map: Natural Earth 1:50m countries (public domain), simplified (Douglas-Peucker, ~6 km) into data/world.json (290 KB), rebuilt with make_world.py. Kosovo, Faroes, Cyprus and the micro-states are included; countries too small to see get a dot. The map shows Europe and widens to show every coloured country (e.g. the whole world if you've been to the USA and Thailand).
- Font: Inter TTF (variable, OFL) in fonts/: Pillow can't read the site's woff2.
- Made only when the visitor taps "Make an image of my map to share" (0.2-0.9 s locally), then shown with a download button. Kept in memory (st.cache_data) for repeat taps, never written to disk.
## Task 3: country counter
- "Countries we count" = the 250 codes in iso3.csv: every ISO 3166-1 alpha-2 code plus XK (our rule in visited.py). The flight data's extra codes (e.g. AB Abkhazia) can be picked but aren't counted.
- Regions from the UN M49 standard (unstats.un.org, checked 9 Dec 2026), in country_regions.csv. Americas is split into North & Central America (41) and South America (16). M49 doesn't list Taiwan (put in Eastern Asia) or Kosovo (Southern Europe). M49 puts Cyprus, Turkey and the Caucasus in Western Asia; kept as is rather than inventing borders.
- Shown in two places: a line under the visited list ("You've visited 2 of the 250 countries we count (<1%)") and, after a plan, a folded section titled "This plan adds 16 → 18 of 250 (7%)" with one bar per region (grey visited, teal planned). Under 1% shows "<1%", not "0%".
## Task 4: data health check
- data_health.py reads data.db and fetch.log only (no API calls), runs in under 1 s. Full report by default; `--summary` gives one line, which daily_fetch.bat now appends to fetch.log after the export (it never fails the run).
- Coverage: per home and month, fares out and back, countries reachable, days with a flight out. A month with flights to fewer than 10 countries is "thin". The summary lists ready homes only; the full report also shows Berlin/Amsterdam (they have some data as link cities).
- Stale: calendars for upcoming months not refreshed for 8+ days (the weekly schedule plus a day).
- Outliers: fares under 1/5 or over 6x their route's median (routes with 5+ fares). At 1/4 and 4x there were 375, mostly real cheap or holiday fares, so it was too noisy to act on. Reported as "cheap" (these matter: the planner picks them and they may be stale) and "dear" (harmless: never picked). Today: 2 cheap, 59 dear.
- Failed calls: steps of the latest run with a non-zero exit code, Python tracebacks in its log, ignav calls without a 200 (last 7 days), and empty answers in the last 24 h (9% today). Upload: "Uploaded site.db" in the latest run's log.
- First run today: CPH 6/6 months ok (up to 28 countries), STO 6/6 (up to 22), stale 0, 1 ignav call failed in the last 7 days, upload OK.
- About section: a "Data coverage" line built from site.db: flights to N countries per home, the months covered, refresh schedule, last update, and that countries without flight data can't appear in plans.
## Task 5: Berlin as a third home
- Dry runs first: fetch_data --home BER = 12 calls; maximizer --home BER route calendars = 252 planned, 50 already fresh (Berlin is also a link city), 202 to make. Total 214 free Aviasales calls (cap was ~400). No ignav.
- €1,500 plan for the default visitor (Germany visited): Berlin 15 new countries in 5 trips (€1,360), Copenhagen 16 in 6 (€1,430), Stockholm 15. The same gap as Stockholm, so ready=True. The site now offers Berlin and site.db was uploaded with it (29,043 fares, 11.4 MB).
- Daily run: `fetch_data.py --home BER` added (12 calls; about 6 a day after today on the usual schedule, ~6-12 s) and the export works out a Berlin example too (~10-20 s). Today's run took 7.5 min (15:38:40 → 15:46:12); expected new length about 8 min.
- Like Stockholm, Berlin's 252 route calendars aren't refreshed by the daily run (that would be ~140 calls a day); only routes used by top plans are. data_health.py will list them as stale from about 17 Dec.
- slow_cpu_check.py takes --home. Berlin at 0.1 core: 3.5 / 7.7 / 7.7 / 6.5 s (under 10 s).
- The hero example still shows Copenhagen's plan whatever the home (it's drawn before the home is chosen); Berlin's example is in site.db for later.
## Task 6: tests on GitHub
- .github/workflows/tests.yml runs pytest on every push and pull request (ubuntu, Python 3.12, pip cache). No secrets: the tests need no keys or databases (checked in a clean clone without my_visited.py, .env or any .db: 96 passed). Read-only token permissions. Badge at the top of the README.
## Task 7: maintenance
- Pinned exact versions in requirements-site.txt (Render) and requirements.txt (local = site + python-dotenv + pytest). Every pin was checked to have a Python 3.12 Linux wheel, as on Render. OR-Tools differs: stable 9.15.6755 for Python < 3.15 (Render, CI), 10.0.0rc1 for the local Python 3.15 (no stable wheel there yet), via version markers. Pillow is now listed directly (share_card.py uses it).
- pip-audit (in a separate throwaway venv, nothing added to the project): no known vulnerabilities, both for the pinned requirements and for everything installed in the local .venv.
- backup_db.py: weekly copy of data.db into backups/ (git-ignored) with SQLite's backup API, keeps the last 4. daily_fetch.bat runs it first, before any fetch. First backup made today (17 MB).
- app.py split (770 → 363 lines), no behaviour change: site_queries.py (cached reads of site.db), site_format.py (text helpers, now tested), site_plan_view.py (trip cards, trip details, map, country count, share image, budget chart, saved-plan box, save link). The page's data and the visitor's theme are passed as a small View object, not module globals: one Streamlit process serves many visitors at once, each with their own theme. An unused helper (leg_line) was dropped. Checked with pyflakes, the tests, and a full browser pass (plan, details, image, save link and reopening it, cheapest, stopovers, About) at phone light/dark and laptop: no errors.
## Task 8: tests, slow CPU, docs
- Slow-CPU check after this queue's changes (more data: Berlin's fares are in site.db) showed some plans at 7.1-7.7 s at 0.1 core, over the 6.5 s site deadline (still under the 10 s rule). Two causes, both fixed in maximizer.py:
  - trip building checked its deadline only inside a round, so the 3rd-country round could start just before the cut-off and then spend ~1 s sorting and ranking 62,697 partial trips. Now it checks before each round, and the last round (which only flies home) skips the ranking it doesn't need.
  - the solver's time limit was set before its model was built (~0.5-1 s at 0.1 core). optimize() now gets the plan's deadline and gives the solver only the time left (at least MIN_SOLVE_SECONDS = 0.3 s; the greedy plan is the fallback).
- After: every request for CPH, STO and BER at 0.1 core takes at most 6.5 s. Full CPU: unchanged (€1,500 → 16, €3,000 → 25 countries).
- Tests: 101 (was 78 at the start of this queue), 3.9 s locally; CI runs them on every push.
