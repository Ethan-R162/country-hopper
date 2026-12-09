"""The website's look: HTML helpers, the example line and the <head> patch."""
import brand
import patch_streamlit_head
import site_style as ui


def test_parse_example():
    assert ui.parse_example("1500|16|6") == (1500, 16, 6)
    assert ui.parse_example(None) is None
    assert ui.parse_example("broken") is None


def test_hero_shows_the_example_and_escapes_text():
    html = ui.hero((1500, 16, 6, "Copenhagen <MMX>"))
    assert "€1,500" in html and "16 new countries" in html and "6 trips" in html
    assert "&lt;MMX&gt;" in html and "<MMX>" not in html
    assert brand.HEADLINE in ui.hero(None) and "ch-example" not in ui.hero(None)


def test_css_for_both_themes():
    light, dark = ui.css("light"), ui.css("dark")
    assert light.startswith("<style>") and light != dark
    assert ui.css("something else") == light


def test_head_patch_is_repeatable(tmp_path):
    page = tmp_path / "index.html"
    page.write_text("<html><head><title>Streamlit</title></head><body></body></html>", encoding="utf-8")
    patch_streamlit_head.patch(page)
    text = patch_streamlit_head.patch(page)
    assert f"<title>{brand.NAME}</title>" in text
    assert text.count(patch_streamlit_head.MARK_START) == 1
    assert 'property="og:image"' in text and 'name="description"' in text
