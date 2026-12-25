"""Tests for the Telegram bot: formatting, splitting, owner-only access and news lookup. Nothing reaches Telegram."""

from datetime import datetime

from telegram import Chat, Message, Update

from tracker.bot import build_app, colour_signed, news_text, split, to_html
from tracker.db import connect, init_db
from tracker.holdings import Holding, upsert_holdings


def test_to_html_converts_brief_markdown():
    md = "**DBS** Bank (+1.2%)\nWhat happened: Dividend up [1](https://x.test/a?b=1&c=2)\n_Not advice._"
    out = to_html(md)
    assert "<b>DBS</b> Bank (🟢+1.2%)" in out
    assert '<a href="https://x.test/a?b=1&amp;c=2">1</a>' in out
    assert "<i>Not advice.</i>" in out


def test_to_html_escapes_text():
    assert to_html("Q&A <script>") == "Q&amp;A &lt;script&gt;"


def test_colour_signed_marks_gains_and_losses_only():
    assert colour_signed("day +170 and -1.2%, on 2026-12-25") == "day 🟢+170 and 🔴-1.2%, on 2026-12-25"


def test_short_text_is_one_chunk():
    assert split("hello\nworld") == ["hello\nworld"]


def test_long_text_splits_on_lines_under_limit():
    text = "\n".join(f"line {i} " + "x" * 50 for i in range(300))
    chunks = split(text)
    assert len(chunks) > 1
    assert all(len(c) <= 4096 for c in chunks)
    assert "\n".join(chunks) == text


def make_update(chat_id: int) -> Update:
    msg = Message(1, datetime.now(), Chat(chat_id, "private"), text="/brief")
    return Update(1, message=msg)


def test_only_owner_passes_every_command():
    app = build_app("123456:TESTTOKEN", 42)
    handlers = [h for group in app.handlers.values() for h in group]
    assert len(handlers) == 4
    for h in handlers:
        assert h.filters.check_update(make_update(42))
        assert not h.filters.check_update(make_update(7))


def test_news_lists_a_ticker_once_even_with_two_brokers():
    conn = connect(":memory:")
    init_db(conn)
    upsert_holdings(conn, [
        Holding("D05.SI", "DBS Group", 10, 20, "SGD", "Webull", "Singapore banks"),
        Holding("D05.SI", "DBS Group", 5, 21, "SGD", "POEMS", "Singapore banks"),
    ])
    text = news_text(conn, "d05.si")
    assert text.count("D05.SI DBS Group") == 1
    assert news_text(conn, "nope") == "NOPE is not in your holdings."
