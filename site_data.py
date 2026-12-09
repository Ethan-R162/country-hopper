"""
Where the website gets its data: a read-only copy of site.db.

On Render: downloads site.db from the GitHub Release "data-latest" (public, no
token needed) and checks for a newer copy every REFRESH_HOURS hours.
Locally: set SITE_DB_LOCAL=site.db to use a file you built with export_site_db.py.

The database is opened READ-ONLY, and the site runs with SITE_MODE=1, which makes
every API function refuse to run. So no user request can ever spend API quota.
"""

import os
import sqlite3
import tempfile
import time
from pathlib import Path

import requests

SITE_DB_URL = os.environ.get(
    "SITE_DB_URL",
    "https://github.com/Ethan-R162/country-hopper/releases/download/data-latest/site.db")
LOCAL = os.environ.get("SITE_DB_LOCAL")
CACHE = Path(tempfile.gettempdir()) / "country_hopper_site.db"
REFRESH_HOURS = 6


class DataUnavailable(Exception):
    """site.db can't be found or downloaded; the message is safe to show to visitors."""


def db_path():
    """Path to a current site.db, downloading it if missing or older than REFRESH_HOURS."""
    if LOCAL:
        if not Path(LOCAL).exists():
            raise DataUnavailable(f"SITE_DB_LOCAL points to {LOCAL}, which doesn't exist. "
                                  "Build it with: python export_site_db.py --no-upload")
        return Path(LOCAL)
    fresh = CACHE.exists() and time.time() - CACHE.stat().st_mtime < REFRESH_HOURS * 3600
    if not fresh:
        try:
            r = requests.get(SITE_DB_URL, timeout=60)
            r.raise_for_status()
            tmp = CACHE.with_suffix(".tmp")
            tmp.write_bytes(r.content)
            tmp.replace(CACHE)
        except requests.RequestException:
            if not CACHE.exists():  # no data at all
                raise DataUnavailable("The flight data couldn't be downloaded right now. "
                                      "Please try again in a few minutes.")
            # otherwise keep using the older copy
    return CACHE


def connect(path):
    """Open site.db read-only (mode=ro): the site can't change it, even by mistake."""
    return sqlite3.connect(f"file:{Path(path).as_posix()}?mode=ro", uri=True)


def meta(conn):
    return dict(conn.execute("SELECT key, value FROM meta").fetchall())
