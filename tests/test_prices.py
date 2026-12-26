"""Tests for price fetching and storage; Yahoo is mocked so nothing hits the network."""

from tracker import prices
from tracker.db import connect, init_db


def test_symbols_needed_adds_fx_only_for_non_sgd():
    """Stocks are deduped and only non-SGD currencies add an FX pair."""
    assert prices.symbols_needed([("D05.SI", "SGD"), ("AAPL", "USD"), ("D05.SI", "SGD")]) == [
        "AAPL",
        "D05.SI",
        "USDSGD=X",
    ]


def test_fetch_closes_reports_failures(monkeypatch):
    """A failing symbol is returned in `failed` and doesn't stop the others."""
    monkeypatch.setattr(prices, "fetch_one", lambda s: None if s == "BAD" else [(s, "2026-12-19", 1.0)])
    rows, failed = prices.fetch_closes(["OK", "BAD"])
    assert rows == [("OK", "2026-12-19", 1.0)] and failed == ["BAD"]


def test_save_prices_is_idempotent():
    """Saving the same (ticker, date) twice overwrites instead of duplicating."""
    conn = connect(":memory:")
    init_db(conn)
    prices.save_prices(conn, [("D05.SI", "2026-12-19", 35.0)])
    prices.save_prices(conn, [("D05.SI", "2026-12-19", 36.0)])
    assert tuple(conn.execute("SELECT COUNT(*), MAX(close) FROM prices").fetchone()) == (1, 36.0)


def test_recent_closes_keeps_the_newest_oldest_first():
    """The trend line gets the last N closes in date order, whatever order they were saved in."""
    conn = connect(":memory:")
    init_db(conn)
    days = [("D05.SI", f"2026-12-{d}", float(d)) for d in (19, 17, 18)]
    prices.save_prices(conn, days)
    assert prices.recent_closes(conn, 2) == {"D05.SI": [18.0, 19.0]}
