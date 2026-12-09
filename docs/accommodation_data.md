# Real hostel/accommodation prices: options (research, Dec 2026)

Research only: no sign-ups. Our setup: the PC fetches and caches data, the website only
reads `site.db` and holds no keys. Any API that allows caching and showing its prices
would fit that setup. The real obstacles are access and terms, not keys.

| Source | Price data? | Access, cost | Fits our rules? |
|---|---|---|---|
| Travelpayouts Hotellook (hotel price API and cache) | Was the obvious choice, but **closed 20 Oct 2025**. Travelpayouts says no hotel brand offers an API to its partners now | — | No (gone) |
| Travelpayouts hotel programs (Booking.com, Agoda, Hostelworld, Hotels.com, ...) | Links only: commission on bookings (Booking.com reported at 4%, Hostelworld 18–22% or a flat fee; figures vary by source) | Free to join inside the existing account | Yes, for links (no prices) |
| Booking.com Demand API | Yes (search, prices, availability) | Only for "Managed Affiliate Partners" with a signed contract and an account manager; no self-service, no public price | Not reachable now |
| Hostelworld | No public price API; affiliate program via Partnerize/Travelpayouts | Unofficial APIs and scrapers exist, but they use its private app API | No: against our no-scraping rule |
| Amadeus Self-Service hotel APIs | Was free, but **closed 17 July 2026** (enterprise contracts only now) | — | No |
| Makcorps, Xotelo (third-party hotel price APIs) | Yes, prices taken from other sites (TripAdvisor and others) | Makcorps: tiny free tier, then about $350/month; Xotelo: terms unclear | No: paid or unclear licensing |
| Published indexes (Price of Travel Europe Backpacker Index, 54 cities, Jan 2025; Hostelz hostel price index) | Typical cheapest-dorm price per city, updated about once a year | Free to read; reuse terms not checked (the Hostelz data page blocked automated reading) | Yes, as a by-hand reference |

## Recommendation

1. **Keep `costs.csv` as rough daily budgets**, labelled that way, and check them by hand once
   a year against the published backpacker/hostel indexes. Type in our own rounded numbers;
   don't copy their tables.
2. **Add affiliate "find a hostel" links per city** (Hostelworld and/or Booking.com through
   Travelpayouts). These are links only, with no prices shown, so there's nothing to cache and
   no keys on the server. They also earn a commission alongside the flight links. This needs
   you to join those programs in the Travelpayouts dashboard.
3. **Look again later** if Travelpayouts adds a hotel data API, or once traffic is big enough
   to apply to Booking.com as a Managed Affiliate Partner.
   Until then, there's no free, permitted source of real per-night prices.

Sources: Travelpayouts "FAQ on the closure of Hotellook"; developers.booking.com (Demand API
prerequisites); Travelpayouts blog on hotel affiliate programs; getlasso.co and uppromote.com
(Hostelworld terms); reports on the Amadeus Self-Service shutdown (dev.to, reservationhub.net);
priceoftravel.com Europe Backpacker Index; makcorps/xotelo listings.
