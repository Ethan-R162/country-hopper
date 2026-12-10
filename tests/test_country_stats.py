"""Country counter: ISO codes + XK, regions from UN M49, plan countries never double-counted."""
import country_stats as cs
import site_style as ui


def test_we_count_250_codes_with_kosovo_and_territories():
    reg = cs.regions()
    assert len(reg) == 250
    assert reg["XK"] == "Europe" and reg["TW"] == "Asia" and reg["AQ"] == "Antarctica"
    assert "FO" in reg and "GI" in reg and "HK" in reg
    assert set(reg.values()) == set(cs.REGION_ORDER)


def test_stats_counts_and_ignores_unknown_codes():
    s = cs.country_stats({"DK", "SE", "AB"}, ["AL", "SE", "MA"])  # AB: not an ISO code; SE: visited
    assert (s["visited"], s["planned"], s["after"], s["total"]) == (2, 2, 4, 250)
    europe = dict((r[0], r[1:]) for r in s["by_region"])["Europe"]
    assert europe[:2] == (2, 1)  # DK, SE visited; AL planned (MA is Africa)
    assert sum(r[3] for r in s["by_region"]) == 250


def test_text():
    s = cs.country_stats({"DK"}, [])
    assert cs.headline(s) == "You've visited 1 of the 250 countries we count (<1%)."
    assert cs.plan_line(s) == ""
    s = cs.country_stats({"DK", "SE"}, ["AL"] * 1 + ["MA"])
    assert cs.plan_line(s) == "This plan adds 2 → 4 of 250 (2%)."


def test_region_bars_html():
    html = ui.region_bars([("Europe", 2, 1, 52)], "#999", "#0F766E")
    assert "2 + 1 / 52" in html and "width:3.8%" in html and "width:1.9%" in html
