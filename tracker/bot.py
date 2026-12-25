"""Telegram bot: owner-only commands, and sending the brief as Telegram HTML."""

import asyncio
import html
import logging
import os
import re
import sys
from contextlib import closing

from telegram import Bot, LinkPreviewOptions, Update
from telegram.constants import ParseMode
from telegram.error import InvalidToken
from telegram.ext import Application, CommandHandler, ContextTypes, filters

from .config import load_env
from .db import connect, init_db
from .holdings import load_holdings
from .news.pipeline import recent
from .portfolio import build_positions, totals
from .prices import latest_closes, refresh

LIMIT = 4096
NO_PREVIEW = LinkPreviewOptions(is_disabled=True)

logger = logging.getLogger(__name__)


def settings() -> tuple[str, int]:
    token = os.environ.get("TELEGRAM_BOT_TOKEN")
    owner = os.environ.get("TELEGRAM_OWNER_CHAT_ID")
    if not token or not owner:
        raise RuntimeError("Set TELEGRAM_BOT_TOKEN and TELEGRAM_OWNER_CHAT_ID in .env")
    return token, int(owner)


STANCE = {"positive": "🟢", "negative": "🔴", "neutral": "⚪"}
LABELS = ("What happened", "Why it matters", "My view", "Would change if")


def to_html(md: str) -> str:
    """Convert the Markdown that render() makes into Telegram HTML."""
    text = html.escape(md)  # escapes quotes too, so a URL is safe inside href
    text = re.sub(r"\*\*(.+?)\*\*", r"<b>\1</b>", text)
    text = re.sub(r"\[(\d+)\]\((\S+)\)", r'<a href="\2">\1</a>', text)
    text = re.sub(r"^_(.+)_$", r"<i>\1</i>", text, flags=re.M)
    text = re.sub(rf"^({'|'.join(LABELS)}):", r"<b>\1</b>:", text, flags=re.M)
    text = re.sub(
        r"^<b>My view</b>: (positive|negative|neutral)",
        lambda m: f"{STANCE[m[1]]} <b>My view</b>: {m[1]}",
        text,
        flags=re.M,
    )
    return colour_signed(text)


def colour_signed(text: str) -> str:
    """Put 🟢 before a positive number and 🔴 before a negative one: Telegram cannot colour text.

    Requires the sign to start a word, so dates like 2026-12-25 are left alone.
    """
    text = re.sub(r"(?<![\w.])\+(\d)", r"🟢+\1", text)
    return re.sub(r"(?<![\w.])-(\d)", r"🔴-\1", text)


def split(text: str, limit: int = LIMIT) -> list[str]:
    """Pack whole lines into chunks of at most `limit` characters.

    shortcut: a single line over the limit is sent whole and Telegram rejects it; brief lines are short, upgrade if that ever happens.
    """
    lines = text.split("\n")
    chunks = [lines[0]]
    for line in lines[1:]:
        if len(chunks[-1]) + 1 + len(line) <= limit:
            chunks[-1] += "\n" + line
        else:
            chunks.append(line)
    return chunks


def _db(fn, *args) -> str:
    """Run a text builder on its own connection, since sqlite connections cannot cross threads."""
    with closing(connect()) as conn:
        return fn(conn, *args)


def portfolio_text(conn) -> str:
    positions = build_positions(load_holdings(conn), latest_closes(conn))
    if not positions:
        return "No holdings. Import a CSV first."
    t = totals(positions)
    lines = [
        f"Value S${t['value_sgd']:,.0f} | P&L {t['pnl_sgd']:+,.0f} | day {t['day_change_sgd']:+,.0f}"
    ]
    for p in positions:
        if p.value_sgd is None:
            lines.append(f"{p.ticker}: no price")
            continue
        pct = "" if p.pnl_pct is None else f" ({p.pnl_pct:+.1%})"
        lines.append(f"{p.ticker}: S${p.value_sgd:,.0f}, P&L {p.pnl_sgd:+,.0f}{pct}")
    return "\n".join(lines)


