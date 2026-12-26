"""Fetch daily closes (stocks and FX pairs) from Yahoo via yfinance and store them."""

import logging
import time

import yfinance as yf

log = logging.getLogger(__name__)

Row = tuple[str, str, float]


def symbols_needed(positions: list[tuple[str, str]]) -> list[str]:
    """From (ticker, currency) pairs, return every symbol to fetch: stocks plus FX pairs to SGD."""
    stocks = {t for t, _ in positions}
    fx = {f"{c}SGD=X" for _, c in positions if c != "SGD"}
    return sorted(stocks | fx)


def fetch_one(symbol: str, attempts: int = 3, pause: float = 1.0) -> list[Row] | None:
    """Last ~10 days of closes for one symbol, or None if every attempt failed or came back empty."""
    for i in range(attempts):
        try:
            df = yf.Ticker(symbol).history(period="10d", auto_adjust=False)
            if not df.empty:
                return [
                    (symbol, str(d)[:10], round(c, 4))
                    for d, c in df["Close"].dropna().astype(float).to_dict().items()
                ]
            log.warning("%s: empty result (attempt %d)", symbol, i + 1)
        except Exception as e:
            log.warning("%s: %s (attempt %d)", symbol, e, i + 1)
        if i < attempts - 1:
            time.sleep(pause * 2**i)
    return None


def fetch_closes(symbols: list[str]) -> tuple[list[Row], list[str]]:
    """Fetch every symbol; return (all rows, symbols that failed)."""
    rows: list[Row] = []
    failed: list[str] = []
    for s in symbols:
        got = fetch_one(s)
        if got is None:
            failed.append(s)
        else:
            rows.extend(got)
    return rows, failed


def save_prices(conn, rows: list[Row]) -> None:
    """Upsert closes; re-running the same day overwrites instead of duplicating."""
    with conn:
        conn.executemany(
            "INSERT OR REPLACE INTO prices (ticker, date, close) VALUES (?, ?, ?)", rows
        )


def refresh(conn) -> list[str]:
    """Fetch and store prices for everything held. Returns the symbols that failed."""
    positions = [
        (r["ticker"], r["currency"])
        for r in conn.execute("SELECT DISTINCT ticker, currency FROM holdings")
    ]
    rows, failed = fetch_closes(symbols_needed(positions))
    save_prices(conn, rows)
    return failed


def latest_closes(conn) -> dict[str, tuple[float, float | None]]:
    """For each stored symbol, return (last close, previous close or None)."""
    seen: dict[str, list[float]] = {}
    for r in conn.execute(
        "SELECT ticker, close FROM prices ORDER BY ticker, date DESC"
    ):
        seen.setdefault(r["ticker"], []).append(r["close"])
    return {t: (c[0], c[1] if len(c) > 1 else None) for t, c in seen.items()}


def recent_closes(conn, days: int = 10) -> dict[str, list[float]]:
    """For each stored symbol, return its last `days` closes, oldest first."""
    seen: dict[str, list[float]] = {}
    for r in conn.execute("SELECT ticker, close FROM prices ORDER BY ticker, date"):
        seen.setdefault(r["ticker"], []).append(r["close"])
    return {t: c[-days:] for t, c in seen.items()}
