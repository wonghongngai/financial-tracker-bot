"""Tests for the Telegram bot: formatting, splitting, owner-only access and news lookup. Nothing reaches Telegram."""

import asyncio
from datetime import datetime
from types import SimpleNamespace
from typing import Any, cast

from telegram import Chat, Message, Update
from telegram.ext import CommandHandler

from tracker.bot import _set_menu, build_app, colour_signed, news_text, sgt_date, split, to_html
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
    assert len(handlers) == 7  # five menu commands, /start, and the unknown-command catch-all
    for h in handlers:
        if not isinstance(h, CommandHandler):
            continue  # the catch-all needs a real command entity to match, so it is checked in Telegram
        assert h.filters.check_update(make_update(42))
        assert not h.filters.check_update(make_update(7))


def test_menu_lists_every_command_and_is_sent_to_telegram():
    app = build_app("123456:TESTTOKEN", 42)
    names = [name for name, _ in app.bot_data["menu"]]
    handler_names = [next(iter(h.commands)) for group in app.handlers.values() for h in group if isinstance(h, CommandHandler)]
    assert names == [n for n in handler_names if n != "start"]
    sent = []

    async def set_my_commands(menu):
        sent.append(menu)

    fake = SimpleNamespace(bot=SimpleNamespace(set_my_commands=set_my_commands), bot_data=app.bot_data)
    asyncio.run(_set_menu(cast(Any, fake)))
    assert sent == [app.bot_data["menu"]]


def test_news_shows_singapore_date_and_linked_escaped_title():
    conn = connect(":memory:")
    init_db(conn)
    upsert_holdings(conn, [Holding("D05.SI", "DBS Group", 10, 20, "SGD", "Webull", "Singapore banks")])
    conn.execute(
        "INSERT INTO news (url, title, source, published_at, tickers, sector, summary, fetched_at) "
        "VALUES (?, ?, ?, ?, ?, ?, ?, ?)",
        ("https://x.test/a?b=1&c=2", "DBS & OCBC <b>", "Biz Times", "2026-12-25T16:30:00Z",
         "D05.SI", "Singapore banks", "s", "2026-12-25T16:30:00Z"),
    )
    assert sgt_date("2026-12-25T16:30:00Z") == "26 Dec"  # 00:30 next day in Singapore
    text = news_text(conn, "D05.SI")
    assert '<a href="https://x.test/a?b=1&amp;c=2">DBS &amp; OCBC &lt;b&gt;</a>' in text
    assert "26 Dec" in text and "(Biz Times)" in text


def test_news_lists_a_ticker_once_even_with_two_brokers():
    conn = connect(":memory:")
    init_db(conn)
    upsert_holdings(conn, [
        Holding("D05.SI", "DBS Group", 10, 20, "SGD", "Webull", "Singapore banks"),
        Holding("D05.SI", "DBS Group", 5, 21, "SGD", "POEMS", "Singapore banks"),
    ])
    text = news_text(conn, "d05.si")
    assert text.count("<b>D05.SI</b> DBS Group") == 1
    assert news_text(conn, "nope") == "NOPE is not in your holdings."
