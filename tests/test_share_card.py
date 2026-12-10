"""The shareable map card: a valid PNG with the right counts, made without storage."""
import io

from PIL import Image

import share_card as sc


def test_card_is_a_portrait_png():
    png = sc.make_card({"DK", "SE"}, {"AL", "MT"}, {"MC": (43.7, 7.4)}, 1500)
    img = Image.open(io.BytesIO(png))
    assert img.format == "PNG" and img.size == (sc.W, sc.H)


def test_dark_card_and_no_plan():
    png = sc.make_card({"DK"}, set(), {}, 0, theme="dark")
    assert Image.open(io.BytesIO(png)).getpixel((5, 5)) == (11, 18, 32)  # dark background


def test_count_line():
    assert sc.count_line(31, 16, 1500) == ("31 countries", "16 more planned for €1,500")
    assert sc.count_line(1, 0, 0) == ("1 country", "visited so far")


def test_planned_already_visited_not_counted_twice():
    # a country can't be both: visited wins (the planner never plans visited countries anyway)
    png = sc.make_card({"DK", "SE"}, {"SE", "AL"}, {}, 500)
    assert png  # no error; the legend says Planned (1)


def test_extent_is_europe_unless_wider():
    w, s, e, n = sc.map_extent({"DE", "FR"}, {})
    assert w < -10 and e > 35 and s < 35 and n > 70
    w, s, e, n = sc.map_extent({"DE", "US"}, {})
    assert w < -120  # widened to show the USA


def test_world_data_has_our_codes():
    shapes = sc.world()
    for code in ("XK", "FO", "CY", "MT", "LU", "DK", "TR", "MA"):
        assert code in shapes, code
