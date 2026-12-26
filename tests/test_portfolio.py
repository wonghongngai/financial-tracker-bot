"""Tests for portfolio maths, using hand-checkable numbers."""

import pytest

from tracker.db import connect, init_db
from tracker.holdings import Holding, load_holdings, upsert_holdings
from tracker.portfolio import build_positions, totals, weights
from tracker.prices import latest_closes, save_prices


def holding(
    ticker="D05.SI",
    shares=100.0,
    avg_cost=10.0,
    currency="SGD",
    broker="Webull",
    sector="Banks",
):
    """Build a Holding with sensible defaults."""
    return Holding(ticker, ticker, shares, avg_cost, currency, broker, sector)


def test_brokers_are_combined_with_weighted_average_cost():
    """200 @ 34.50 plus 100 @ 38.20 averages to 35.73, not 36.35."""
    hs = [
        holding(shares=200, avg_cost=34.5),
        holding(shares=100, avg_cost=38.2, broker="Moomoo"),
    ]
    [p] = build_positions(hs, {"D05.SI": (40.0, 39.0)})
    assert p.shares == 300 and p.avg_cost == pytest.approx(35.7333, abs=1e-4)
    assert (
        p.value_sgd == 12000
        and p.pnl_sgd == pytest.approx(1280)
        and p.day_change_sgd == 300
    )


def test_usd_positions_convert_to_sgd():
    """Value, P&L and day change all use the latest FX rate."""
    hs = [holding("AAPL", shares=10, avg_cost=100, currency="USD")]
    [p] = build_positions(hs, {"AAPL": (110.0, 105.0), "USDSGD=X": (1.3, 1.29)})
    assert p.value_sgd == pytest.approx(1430) and p.pnl_sgd == pytest.approx(130)
    assert p.pnl_pct == pytest.approx(0.1) and p.day_change_sgd == pytest.approx(65)


def test_missing_price_or_fx_is_flagged_not_counted():
    """Unpriced positions stay listed but are left out of totals and weights."""
    hs = [holding(), holding("AAPL", currency="USD"), holding("Z74.SI")]
    ps = build_positions(hs, {"D05.SI": (10.0, None), "AAPL": (1.0, 1.0)})
    assert totals(ps)["missing"] == ["AAPL", "Z74.SI"]
    assert totals(ps)["value_sgd"] == 1000 and weights(ps, "sector") == {"Banks": 1.0}


def test_mixed_currency_for_one_ticker_is_an_error():
    """Costs in different currencies can't be summed."""
    with pytest.raises(ValueError):
        build_positions([holding(), holding(currency="USD", broker="Moomoo")], {})


def test_database_round_trip():
    """Holdings load back unchanged and latest_closes picks the two newest dates."""
    conn = connect(":memory:")
    init_db(conn)
    upsert_holdings(conn, [holding()])
    save_prices(
        conn,
        [
            ("D05.SI", "2026-12-17", 1.0),
            ("D05.SI", "2026-12-21", 3.0),
            ("D05.SI", "2026-12-18", 2.0),
        ],
    )
    assert load_holdings(conn) == [holding()]
    assert latest_closes(conn) == {"D05.SI": (3.0, 2.0)}
