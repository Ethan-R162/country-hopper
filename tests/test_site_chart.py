"""'What does more budget buy?' chart helpers."""
import site_chart


def test_curve_budgets():
    assert site_chart.curve_budgets(1500) == (750, 1100, 1900, 2250, 3000)
    assert site_chart.curve_budgets(100) == (150, 200)   # never below the €100 minimum
    assert len(site_chart.curve_budgets(1500)) <= 5
    assert max(site_chart.curve_budgets(15000)) == 20000


def test_takeaway():
    curve = [(750, 9, 700), (1500, 16, 1450), (1900, 18, 1850), (3000, 22, 2900)]
    assert site_chart.takeaway(curve, 1500) == "+€400 → at least 2 more countries (18 in total)"
    assert site_chart.takeaway([(1500, 16, 1450), (3000, 16, 1450)], 1500) is None
    assert site_chart.takeaway([(1500, 16, 1450), (1600, 17, 1590)], 1500).startswith("+€100 → at least 1 more country ")


def test_chart_highlights_the_budget():
    fig = site_chart.budget_chart([(750, 9, 700), (1500, 16, 1450)], 1500, dark=True)
    bar = fig.data[0]
    assert list(bar.y) == [9, 16] and bar.marker.color[1] == "#2DD4BF" and bar.text[1] == "16"
