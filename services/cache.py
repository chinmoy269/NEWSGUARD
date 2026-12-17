"""Optional bounded SQLite cache of successful publisher reads."""
import hashlib
import json
import os
from pathlib import Path
import sqlite3
from contextlib import closing


def pages(url, bucket, body=None):
    if os.getenv("NEWSGUARD_DISK_CACHE") != "1":
        return
    key = hashlib.sha256(url.encode()).hexdigest()
    try:
        folder = Path(__file__).resolve().parents[1] / "instance"
        folder.mkdir(exist_ok=True)
        with closing(sqlite3.connect(folder / "pages.sqlite", timeout=.25)) as db, db:
            db.execute("CREATE TABLE IF NOT EXISTS pages (key TEXT PRIMARY KEY, bucket INTEGER, body TEXT)")
            db.execute("DELETE FROM pages WHERE bucket != ?", (bucket,))
            if body is None:
                row = db.execute("SELECT body FROM pages WHERE key=?", (key,)).fetchone()
                if row:
                    data = json.loads(row[0])
                    if isinstance(data, list) and all(isinstance(p, str) for p in data):
                        return data
            elif body:
                db.execute("INSERT OR REPLACE INTO pages VALUES (?,?,?)", (key, bucket, json.dumps(body)))
                db.execute("DELETE FROM pages WHERE rowid NOT IN (SELECT rowid FROM pages ORDER BY rowid DESC LIMIT 48)")
    except (OSError, sqlite3.Error, ValueError):
        return

