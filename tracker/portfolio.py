"""Positions, P&L in SGD and allocation. Pure functions: no database, no network."""

from dataclasses import dataclass

from .holdings import Holding

Closes = dict[str, tuple[float, float | None]]


@dataclass(frozen=True)
class Position:
    """One ticker across all brokers. SGD fields are None when a price or FX rate is missing."""

    ticker: str
    name: str
    sector: str
    currency: str
    shares: float
    avg_cost: float
    price: float | None
    value_sgd: float | None = None
    pnl_sgd: float | None = None
    pnl_pct: float | None = None
    day_change_sgd: float | None = None


def build_positions(holdings: list[Holding], closes: Closes) -> list[Position]:
    """Aggregate holdings by ticker and value them at the latest close and FX rate."""
    grouped: dict[str, list[Holding]] = {}
    for h in holdings:
        grouped.setdefault(h.ticker, []).append(h)

    positions = []
    for ticker, hs in grouped.items():
        first = hs[0]
        if len({h.currency for h in hs}) > 1:
            raise ValueError(f"{ticker}: brokers disagree on currency")
        shares = sum(h.shares for h in hs)
        cost = sum(h.shares * h.avg_cost for h in hs)
        price, prev = closes.get(ticker, (None, None))
        fx = (
            1.0
            if first.currency == "SGD"
            else closes.get(f"{first.currency}SGD=X", (None, None))[0]
        )

        values = {}
        if price is not None and fx is not None:
            value = shares * price * fx
            pnl = value - cost * fx
            values = {
                "value_sgd": value,
                "pnl_sgd": pnl,
                "pnl_pct": pnl / (cost * fx) if cost else None,
                "day_change_sgd": (
                    None if prev is None else shares * (price - prev) * fx
                ),
            }
        positions.append(
            Position(
                ticker,
                first.name,
                first.sector,
                first.currency,
                shares,
                cost / shares,
                price,
                **values,
            )
        )
    return positions


def totals(positions: list[Position]) -> dict:
    """Portfolio totals over priced positions; unpriced tickers are listed in `missing`."""
    priced = [p for p in positions if p.value_sgd is not None]
    value = sum(p.value_sgd or 0 for p in priced)
    pnl = sum(p.pnl_sgd or 0 for p in priced)
    return {
        "value_sgd": value,
        "pnl_sgd": pnl,
        "pnl_pct": pnl / (value - pnl) if value != pnl else None,
        "day_change_sgd": sum(p.day_change_sgd or 0 for p in priced),
        "missing": [p.ticker for p in positions if p.value_sgd is None],
    }


def weights(positions: list[Position], key: str = "ticker") -> dict[str, float]:
    """Share of total value grouped by a Position field, e.g. "ticker" or "sector"."""
    total = totals(positions)["value_sgd"]
    out: dict[str, float] = {}
    for p in positions:
        if p.value_sgd is not None:
            k = getattr(p, key)
            out[k] = out.get(k, 0) + p.value_sgd / total

    return out
