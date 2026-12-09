"""ground_links.csv is edited by hand: catch typos before they reach a plan.

Checks the file itself (no database needed): columns, city-code format, sensible numbers,
no pair listed twice (each row already works in both directions), no city linked to itself.
"""
import csv
import re
from pathlib import Path

from maximizer import load_ground_links

PATH = Path(__file__).resolve().parent.parent / "ground_links.csv"


def rows():
    with open(PATH, newline="", encoding="utf-8") as f:
        return list(csv.DictReader(f))


def test_columns_and_values():
    for r in rows():
        assert set(r) == {"from_city", "to_city", "eur", "hours", "note"}, r
        for code in (r["from_city"], r["to_city"]):
            assert re.fullmatch(r"[A-Z]{3}", code.strip()), f"bad city code {code!r}"
        assert r["from_city"] != r["to_city"], r
        assert 0 < float(r["eur"]) <= 300, r
        assert 0 < float(r["hours"]) <= 24, r
        assert r["note"].strip(), f"{r['from_city']}-{r['to_city']} has no note"


def test_no_duplicate_pairs():
    pairs = [frozenset((r["from_city"], r["to_city"])) for r in rows()]
    dupes = {tuple(sorted(p)) for p in pairs if pairs.count(p) > 1}
    assert not dupes, f"listed twice (either direction): {dupes}"


def test_loaded_both_directions():
    links = load_ground_links(PATH)
    for r in rows():
        a, b = r["from_city"], r["to_city"]
        assert any(city == b for city, *_ in links[a])
        assert any(city == a for city, *_ in links[b])


def test_missing_file_means_no_links(tmp_path):
    assert load_ground_links(tmp_path / "nope.csv") == {}
