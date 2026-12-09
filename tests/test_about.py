from site_about import ABOUT_TEXT, contact_line


def test_about_has_required_parts():
    text = ABOUT_TEXT.lower()
    assert "we may earn a commission from bookings, at no cost to you" in text
    assert "no accounts" in text and "no tracking" in text
    assert "cached estimate" in text and "live price" in text


def test_contact_line():
    assert "coming soon" in contact_line("")
    assert "coming soon" in contact_line("   ")
    assert contact_line("hello@example.com").endswith("hello@example.com")
