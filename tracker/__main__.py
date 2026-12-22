"""Command line: python -m tracker import <file> [--replace] | prices | show."""

import argparse
import logging
import sys
from pathlib import Path

from .db import connect, init_db
from .holdings import load_holdings, parse_holdings, upsert_holdings
from .portfolio import build_positions, totals
from .prices import latest_closes, refresh


def import_csv(conn, path: str, replace: bool) -> int:
    """Import a holdings CSV. Any bad row means nothing is imported."""
    try:
        text = Path(path).read_text(encoding="utf-8-sig")
    except (OSError, UnicodeDecodeError) as e:
        print(f"Cannot read {path}: {e}", file=sys.stderr)
        return 1
    holdings, errors = parse_holdings(text)
    if errors or not holdings:
        print("\n".join(errors or ["no holdings in file"]), file=sys.stderr)
        print("Nothing imported.", file=sys.stderr)
        return 1
    upsert_holdings(conn, holdings, replace)
    print(f"Imported {len(holdings)} holdings.")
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
    args = parser.parse_args(argv)
    
    logging.basicConfig(level=logging.WARNING, format="%(levelname)s %(message)s")
    conn = connect()
    init_db(conn)
    if args.command == "import":
        return import_csv(conn, args.file, args.replace)
    if args.command == "prices":
        return update_prices(conn)
    return show(conn)


if __name__ == "__main__":
    sys.exit(main())
