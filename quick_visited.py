"""Faster visited-country entry: whole regions in one tap, or a pasted list of country names.

Pure functions (no Streamlit), so they can be tested. Regions are shortcuts: they only ADD
countries to the visited list, and only countries the site knows (and not in AVOID).
"""
import difflib
import re
import unicodedata

REGIONS = {
    "Nordics": "DK FI FO GL IS NO SE",
    "Baltics": "EE LT LV",
    "Western Europe": "AT BE CH DE FR GB IE LI LU MC NL",
    "Southern Europe": "AD CY ES GI GR IT MT PT SM VA",
    "Central & Eastern Europe": "BG CZ HU MD PL RO SI SK UA",
    "Balkans": "AL BA HR ME MK RS XK",
    "Caucasus & Turkey": "AM AZ GE TR",
    "North Africa & Middle East": "EG IL JO MA TN",
    "EU (all 27)": "AT BE BG CY CZ DE DK EE ES FI FR GR HR HU IE IT LT LU LV MT NL PL PT RO SE SI SK",
}

# Names people often type that differ from the official short names.
ALIASES = {
    "uk": "GB", "england": "GB", "scotland": "GB", "wales": "GB", "northern ireland": "GB",
    "great britain": "GB", "britain": "GB", "holland": "NL", "the netherlands": "NL",
    "czech republic": "CZ", "czechia": "CZ", "usa": "US", "us": "US", "america": "US",
    "united states of america": "US", "turkiye": "TR", "bosnia": "BA", "macedonia": "MK",
    "vatican": "VA", "vatican city": "VA", "faroes": "FO", "faroe": "FO", "uae": "AE",
    "south korea": "KR", "korea": "KR", "russia": "RU", "belarus": "BY", "moldova": "MD",
    "kosova": "XK",
}


def normalize(text):
    """'Türkiye ' -> 'turkiye': lower case, no accents, single spaces."""
    text = unicodedata.normalize("NFKD", text).encode("ascii", "ignore").decode()
    return re.sub(r"\s+", " ", re.sub(r"[^a-z ]", " ", text.lower())).strip()


def region_codes(region, known, avoid=()):
    """The region's countries that the site knows, minus AVOID."""
    return [c for c in REGIONS[region].split() if c in known and c not in avoid]


def match_names(text, names, avoid=()):
    """Pasted text -> (matched codes in order, parts we couldn't match).

    names: {code: country name} the site knows. Accepts names, common aliases, ISO codes
    and small typos, separated by commas, semicolons, new lines or ' and '.
    Countries in avoid are reported as not matched (the site never lists them).
    """
    by_name = {normalize(name): code for code, name in names.items()}
    by_name.update({alias: code for alias, code in ALIASES.items() if code in names})
    matched, unmatched = [], []
    parts = []
    for chunk in re.split(r"[,;\n\t]+", text):
        # "Bosnia and Herzegovina" is one name; "UK and Holland" is two.
        if normalize(chunk) in by_name:
            parts.append(chunk)
        else:
            parts.extend(re.split(r"\s+and\s+|\s*&\s*", chunk))
    for part in parts:
        raw = part.strip()
        key = normalize(raw)
        if not key:
            continue
        code = by_name.get(key)
        if code is None and len(raw) == 2 and raw.upper() in names:
            code = raw.upper()
        if code is None and len(key) >= 4:
            close = difflib.get_close_matches(key, list(by_name), n=1, cutoff=0.8)
            code = by_name[close[0]] if close else None
        if code is None or code in avoid:
            unmatched.append(raw)
        elif code not in matched:
            matched.append(code)
    return matched, unmatched
