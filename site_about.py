"""Text for the website's "About" section (kept here so it can be tested without Streamlit)."""

ABOUT_TEXT = """
**How it works.** Tell us which countries you've been to, your budget and your dates. We look
at flight prices from your home airports (Copenhagen and Malmö for now) and pick the set of
trips (some with a train, bus or extra flight to a second or third country) that adds the most
new countries for the money.
Stay costs are rough daily budgets per country, so treat the totals as a guide.

**Where prices come from.** Flight prices are *cached estimates* from Aviasales/Travelpayouts
(what other travellers found in the last few days) and *live prices* from ignav, labelled with
the time they were checked. Train and bus prices are our own rough estimates. Prices change
all the time: always check the final price before you book.

**Affiliate disclosure.** Booking links go to Aviasales.
We may earn a commission from bookings, at no cost to you.
It doesn't change which trips we suggest.

**Privacy.** No accounts, no tracking, no analytics or advertising cookies. Your choices stay
in your browser and in the page address (so you can bookmark or share a plan); we don't store
them. Our host keeps standard server logs.
"""


def contact_line(contact):
    """The contact line: SITE_CONTACT (an email or URL, set on the server) or a placeholder."""
    contact = contact.strip()
    if not contact:
        return "**Contact.** Contact details coming soon."
    return f"**Contact.** {contact}"
