import json
import os
import sqlite3
import time
from pathlib import Path

# MM_DB lets a test run, or a second copy of the service, keep the database somewhere
# else instead of next to the seed data.
DB_PATH = Path(os.getenv("MM_DB", str(Path(__file__).resolve().parent.parent / "data" / "maintenance.db")))
SEED = Path(__file__).resolve().parent.parent / "data" / "seed.json"

SCHEMA = """
CREATE TABLE IF NOT EXISTS machines(id TEXT PRIMARY KEY, data TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS incidents(id TEXT PRIMARY KEY, machine_id TEXT, data TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS conversations(id INTEGER PRIMARY KEY AUTOINCREMENT, title TEXT, machine_id TEXT, created REAL);
CREATE TABLE IF NOT EXISTS messages(id INTEGER PRIMARY KEY AUTOINCREMENT, conversation_id INTEGER, role TEXT, content TEXT, created REAL);
CREATE TABLE IF NOT EXISTS feedback(id INTEGER PRIMARY KEY AUTOINCREMENT, message_id INTEGER, helpful INTEGER, note TEXT, created REAL);
CREATE TABLE IF NOT EXISTS guide_reports(id INTEGER PRIMARY KEY AUTOINCREMENT, doc_id TEXT, page INTEGER, note TEXT, created REAL);
CREATE TABLE IF NOT EXISTS machine_reports(id INTEGER PRIMARY KEY AUTOINCREMENT, machine_id TEXT, text TEXT, created REAL);
CREATE TABLE IF NOT EXISTS recent(kind TEXT, ref TEXT, ts REAL, PRIMARY KEY(kind, ref));
"""


def conn():
    c = sqlite3.connect(DB_PATH)
    c.row_factory = sqlite3.Row
    return c


def init(reset: bool = False):
    if reset and DB_PATH.exists():
        DB_PATH.unlink()
    with conn() as c:
        c.executescript(SCHEMA)
        if c.execute("SELECT COUNT(*) FROM machines").fetchone()[0] == 0:
            seed = json.loads(SEED.read_text())
            for m in seed["machines"]:
                c.execute("INSERT INTO machines VALUES(?,?)", (m["id"], json.dumps(m)))
            for i in seed["incidents"]:
                c.execute("INSERT INTO incidents VALUES(?,?,?)", (i["id"], i["machine_id"], json.dumps(i)))


def now():
    return time.time()
