# Plan: price-drop email alerts (not built, waiting for OK)

Goal: a visitor saves a plan and gets an email when it gets cheaper, or when it can reach more
countries for the same money. This has to fit the current setup:
- The website is read-only. It never calls an API and holds no keys.
- The data is built on my PC every morning (`daily_task.py`), which uploads `site.db`.

## The idea in one paragraph
Sign-ups go to an EU-hosted form service, so the website itself stays read-only. The daily
task on my PC:
1. Downloads new sign-ups and unsubscribes and keeps them in a local, git-ignored `alerts.db`.
2. Re-plans each saved plan with the fresh data. The "save this plan" link from task 3 already
   holds everything: choices, total, date.
3. Sends an email through an email service when the price dropped by at least the
   subscriber's threshold.

The API keys stay in `.env` on my PC. Nothing new runs on Render.

```
visitor → site "Email me when it gets cheaper" (link to form, with the saved-plan link prefilled)
        → Tally form (EU)  ─┐
                            ├─ daily_task.py on my PC: fetch sign-ups/unsubscribes (Tally API)
data.db (fresh fares) ──────┤  → alerts.db (local) → re-plan → compare → send (Mailjet/Resend)
                            └─ weekly at most per person; one email per real change
```

## Options (free tiers checked 9 Dec 2026 on the pricing pages)

| Part | Option | Free tier | Notes |
|---|---|---|---|
| **Form** | **Tally** | Unlimited forms and submissions ("fair use"); webhooks and integrations listed as free | "Made and hosted in the EU". Shows Tally branding unless Pro ($24/mo). Has an API for reading submissions. |
| | Google Forms | Free | Responses go to Google Sheets. US company; more GDPR explaining. |
| **Database** | **Local SQLite on my PC** (`alerts.db`) | €0 | Fits the "my PC builds the data" flow. No cloud copy. Needs the PC's disk encrypted (BitLocker) and a backup. |
| | Supabase | 500 MB, 2 projects; **free projects pause after 1 week of inactivity** | $25/mo Pro. Only worth it if the site itself must write, which it doesn't. |
| | Turso | 5 GB, 100 DBs | $4.99/mo next tier. Same reasoning. |
| **Email** | **Mailjet** | 6,000/month, **200/day** | EU company (Sinch, Sweden). Starter $8.10/mo (annual). Whether free emails carry Mailjet branding is unconfirmed. |
| | Resend | 3,000/month, **100/day** | Pro $20/mo. Lets you choose the sending region, but the pricing page names no EU region. |
| | Amazon SES | No always-free allowance (6-month credits for new accounts) | About $0.10 per 1,000 emails. Cheapest at scale, most setup. |
| | Brevo | Couldn't read the pricing page | Check before choosing. |

**A sending domain.** Any email service needs a domain I own, verified with DNS records (SPF/DKIM),
or emails land in spam. Some services can't send to strangers at all without one. A domain costs
about €10–15 a year. That's the only cost, and it's your call (it's a paid service).

## Recommendation
**Tally (EU) + local `alerts.db` + Mailjet (EU), with a cheap domain. €0 a month, about
€12 a year for the domain. About 6–8 hours of work.**

Why:
- Every data processor is EU-based, so there are no US transfers to explain.
- Nothing changes on the read-only website except one link.
- The free sending limit (200 a day) is plenty with "at most one email a week per person".
- If it grows past that, switching to SES is a config change.

What I'd build:
1. `alerts.py`:
   - fetch new Tally submissions and unsubscribes;
   - store email, saved link, threshold, consent time and consent text version;
   - re-plan each saved link and decide whether to email;
   - send through the provider's API;
   - log what was sent.
   It would run as a new step in `daily_fetch.bat` after the export, with `--dry-run` (prints
   who would get what), and a hard cap on emails per run.
2. Email content:
   - "Your saved plan: €1,442 on 8 Dec → €1,365 today (16 countries)";
   - the plan link;
   - price labels and the separate-tickets warning, as on the site;
   - an unsubscribe link in every email.
3. The site: under "Save or share this plan", a link "Email me if it gets cheaper", which opens
   the Tally form with the saved link prefilled.
4. Tests for the decision logic: threshold, at most weekly, no email after unsubscribing.

## What EU privacy rules require (GDPR + ePrivacy / Danish Marketing Practices Act)
Price alerts that contain affiliate booking links count as marketing, so treat this as
consent-based email.

- **Consent** (GDPR art. 6(1)(a), art. 7; Danish Marketing Practices Act §10):
  - an unticked checkbox: "Email me when this plan gets cheaper. I can unsubscribe at any time.";
  - separate from anything else;
  - store the time and the wording version as proof.
  - **Double opt-in:** a confirmation email first, and only then the alerts. It's the
    accepted proof of consent in DK and DE. It works here with a "confirm" link (a second
    Tally form, or a reply).
- **Unsubscribe:** a working link in every email and the same ease as signing up, honoured
  without undue delay. The daily run processes it, and the email says that it takes up to a
  day. Add a `List-Unsubscribe` header too (Gmail and Yahoo expect it).
- **Deletion and access** (art. 15, 17):
  - on request, delete the person from `alerts.db` and from Tally within one month (aim
    for days);
  - delete automatically after unsubscribing, and after 12 months with no confirmed plan.
- **Data minimisation:** email address and the saved link only. No name, no tracking pixels,
  no click tracking (turn these off in the email service).
- **Processors** (art. 28): accept Tally's and Mailjet's data processing agreements (DPAs) and
  list them in the privacy text.
- **Records** (art. 30): a short internal note of what is processed, why, where and for how long.
- **Privacy policy text** (art. 13). A draft for the About section:

> **Price alerts.** If you ask for price alerts, we store your email address and the saved-plan
> link you chose, with the time you agreed, so we can email you when that plan gets cheaper.
> Legal basis: your consent, which you can withdraw at any time with the unsubscribe link in
> every email. Sign-ups are collected with Tally (EU) and emails are sent with Mailjet (EU); both
> process data only on our behalf. We delete your data when you unsubscribe, or 12 months after
> your last alert. You can ask to see or delete your data at any time: [contact]. You can
> complain to Datatilsynet (the Danish Data Protection Agency).

## What I need from you
1. OK on the plan, or a different choice of services.
2. Whether to buy a domain (about €12 a year), and the sender address.
3. Creating the Tally and Mailjet accounts yourself (I don't create accounts), then putting
   the API keys in `.env`.
4. The contact address for the privacy text (SITE_CONTACT already exists for the About section).
