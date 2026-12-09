"""The site's name and wording, in one place (the name isn't final).

After changing NAME or DESCRIPTION, run `python make_brand_assets.py` to redraw the favicon
and the social preview image. The page <head> (title, description, preview tags) is patched
from these values when Render builds the site (patch_streamlit_head.py).
"""

NAME = "Country Hopper"
HEADLINE = "See more countries for less"
TAGLINE = ("Tell us where you've been and what you can spend. We plan the trips, flights and "
           "trains that add the most new countries.")
DESCRIPTION = ("Plan budget trips that add the most new countries: flights, trains and stays "
               "from Copenhagen, Malmö and Stockholm, within your budget.")
SITE_URL = "https://country-hopper.onrender.com"
