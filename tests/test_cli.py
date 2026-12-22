"""Tests for the command line, run against a temporary database."""

from pathlib import Path

import pytest

from tracker import __main__ as cli
from tracker import prices
from tracker.db import connect

EXAMPLE = str(Path(__file__).parent.parent / "holdings.example.csv")


@pytest.fixture(autouse=True)
def temp_db(monkeypatch, tmp_path):
    """Point the CLI at a throwaway database."""
    monkeypatch.setattr(cli, "connect", lambda: connect(tmp_path / "t.db"))


def test_bad_or_empty_file_never_wipes_holdings(tmp_path, capsys):
    """A rejected import leaves the table alone, even with --replace."""
    assert cli.main(["import", EXAMPLE]) == 0
    for text in ["ticker,name,shares,avg_cost,broker\nD05.SI,DBS,x,1,Webull\n", "ticker,name,shares,avg_cost,broker\n"]:
        bad = tmp_path / "bad.csv"
        bad.write_text(text)
        assert cli.main(["import", str(bad), "--replace"]) == 1
    capsys.readouterr()
    cli.main(["show"])
    assert "D05.SI" in capsys.readouterr().out


def test_prices_then_show(monkeypatch, capsys):
    """Stored closes appear in the table; a failed symbol is reported."""
    monkeypatch.setattr(prices, "fetch_one", lambda s: None if s == "AAPL" else [(s, "2026-12-21", 10.0)])
    cli.main(["import", EXAMPLE])
    assert cli.main(["prices"]) == 1
    cli.main(["show"])
    out = capsys.readouterr()
    assert "Failed: AAPL" in out.err
    assert "Not included (no price or FX): AAPL" in out.out
