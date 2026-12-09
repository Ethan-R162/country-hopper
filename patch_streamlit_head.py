"""Give the site a proper <head>: title, description, favicon and link-preview tags.

Streamlit serves its own static index.html (title "Streamlit", no description) and has no
setting for this. Link previews (WhatsApp, Slack, iMessage...) read that file without running
the app, so we patch the installed copy at build time (render.yaml's buildCommand):

    python patch_streamlit_head.py

Safe to run again: it rewrites the title and replaces its own tags each time.
Values come from brand.py; images from static/ (see make_brand_assets.py).
"""
import html
import re
import shutil
from pathlib import Path

import streamlit

import brand

MARK_START, MARK_END = "<!-- country-hopper:head -->", "<!-- /country-hopper:head -->"


def head_tags():
    title, desc = html.escape(brand.NAME), html.escape(brand.DESCRIPTION)
    image = f"{brand.SITE_URL}/app/static/og-image.png"
    tags = [
        f'<meta name="description" content="{desc}" />',
        '<meta name="theme-color" content="#0F766E" />',
        '<link rel="apple-touch-icon" href="./app/static/icon-180.png" />',
        f'<meta property="og:type" content="website" />',
        f'<meta property="og:site_name" content="{title}" />',
        f'<meta property="og:title" content="{title}: {html.escape(brand.HEADLINE)}" />',
        f'<meta property="og:description" content="{desc}" />',
        f'<meta property="og:url" content="{brand.SITE_URL}/" />',
        f'<meta property="og:image" content="{image}" />',
        '<meta property="og:image:width" content="1200" />',
        '<meta property="og:image:height" content="630" />',
        '<meta name="twitter:card" content="summary_large_image" />',
        f'<meta name="twitter:title" content="{title}" />',
        f'<meta name="twitter:description" content="{desc}" />',
        f'<meta name="twitter:image" content="{image}" />',
    ]
    return MARK_START + "".join(tags) + MARK_END


def patch(index_path, favicon=None):
    text = Path(index_path).read_text(encoding="utf-8")
    text = re.sub(re.escape(MARK_START) + ".*?" + re.escape(MARK_END), "", text, flags=re.S)
    text = re.sub(r"<title>.*?</title>", f"<title>{html.escape(brand.NAME)}</title>", text, count=1,
                  flags=re.S)
    text = text.replace("</head>", head_tags() + "</head>", 1)
    Path(index_path).write_text(text, encoding="utf-8")
    if favicon and Path(favicon).exists():
        shutil.copyfile(favicon, Path(index_path).with_name("favicon.png"))
    return text


def main():
    index = Path(streamlit.__file__).parent / "static" / "index.html"
    patch(index, Path(__file__).with_name("static") / "favicon.png")
    print(f"Patched {index}: title '{brand.NAME}', description, favicon, preview tags")


if __name__ == "__main__":
    main()
