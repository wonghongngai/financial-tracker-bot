import time
import tomllib
from datetime import UTC, datetime, timedelta

from ..config import ROOT
from ..holdings import Holding, load_holdings
from .filter import Terms, select
from .sources import fetch_all

STAMP = "%Y-%m-%dT%H:%M:%SZ"  # UTC; sorts correctly as text


def cutoff(days: int) -> str:
    return (datetime.now(UTC) - timedelta(days=days)).strftime(STAMP)


def load_terms(holdings: list[Holding]) -> tuple[Terms, Terms]:
    path = ROOT / "aliases.toml"
    if not path.exists():
        path = ROOT / "aliases.example.toml"
    config = tomllib.loads(path.read_text(encoding="utf-8"))
    tickers = {
        h.ticker: config.get("tickers", {}).get(h.ticker, [h.name]) for h in holdings
    }
    sectors = {
        h.sector: config.get("sectors", {}).get(h.sector, [h.sector])
        for h in holdings
        if h.sector
    }
    return tickers, sectors


def update(conn) -> tuple[int, list[str]]:
    holdings = load_holdings(conn)
    if not holdings:
        return 0, []
    tickers, sectors = load_terms(holdings)
    queries = [" OR ".join(f'"{w}"' for w in words) for words in tickers.values()]
    items, failed = fetch_all(queries + list(sectors))
    known = [
        dict(r)
        for r in conn.execute(
            "SELECT url, title, tickers, sector FROM news WHERE fetched_at >= ?",
            (cutoff(7),),
        )
    ]
    now = cutoff(0)
    rows = [
        {
            **a,
            "published_at": (
                time.strftime(STAMP, a["published"]) if a["published"] else now
            ),
            "fetched_at": now,
        }
        for a in select(items, tickers, sectors, known)
    ]
    with conn:
        before = conn.total_changes
        conn.executemany(
            """INSERT OR IGNORE INTO news (url, title, source, published_at, tickers, sector, summary, fetched_at)
               VALUES (:url, :title, :source, :published_at, :tickers, :sector, :summary, :fetched_at)""",
            rows,
        )
    return conn.total_changes - before, failed


def recent(
    conn, ticker: str, sector: str, days: int = 7, limit: int = 10
) -> list[dict]:
    """Newest stored articles for a holding: company stories first, then sector stories."""
    query = """SELECT title, url, source, published_at, summary,
                      instr(',' || tickers || ',', ',' || :ticker || ',') > 0 AS company
               FROM news
               WHERE published_at >= :since
                 AND (company OR (:sector != '' AND instr(',' || sector || ',', ',' || :sector || ',') > 0))
               ORDER BY company DESC, published_at DESC LIMIT :limit"""
    args = {"ticker": ticker, "sector": sector, "since": cutoff(days), "limit": limit}
    return [dict(r) for r in conn.execute(query, args)]
