"""Faster visited entry: regions and pasted country names."""
import quick_visited as qv

NAMES = {"FR": "France", "DE": "Germany", "CZ": "Czechia", "GB": "United Kingdom", "NL": "Netherlands",
         "TR": "Turkey", "BA": "Bosnia and Herzegovina", "RU": "Russia", "XK": "Kosovo", "DK": "Denmark",
         "SE": "Sweden", "NO": "Norway", "FI": "Finland", "IS": "Iceland"}


def test_pasted_names_aliases_codes_and_typos():
    matched, unmatched = qv.match_names(
        "France, germany\nCzech Republic; UK and Holland, Türkiye, Bosnia and Herzegovina, XK, "
        "Swedne, Atlantis, Russia", NAMES, avoid={"RU"})
    assert matched == ["FR", "DE", "CZ", "GB", "NL", "TR", "BA", "XK", "SE"]
    assert unmatched == ["Atlantis", "Russia"]


def test_duplicates_and_blanks():
    assert qv.match_names("France, france,, FR ,", NAMES) == (["FR"], [])


def test_regions_only_known_and_never_avoided():
    assert qv.region_codes("Nordics", set(NAMES)) == ["DK", "FI", "IS", "NO", "SE"]
    assert "RU" not in qv.region_codes("Central & Eastern Europe", set(NAMES) | {"RU"}, {"RU"})
    for codes in qv.REGIONS.values():
        assert "RU" not in codes and "BY" not in codes
    assert len(qv.REGIONS["EU (all 27)"].split()) == 27
