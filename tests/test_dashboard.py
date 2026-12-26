"""Smoke tests for the dashboard, run headless against a temporary database."""

from pathlib import Path

import pyarrow as pa
from streamlit.testing.v1 import AppTest

from tracker import db, prices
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

    save_prices(conn, [("D05.SI", "2026-12-22", 41.0), ("O39.SI", "2026-12-21", 20.0)])
    save_prices(conn, [("O39.SI", "2026-12-22", 19.0)])
    app.run()
    assert not app.exception
    assert app.metric[0].delta == "+0.00 (+0.00%) today"
    assert [m.value for m in app.metric[2:4]] == ["D05.SI", "O39.SI"]

    with conn:
        conn.execute(
            "INSERT INTO views (date, ticker, stance, confidence, reasoning, would_change_if, source_urls) "
            """VALUES ('2026-12-22', 'D05.SI', 'positive', 'medium', 'Pays S$1', 'Cuts', '["https://x.test"]')"""
        )
        conn.execute(
            "INSERT INTO briefs (date, created_at, content_md) "
            "VALUES ('2026-12-22', '2026-12-22T00:45:00+00:00', 'Value S$5\nDay S$1')"
        )
    app.run()
    assert not app.exception
    shown = [m.value for m in app.markdown]
    assert any(":green-badge[positive · medium]" in m for m in shown)
    # measured from the 21 Dec close (40), not the view's own day (41)
    assert any("Price since 2026-12-22: :green[+2.50%]" in m for m in shown)
    assert "Value S\\$5  \nDay S\\$1" in shown
    assert app.selectbox[0].options == ["Tue 22 Dec 2026, 08:45 SGT"]
    assert [t.label for t in app.tabs] == ["Overview", "News", "AI"]

    save_prices(conn, [("O39.SI", "2026-12-23", 10.0)])
    app.run()
    assert not app.exception
    pnl, sectors = (
        pa.ipc.open_stream(c.proto.datasets[0].data.data).read_pandas()
        for c in app.get("vega_lite_chart")
    )
    # DBS gains (green), OCBC loses (red), stocks without a price are left out
    assert dict(zip(pnl["Ticker"], pnl["colour"])) == {
        "D05.SI": "#0aac23",
        "O39.SI": "#dc3c3d",
    }
    assert list(sectors["Sector"]) == ["Singapore banks 100%"]


def test_import_also_fetches_prices(monkeypatch, tmp_path):
    """A newly imported stock gets a value straight away, without pressing Refresh prices."""
    real_connect = db.connect
    monkeypatch.setattr(db, "connect", lambda: real_connect(tmp_path / "t.db"))
    monkeypatch.setattr(
        prices, "fetch_one", lambda s: [(s, "2026-12-24", 7.0)] if s == "U11.SI" else None
    )
    app = AppTest.from_file(str(ROOT / "dashboard.py"), default_timeout=30).run()
    csv = b"ticker,name,shares,avg_cost,broker\nU11.SI,UOB,100,6.543,Webull\nBAD.SI,Bad,1,1,Webull\n"
    app.file_uploader[0].upload("h.csv", csv, "text/csv").run()
    next(b for b in app.button if b.label == "Import").click().run()
    assert not app.exception
    assert app.metric[0].value == "S$700.00"
    assert "BAD.SI" in app.sidebar.warning[0].value