def latest_brief(conn) -> str:
    row = conn.execute(
        "SELECT content_md FROM briefs ORDER BY id DESC LIMIT 1"
    ).fetchone()
    return row["content_md"] if row else "No brief yet"


def news_text(conn, query: str) -> str:
    query = query.strip().upper()
    if not query:
        return "Usage: /news <ticker or name>"
    by_ticker = {h.ticker: h for h in load_holdings(conn)}
    matches = [
        h
        for h in by_ticker.values()
        if query == h.ticker.upper() or query in h.name.upper()
    ]
    if not matches:
        return f"{query} is not in your holdings."
    out = []
    for h in matches:
        out.append(f"{h.ticker} {h.name}")
        articles = recent(conn, h.ticker, h.sector, limit=5)
        out += [
            f"  {a['published_at'][:10]} {a['title']} ({a['source']})\n  {a['url']}"
            for a in articles
        ]
        if not articles:
            out.append("  no stored news")
    return "\n".join(out)


def refresh_text(conn) -> str:
    failed = refresh(conn)
    return f"Failed: {', '.join(failed)}" if failed else "Prices updated."


async def _send(update: Update, text: str, parse_mode: str | None = None) -> None:
    for chunk in split(text):
        await update.effective_message.reply_text(
            chunk, parse_mode=parse_mode, link_preview_options=NO_PREVIEW
        )


async def portfolio_cmd(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    text = await asyncio.to_thread(_db, portfolio_text)  # shortcut: a <pre> block split across messages would break; holdings fit in one
    await _send(update, f"<pre>{colour_signed(html.escape(text))}</pre>", ParseMode.HTML)


async def brief_cmd(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    md = await asyncio.to_thread(_db, latest_brief)
    await _send(update, to_html(md), ParseMode.HTML)


async def news_cmd(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    await _send(update, await asyncio.to_thread(_db, news_text, " ".join(context.args)))


async def refresh_cmd(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    await _send(update, await asyncio.to_thread(_db, refresh_text))


async def _on_error(update: object, context: ContextTypes.DEFAULT_TYPE) -> None:
    """
    Keeps token out of error logs
    """
    token = os.environ["TELEGRAM_BOT_TOKEN"]
    logger.error("handler failed: %s", str(context.error).replace(token, "<token>"))


def build_app(token: str, owner: int) -> Application:
    app = Application.builder().token(token).build()
    only_owner = filters.Chat(chat_id=owner)
    commands = {
        "portfolio": portfolio_cmd,
        "brief": brief_cmd,
        "news": news_cmd,
        "refresh": refresh_cmd,
    }
    for name, handler in commands.items():
        app.add_handler(CommandHandler(name, handler, filters=only_owner))
    app.add_error_handler(_on_error)
    return app


def run_bot() -> int:
    load_env()
    try:
        token, owner = settings()
    except RuntimeError as e:
        print(e, file=sys.stderr)
        return 1
    # httpx logs every request URL at INFO, and the URL contains the bot token.
    logging.getLogger("httpx").setLevel(logging.WARNING)
    try:
        asyncio.run(_check_token(token))
    except InvalidToken:
        print("Telegram rejected TELEGRAM_BOT_TOKEN. Check .env.", file=sys.stderr)
        return 1
    with closing(connect()) as conn:
        init_db(conn)
    build_app(token, owner).run_polling()
    return 0


async def _check_token(token: str) -> None:
    # starting a Bot calls getMe, which fails on a bad token
    async with Bot(token):
        pass


async def _send_all(token: str, owner: int, md: str) -> None:
    async with Bot(token) as bot:
        for chunk in split(to_html(md)):
            await bot.send_message(
                owner, chunk, parse_mode=ParseMode.HTML, link_preview_options=NO_PREVIEW
            )
            
            
def send_brief(md: str) -> None:
    """Send Markdown to the owner from outside the bot (the morning job). Blocks until sent."""
    token, owner = settings()
    try: 
        asyncio.run(_send_all(token, owner, md))
    except InvalidToken:
        raise RuntimeError("Telegram rejected TELEGRAM_BOT_TOKEN. Check .env.") from None