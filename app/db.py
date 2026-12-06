"""SQLite connection handling.

Every request gets its own connection. Foreign keys are switched on per
connection (SQLite keeps them off by default), WAL mode lets readers work
while a check-out is being written, and busy_timeout makes a writer wait
for a lock instead of failing immediately with "database is locked".
"""
import sqlite3
from pathlib import Path

from flask import current_app, g

SCHEMA_FILE = Path(__file__).with_name("schema.sql")


def connect(path):
    conn = sqlite3.connect(path, timeout=10, isolation_level=None)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA foreign_keys = ON")
    conn.execute("PRAGMA journal_mode = WAL")
    conn.execute("PRAGMA busy_timeout = 5000")
    return conn


def get_db():
    if "db" not in g:
        g.db = connect(current_app.config["DATABASE"])
    return g.db


def close_db(_exc=None):
    conn = g.pop("db", None)
    if conn is not None:
        conn.close()


def init_db(path):
    conn = connect(path)
    conn.executescript(SCHEMA_FILE.read_text(encoding="utf-8"))
    conn.close()


def audit(action, *, actor_id=None, asset_id=None, detail=None, ip=None):
    get_db().execute(
        "INSERT INTO audit_log (actor_id, asset_id, action, detail, ip) VALUES (?, ?, ?, ?, ?)",
        (actor_id, asset_id, action, detail, ip),
    )
