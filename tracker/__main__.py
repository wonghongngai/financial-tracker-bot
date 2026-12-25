"""Command line: python -m tracker import <file> [--replace] | prices | show."""

import argparse
import logging
import sys
from pathlib import Path
import anthropic

from .db import connect, init_db
from .news.pipeline import recent, update
from .holdings import import_holdings, load_holdings
from .portfolio import build_positions, totals
from .prices import latest_closes, refresh
from .ai.brief import generate
from .bot import run_bot, send_brief, settings
from .config import load_env
from .jobs import morning as morning_job


def import_csv(conn, path: str, replace: bool) -> int:
    """Import a holdings CSV. Any bad row means nothing is imported."""
    try:
        data = Path(path).read_bytes()
    except OSError as e:
        print(f"Cannot read {path}: {e}", file=sys.stderr)
        return 1
    count, errors = import_holdings(conn, data, replace)
    if errors:
        print("\n".join(errors), file=sys.stderr)
        print("Nothing imported.", file=sys.stderr)
        return 1
    print(f"Imported {count} holdings.")
    return 0


def update_prices(conn) -> int:
    """Fetch and store latest closes, reporting any symbols that failed."""
    failed = refresh(conn)
    if failed:
        print(f"Failed: {', '.join(failed)}", file=sys.stderr)
        return 1
    print("Prices updated.")
    return 0


def fmt(value: float | None, spec: str = ",.2f") -> str:
    """Format a number, or "n/a" when it is missing."""
    return "n/a" if value is None else format(value, spec)


def show(conn) -> int:
    """Print every position and the portfolio totals in SGD."""
    positions = build_positions(load_holdings(conn), latest_closes(conn))
    if not positions:
        print("No holdings. Import a CSV first.")
        return 0
    print(
        f"{'Ticker':10}{'Shares':>10}{'Avg cost':>10}{'Price':>10}{'Value SGD':>13}{'P&L SGD':>12}{'P&L %':>8}{'Day SGD':>10}"
    )
    for p in positions:
        print(
            f"{p.ticker:10}{p.shares:>10,g}{p.avg_cost:>10.3f}{fmt(p.price, '.3f'):>10}"
            f"{fmt(p.value_sgd):>13}{fmt(p.pnl_sgd):>12}{fmt(p.pnl_pct, '.1%'):>8}{fmt(p.day_change_sgd):>10}"
        )
    t = totals(positions)
    print(
        f"\nTotal value SGD {fmt(t['value_sgd'])} | P&L {fmt(t['pnl_sgd'])} ({fmt(t['pnl_pct'], '.1%')}) | day {fmt(t['day_change_sgd'])}"
    )
    if t["missing"]:
        print(f"Not included (no price or FX): {', '.join(t['missing'])}")
    return 0


def news(conn, ticker: str | None) -> int:
    count, failed = update(conn)
    print(f"{count} new articles.")
    if failed:
        print(f"Failed: {', '.join(failed)}", file=sys.stderr)
    sectors = {h.ticker: h.sector for h in load_holdings(conn)}
    wanted = [ticker.upper()] if ticker else list(sectors)
    for t in wanted:
        if t not in sectors:
            print(f"{t} is not in your holdings.", file=sys.stderr)
            return 1
        print(f"\n{t}")
        for a in recent(conn, t, sectors[t], limit=5):
            tag = "" if a["company"] else "[sector] "
            print(f"  {a['published_at'][:10]} {tag}{a['title']} ({a['source']})")
    return 1 if failed else 0


def brief(conn) -> int:
    load_env()
    try:
        print(generate(conn))
    except (anthropic.AnthropicError, RuntimeError) as e:
        print(f"Brief failed: {e}", file=sys.stderr)
        return 1
    return 0


def morning(conn) -> int:
    load_env()
    try:
        settings()
    except RuntimeError as e:
        print(e, file=sys.stderr)
        return 1
    return morning_job(conn, send_brief)


def main(argv: list[str] | None = None) -> int:
    """Parse arguments and run one command; returns the exit code."""
    parser = argparse.ArgumentParser(prog="tracker")
    sub = parser.add_subparsers(dest="command", required=True)
    imp = sub.add_parser("import", help="import a holdings CSV")
    imp.add_argument("file")
    imp.add_argument(
        "--replace", action="store_true", help="delete existing holdings first"
    )
    sub.add_parser("prices", help="fetch latest prices and FX")
    sub.add_parser("show", help="show positions and totals")
    sub.add_parser("news", help="fetch and show news").add_argument("ticker", nargs="?")
    sub.add_parser("brief", help="write and print today's AI brief")
    sub.add_parser("bot", help="run the Telegram bot (long polling)")
    sub.add_parser("morning", help="refresh, write and send today's brief once")
    args = parser.parse_args(argv)

    logging.basicConfig(level=logging.WARNING, format="%(levelname)s %(message)s")
    conn = connect()
    init_db(conn)
    if args.command == "import":
        return import_csv(conn, args.file, args.replace)
    if args.command == "prices":
        return update_prices(conn)
    if args.command == "news":
        return news(conn, args.ticker)
    if args.command == "brief":
        return brief(conn)
    if args.command == "morning":
        return morning(conn)
    if args.command == "bot":
        return run_bot()
    return show(conn)


if __name__ == "__main__":
    sys.exit(main())
