"""Tests for the AI brief. The API is faked at the HTTP layer, so nothing is sent or billed."""

import json

import anthropic
import httpx2

from tracker.ai import brief
from tracker.config import load_env
from tracker.db import connect, init_db
from tracker.holdings import Holding, upsert_holdings
from tracker.news.pipeline import cutoff
from tracker.prices import save_prices


def view(ticker, ids):
    """A model view citing the given article ids."""
    return {
        "ticker": ticker, "what_happened": "Dividend raised.", "why_it_matters": "Income.",
        "stance": "positive", "confidence": "low", "reasoning": "Headline only.",
        "would_change_if": "It is cut.", "source_ids": ids,
    }


def fake_client(views, sent):
    """A real SDK client whose HTTP requests are answered locally and recorded in `sent`."""

    def handler(request):
        sent.append({**json.loads(request.content), "beta": request.headers["anthropic-beta"]})
        return httpx2.Response(200, json={
            "id": "msg_1", "type": "message", "role": "assistant", "model": "claude-opus-5-6",
            "content": [{"type": "text", "text": json.dumps({"views": views})}],
            "stop_reason": "end_turn", "stop_sequence": None,
            "usage": {"input_tokens": 1, "output_tokens": 1},
        })

    return anthropic.Anthropic(api_key="test", http_client=anthropic.DefaultHttpxClient(transport=httpx2.MockTransport(handler)))


def filled_db(with_news=True):
    """Two holdings, prices, and one article about the first."""
    conn = connect(":memory:")
    init_db(conn)
    upsert_holdings(conn, [
        Holding("O39.SI", "OCBC", 1234, 9.87, "SGD", "Webull", ""),
        Holding("Z74.SI", "Singtel", 10, 2, "SGD", "Webull", ""),
    ])
    save_prices(conn, [("O39.SI", "2026-01-01", 10.0), ("O39.SI", "2026-01-02", 11.0)])
    if with_news:
        conn.execute(
            "INSERT INTO news (url, title, source, published_at, tickers, sector, summary, fetched_at)"
            " VALUES ('https://x/1', 'OCBC raises dividend', 'BT', ?, 'O39.SI', '', '', ?)",
            (cutoff(0), cutoff(0)),
        )
    return conn


def test_brief_links_real_sources_and_stores_views():
    """Cited ids become stored URLs; holding sizes are not sent; a rerun replaces the day."""
    conn, sent = filled_db(), []
    client = fake_client([view("O39.SI", [1, 99])], sent)
    brief.generate(conn, client)
    text = brief.generate(conn, client)
    request = sent[0]
    assert request["output_config"]["effort"] == "medium" and request["output_config"]["format"]["type"] == "json_schema"
    assert request["fallbacks"] == "default" and "server-side-fallback-2026-07-01" in request["beta"]
    assert "[1](https://x/1)" in text and "Z74.SI: no new news" in text and "(+10.0%)" in text
    assert "1234" not in sent[0]["messages"][0]["content"] and "9.87" not in sent[0]["messages"][0]["content"]
    assert conn.execute("SELECT COUNT(*) FROM briefs").fetchone()[0] == 1
    assert [tuple(r) for r in conn.execute("SELECT ticker, source_urls FROM views")] == [("O39.SI", '["https://x/1"]')]


def test_views_without_a_supplied_source_are_dropped():
    """Invented ids and unknown tickers never reach the brief."""
    conn = filled_db()
    text = brief.generate(conn, fake_client([view("O39.SI", [42]), view("FAKE", [1])], []))
    assert "My view" not in text and "FAKE" not in text and "nothing usable" in text


def test_no_news_means_no_api_call():
    """With nothing to summarise, nothing is sent."""
    sent = []
    assert "no new news" in brief.generate(filled_db(with_news=False), fake_client([], sent))
    assert sent == []


def test_load_env_never_overrides(tmp_path, monkeypatch):
    """Existing variables win; comments and empty values are ignored."""
    import os

    env = tmp_path / ".env"
    env.write_text("# c=1\nTEST_A=file\nTEST_B=file\nTEST_C=\n")
    monkeypatch.setenv("TEST_A", "shell")
    monkeypatch.delenv("TEST_B", raising=False)
    load_env(env)
    assert os.environ["TEST_A"] == "shell" and os.environ["TEST_B"] == "file" and "TEST_C" not in os.environ
    monkeypatch.delenv("TEST_B")
