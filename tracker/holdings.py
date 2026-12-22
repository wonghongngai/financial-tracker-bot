"""Parse and validate the holdings CSV, then upsert it into SQLite."""

import csv
import io
import math
from dataclasses import asdict, dataclass

REQUIRED = ["ticker", "name", "shares", "avg_cost", "broker"]


@dataclass(frozen=True)
class Holding:
    """One position at one broker, priced in the stock's own currency."""

    ticker: str
    name: str
    shares: float
    avg_cost: float
    currency: str
    broker: str
    sector: str


def infer_currency(ticker: str) -> str:
    """SGD for SGX (.SI) tickers, otherwise USD."""
    return "SGD" if ticker.endswith(".SI") else "USD"


def parse_holdings(text: str) -> tuple[list[Holding], list[str]]:
    """Parse CSV text into (valid holdings, errors).

    Errors carry line numbers; a bad row is reported, never skipped silently.
    """
    reader = csv.DictReader(io.StringIO(text))
    missing = [c for c in REQUIRED if c not in (reader.fieldnames or [])]
    if missing:
        return [], [f"line 1: missing column(s): {', '.join(missing)}"]

    holdings: list[Holding] = []
    errors: list[str] = []
    seen: dict[tuple[str, str], int] = {}

    for line, raw in enumerate(reader, start=2):
        r = {k: (v or "").strip() for k, v in raw.items() if k}
        problems: list[str] = []

        ticker = r["ticker"].upper()
        if not ticker:
            problems.append("ticker is empty")
        for f in ("name", "broker"):
            if not r[f]:
                problems.append(f"{f} is empty")

        nums = {}
        for f, ok in (("shares", lambda x: x > 0), ("avg_cost", lambda x: x >= 0)):
            try:
                x = float(r[f])
            except ValueError:
                problems.append(f"{f} {r[f]!r} is not a number")
                continue
            if not math.isfinite(x) or not ok(x):
                problems.append(f"{f} {r[f]!r} is out of range")
            else:
                nums[f] = x
        key = (ticker, r["broker"])
        if key in seen:
            problems.append(
                f"duplicate ({ticker}, {r['broker']}), first seen on line {seen[key]}"
            )

        if problems:
            errors.append(f"line {line}: " + "; ".join(problems))
            continue
        seen[key] = line
        holdings.append(
            Holding(
                ticker,
                r["name"],
                nums["shares"],
                nums["avg_cost"],
                r.get("currency", "").upper() or infer_currency(ticker),
                r["broker"],
                r.get("sector", ""),
            )
        )
    return holdings, errors


def load_holdings(conn) -> list[Holding]:
    """Read every holding (one per ticker per broker) from the database."""
    query = (
        "SELECT ticker, name, shares, avg_cost, currency, broker, sector FROM holdings"
    )
    return [Holding(**dict(r)) for r in conn.execute(query)]


def upsert_holdings(conn, holdings: list[Holding], replace: bool = False) -> None:
    """Insert or update holdings keyed on (ticker, broker).

    replace=True clears the table first; everything runs in one transaction.
    """
    with conn:
        if replace:
            conn.execute("DELETE FROM holdings")
        conn.executemany(
            """INSERT INTO holdings (ticker, name, shares, avg_cost, currency, broker, sector)
               VALUES (:ticker, :name, :shares, :avg_cost, :currency, :broker, :sector)
               ON CONFLICT(ticker, broker) DO UPDATE SET
                 name=excluded.name, shares=excluded.shares, avg_cost=excluded.avg_cost,
                 currency=excluded.currency, sector=excluded.sector""",
            [asdict(h) for h in holdings],
        )


def import_holdings(conn, data: bytes, replace: bool = False) -> tuple[int, list[str]]:
    """Import CSV bytes, all or nothing. Returns (rows imported, errors)."""
    try:
        text = data.decode("utf-8-sig")
    except UnicodeDecodeError:
        return 0, ["file is not UTF-8 text"]
    holdings, errors = parse_holdings(text)
    if errors or not holdings:
        return 0, errors or ["no holdings in file"]
    upsert_holdings(conn, holdings, replace)
    return len(holdings), []
