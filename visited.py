"""
Countries you've already been to, as two-letter ISO codes (DE, FR, ES, ...).
Every script reads this list, so you only maintain it here.
Include your home countries (DK, SE) so they never show up as "new".

What counts as a "country": every ISO 3166-1 alpha-2 code is its own country.
That means territories with their own code count separately from their
sovereign state: Faroe Islands (FO) is not Denmark (DK), Hong Kong (HK) is not
China (CN), Gibraltar (GI) is not the UK (GB). Places WITHOUT their own code
count as their parent: the Canary Islands are Spain (ES). Kosovo uses XK.
"""

VISITED = {"DK", "SE"}
