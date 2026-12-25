"""SQLite connection and schema: one file under data/ shared by the dashboard, bot and jobs."""

import sqlite3
from pathlib import Path

from .config import DB_PATH

SCHEMA = """
CREATE TABLE IF NOT EXISTS holdings (
    id       INTEGER PRIMARY KEY,
    ticker   TEXT NOT NULL,
    name     TEXT NOT NULL,
    shares   REAL NOT NULL CHECK (shares > 0),
    avg_cost REAL NOT NULL CHECK (avg_cost >= 0),
    currency TEXT NOT NULL,
    broker   TEXT NOT NULL,
    sector   TEXT NOT NULL DEFAULT '',
    UNIQUE (ticker, broker)
);
CREATE TABLE IF NOT EXISTS prices (
    ticker TEXT NOT NULL,
    date   TEXT NOT NULL,
    close  REAL NOT NULL,
    PRIMARY KEY (ticker, date)
);
CREATE TABLE IF NOT EXISTS news (
    id           INTEGER PRIMARY KEY,
    url          TEXT NOT NULL UNIQUE,
    title        TEXT NOT NULL,
    source       TEXT NOT NULL,
    published_at TEXT NOT NULL,
    tickers      TEXT NOT NULL,
    sector       TEXT NOT NULL,
    summary      TEXT NOT NULL,
    fetched_at   TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS briefs (
    id         INTEGER PRIMARY KEY,
    date       TEXT NOT NULL,
    created_at TEXT NOT NULL,
    content_md TEXT NOT NULL,
    sent_ok    INTEGER NOT NULL DEFAULT 0
);
CREATE TABLE IF NOT EXISTS views (
    id              INTEGER PRIMARY KEY,
    date            TEXT NOT NULL,
    ticker          TEXT NOT NULL,
    stance          TEXT NOT NULL,
    confidence      TEXT NOT NULL,
    reasoning       TEXT NOT NULL,
    would_change_if TEXT NOT NULL,
    source_urls     TEXT NOT NULL,
    UNIQUE (date, ticker)
);
"""


def connect(path: str | Path = DB_PATH) -> sqlite3.Connection:
    """Open the database (creating data/ if needed) in WAL mode so several processes can share it.

    Pass ":memory:" in tests.
    """
    if str(path) != ":memory:":
        Path(path).parent.mkdir(parents=True, exist_ok=True)
    conn = sqlite3.connect(path)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA journal_mode=WAL")
    return conn


def init_db(conn: sqlite3.Connection) -> None:
    """Create the tables if missing. Safe on every start, but never alters an existing table."""
    conn.executescript(SCHEMA)
