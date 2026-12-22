"""Smoke tests for the dashboard, run headless against a temporary database."""

from pathlib import Path

from streamlit.testing.v1 import AppTest

from tracker import db
from tracker.holdings import import_holdings
from tracker.prices import save_prices

ROOT = Path(__file__).parent.parent


def test_dashboard_empty_then_filled(monkeypatch, tmp_path):
    """Shows a hint with no data, and metrics plus a missing-price warning with data."""
    real_connect = db.connect
    monkeypatch.setattr(db, "connect", lambda: real_connect(tmp_path / "t.db"))
    app = AppTest.from_file(str(ROOT / "dashboard.py"), default_timeout=30).run()
    assert not app.exception and "No holdings" in app.info[0].value

    conn = db.connect()
    import_holdings(conn, (ROOT / "holdings.example.csv").read_bytes())
    save_prices(conn, [("D05.SI", "2026-12-21", 40.0)])
    app.run()
    assert not app.exception
    assert app.metric[0].value == "S$12,000.00"
    assert "AAPL" in app.warning[0].value
