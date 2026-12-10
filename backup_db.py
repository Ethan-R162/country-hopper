"""
Weekly backups of data.db: a consistent copy in backups/ (git-ignored), keeping the last KEEP.

    python backup_db.py            # back up if the newest backup is a week old (or none yet)
    python backup_db.py --force    # back up now

daily_fetch.bat runs it before fetching, so a bad fetch can always be undone by copying a
backup over data.db. Uses SQLite's backup API, so the copy is consistent even mid-write.
"""

import argparse
import sqlite3
from datetime import date, timedelta
from pathlib import Path

HERE = Path(__file__).parent
DB = HERE / "data.db"
BACKUP_DIR = HERE / "backups"
KEEP = 4
EVERY_DAYS = 7


def backups(folder=BACKUP_DIR):
    """Existing backups, oldest first (names sort by date: data-YYYY-MM-DD.db)."""
    return sorted(folder.glob("data-????-??-??.db"))


def due(folder=BACKUP_DIR, today=None, every_days=EVERY_DAYS):
    today = today or date.today()
    found = backups(folder)
    if not found:
        return True
    newest = date.fromisoformat(found[-1].stem.removeprefix("data-"))
    return today - newest >= timedelta(days=every_days)


def back_up(db=DB, folder=BACKUP_DIR, today=None, keep=KEEP):
    """Copy db to folder/data-<today>.db and delete all but the newest `keep`. Returns the path."""
    today = today or date.today()
    folder.mkdir(exist_ok=True)
    target = folder / f"data-{today.isoformat()}.db"
    src = sqlite3.connect(f"file:{Path(db).as_posix()}?mode=ro", uri=True)
    dst = sqlite3.connect(target)
    with dst:
        src.backup(dst)
    src.close()
    dst.close()
    for old in backups(folder)[:-keep]:
        old.unlink()
    return target


def main():
    p = argparse.ArgumentParser(description="Weekly rotating backups of data.db.")
    p.add_argument("--force", action="store_true", help="back up now, even if not due")
    args = p.parse_args()
    if not DB.exists():
        print("backup: no data.db yet, nothing to back up")
        return
    if args.force or due():
        path = back_up()
        print(f"backup: saved {path.name} ({path.stat().st_size / 1e6:.1f} MB); keeping the last {KEEP}")
    else:
        print(f"backup: not due (newest is {backups()[-1].name})")


if __name__ == "__main__":
    main()
