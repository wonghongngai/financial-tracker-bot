"""Tests for news parsing, filtering and storage. No network."""

from tracker.db import connect, init_db
from tracker.holdings import Holding, upsert_holdings
from tracker.news import pipeline, sources
from tracker.news.filter import select
from tracker.news.sources import parse_feed

TICKERS = {"O39.SI": ["OCBC"], "U11.SI": ["UOB"], "ES3.SI": ["STI"]}
SECTORS = {"Singapore banks": ["Singapore banks"]}


def item(title, url="https://x/1", summary=""):
    """A minimal fetched article."""
    return {"url": url, "title": title, "source": "BT", "summary": summary, "published": None}


def test_google_publisher_suffix_and_summary_are_dropped():
    """Only the headline's own publisher is stripped, hyphens inside it survive."""
    rss = b"""<rss version="2.0"><channel><item><title>OCBC Q3 - a preview - The Edge</title>
    <link>https://x/1</link><description>&lt;a&gt;dup&lt;/a&gt;</description>
    <source url="https://e">The Edge</source></item></channel></rss>"""
    [a] = parse_feed(rss)
    assert a["title"] == "OCBC Q3 - a preview" and a["summary"] == ""


def test_select_tags_dedupes_and_drops_noise():
    """Whole words only; near-duplicates merge only when they match the same holdings."""
    items = [
        item("OCBC profit rises in third quarter", "https://x/1"),
        item("OCBC profit rises in third quarter.", "https://x/2"),
        item("UOB profit rises in third quarter", "https://x/3"),
        item("Existing homes sales fall", "https://x/4"),
        item("$OCBC Bank (O39.SG)$ to the moon", "https://x/6"),
        item("OCBC bad link", "javascript:alert(1)"),
        item("Singapore banks slide", "https://x/5"),
    ]
    kept = select(items, TICKERS, SECTORS, [])
    assert [(k["tickers"], k["sector"]) for k in kept] == [("O39.SI", ""), ("U11.SI", ""), ("", "Singapore banks")]


def test_update_stores_once_and_recent_orders_company_first(monkeypatch):
    """A second run adds nothing; company news is listed before sector news."""
    conn = connect(":memory:")
    init_db(conn)
    upsert_holdings(conn, [Holding("O39.SI", "OCBC", 1, 1, "SGD", "Webull", "Singapore banks")])
    found = [item("Singapore banks slide", "https://x/1"), item("OCBC raises dividend", "https://x/2")]
    monkeypatch.setattr(pipeline, "fetch_all", lambda queries: (found, []))
    assert pipeline.update(conn) == (2, [])
    assert pipeline.update(conn) == (0, [])
    assert [a["company"] for a in pipeline.recent(conn, "O39.SI", "Singapore banks")] == [1, 0]


def test_google_query_limits_by_age(monkeypatch):
    """A space after "when:" makes Google search for "2d" as a word and return years-old stories."""
    urls = []
    monkeypatch.setattr(sources, "get", lambda url, source="": urls.append(url) or [])
    monkeypatch.setattr(sources.time, "sleep", lambda s: None)
    sources.fetch_all(["Singtel"])
    assert urls[-1].split("q=")[1].split("&")[0] == "Singtel+when%3A2d"
