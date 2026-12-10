"""Weekly rotating backups of data.db: due once a week, keeps the newest 4."""
import sqlite3
from datetime import date, timedelta

import backup_db as b


def test_backup_rotation(tmp_path):
    db = tmp_path / "data.db"
    conn = sqlite3.connect(db)
    conn.execute("CREATE TABLE t (x)")
    conn.execute("INSERT INTO t VALUES (42)")
    conn.commit()
    conn.close()
    folder = tmp_path / "backups"
    assert b.due(folder, date(2026, 12, 9))  # no backups yet
    start = date(2026, 11, 1)
    for week in range(6):
        b.back_up(db, folder, start + timedelta(weeks=week))
    names = [p.name for p in b.backups(folder)]
    assert names == [f"data-{(start + timedelta(weeks=w)).isoformat()}.db" for w in range(2, 6)]
    copy = sqlite3.connect(b.backups(folder)[-1])
    assert copy.execute("SELECT x FROM t").fetchone() == (42,)
    copy.close()
    newest = start + timedelta(weeks=5)
    assert not b.due(folder, newest + timedelta(days=6))
    assert b.due(folder, newest + timedelta(days=7))
