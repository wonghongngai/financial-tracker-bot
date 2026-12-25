"""Tests for the morning job. Prices, news and the AI are faked and Telegram is a list, so nothing is fetched or sent."""

from datetime import datetime

from tracker import jobs
from tracker.config import TZ
from tracker.db import connect, init_db


def today() -> str:
    return datetime.now(TZ).date().isoformat()


def make_conn(monkeypatch, generate_fails: bool = False):
    conn = connect(":memory:")
    init_db(conn)
    monkeypatch.setattr(jobs, "refresh", lambda conn: [])
    monkeypatch.setattr(jobs, "update", lambda conn: (0, []))

    def fake_generate(conn):
        if generate_fails:
            raise RuntimeError("model down")
        conn.execute(
            "INSERT INTO briefs (date, created_at, content_md) VALUES (?, ?, ?)",
            (today(), "now", "BRIEF"),
        )
        return "BRIEF"

    monkeypatch.setattr(jobs, "generate", fake_generate)
    return conn


def sent_count(conn) -> int:
    return conn.execute("SELECT COUNT(*) FROM briefs WHERE sent_ok = 1").fetchone()[0]


def test_sends_once_and_marks_sent(monkeypatch):
    conn = make_conn(monkeypatch)
    sent = []
    assert jobs.morning(conn, sent.append) == 0
    assert jobs.morning(conn, sent.append) == 0  # rerun: nothing generated or sent
    assert sent == ["BRIEF"]
    assert sent_count(conn) == 1


def test_failed_generation_sends_short_error_and_stays_unsent(monkeypatch):
    conn = make_conn(monkeypatch, generate_fails=True)
    sent = []
    assert jobs.morning(conn, sent.append) == 1
    assert sent == [f"Morning brief failed for {today()}: model down"]
    assert sent_count(conn) == 0


def test_failed_send_leaves_brief_unsent(monkeypatch):
    conn = make_conn(monkeypatch)

    def broken(md):
        raise OSError("network down")

    assert jobs.morning(conn, broken) == 1
    assert sent_count(conn) == 0
