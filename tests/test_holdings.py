"""Tests for CSV parsing, validation and upserting holdings."""

from pathlib import Path

from tracker.db import connect, init_db
from tracker.holdings import parse_holdings, upsert_holdings

EXAMPLE = Path(__file__).parent.parent / "holdings.example.csv"


def test_example_csv_parses_cleanly():
    """The shipped example CSV parses with no errors and infers USD for AAPL."""
    rows, errors = parse_holdings(EXAMPLE.read_text())
    assert errors == []
    assert len(rows) == 7
    assert {r.ticker: r.currency for r in rows}["AAPL"] == "USD"


def test_bad_rows_report_line_numbers():
    """Invalid rows are reported by line number and valid rows survive."""
    text = "ticker,name,shares,avg_cost,broker\nD05.SI,DBS,-5,34,Webull\nD05.SI,DBS,10,34,Webull\nD05.SI,DBS,x,34,Webull\n"
    rows, errors = parse_holdings(text)
    assert len(rows) == 1
    assert errors[0].startswith("line 2:") and errors[1].startswith("line 4:")


def test_duplicate_of_valid_row_is_rejected():
    """A repeated (ticker, broker) is an error; the first row wins and other brokers are fine."""
    text = "ticker,name,shares,avg_cost,broker\nD05.SI,DBS,10,34,Webull\nD05.SI,DBS,20,35,Webull\nD05.SI,DBS,5,36,Moomoo\n"
    rows, errors = parse_holdings(text)
    assert [(r.broker, r.shares) for r in rows] == [("Webull", 10), ("Moomoo", 5)]  # first wins; other broker is fine
    assert len(errors) == 1 and errors[0] == "line 3: duplicate (D05.SI, Webull), first seen on line 2"


def test_upsert_updates_existing_and_replace_clears():
    """Re-importing updates in place, and replace=True empties the table first."""
    conn = connect(":memory:")
    init_db(conn)
    rows, _ = parse_holdings(EXAMPLE.read_text())
    upsert_holdings(conn, rows)
    assert conn.execute("SELECT COUNT(*) FROM holdings").fetchone()[0] == 7

    again, _ = parse_holdings("ticker,name,shares,avg_cost,broker\nD05.SI,DBS,999,40,Webull\n")
    upsert_holdings(conn, again)  # same (ticker, broker): updated, not duplicated
    assert conn.execute("SELECT COUNT(*) FROM holdings").fetchone()[0] == 7
    assert conn.execute("SELECT shares FROM holdings WHERE ticker='D05.SI' AND broker='Webull'").fetchone()[0] == 999

    upsert_holdings(conn, again, replace=True)
    assert conn.execute("SELECT COUNT(*) FROM holdings").fetchone()[0] == 1
