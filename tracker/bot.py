"""Telegram bot: owner-only commands, and sending the brief as Telegram HTML."""

import asyncio
import html
import logging
import os
import re
import sys
from contextlib import closing
from datetime import UTC, datetime

from telegram import Bot, LinkPreviewOptions, Update
from telegram.constants import ParseMode
from telegram.error import InvalidToken
from telegram.ext import (
    Application,
    CommandHandler,
    ContextTypes,
    MessageHandler,
    filters,
)

from .config import TZ, load_env
from .db import connect, init_db
from .holdings import load_holdings
from .news.pipeline import STAMP, recent
from .portfolio import build_positions, totals, weights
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
    share = weights(positions)
    lines = [
        f"Value S${t['value_sgd']:,.0f} | P&L {t['pnl_sgd']:+,.0f} | day {t['day_change_sgd']:+,.0f}"
    ]
    # Largest holding first; unpriced ones last
    for p in sorted(positions, key=lambda p: -(p.value_sgd or 0)):
        lines.append(f"{p.ticker} {p.name}")
        if p.value_sgd is None:
            lines.append("  no price")
            continue
        pct = "" if p.pnl_pct is None else f" ({p.pnl_pct:+.1%})"
        lines.append(
            f"  S${p.value_sgd:,.0f} ({share[p.ticker]:.1%}), P&L {p.pnl_sgd:+,.0f}{pct}"
        )
    return "\n".join(lines)


def latest_brief(conn) -> str:
    row = conn.execute(
        "SELECT content_md FROM briefs ORDER BY id DESC LIMIT 1"
    ).fetchone()
    return row["content_md"] if row else "No brief yet"


def sgt_date(stamp: str) -> str:
    """Stored UTC timestamp to a short date in Singapore time, e.g. '26 Dec'."""
    utc = datetime.strptime(stamp, STAMP).replace(tzinfo=UTC)
    return utc.astimezone(TZ).strftime("%d %b")


def news_text(conn, query: str) -> str:
    """HTML: one line per article, the title linked to its page."""
    query = query.strip().upper()
    if not query:
        return "Usage: /news &lt;ticker or name&gt;"
    by_ticker = {h.ticker: h for h in load_holdings(conn)}
    matches = [
        h
        for h in by_ticker.values()
        if query == h.ticker.upper() or query in h.name.upper()
    ]
    if not matches:
        return f"{html.escape(query)} is not in your holdings."
    out = []
    for h in matches:
        out.append(f"<b>{h.ticker}</b> {html.escape(h.name)}")
        articles = recent(conn, h.ticker, h.sector, limit=5)
        out += [
            f"  {sgt_date(a['published_at'])} "
            f"<a href=\"{html.escape(a['url'])}\">{html.escape(a['title'])}</a> "
            f"({html.escape(a['source'])})"
            for a in articles
        ]
        if not articles:
            out.append("  no stored news")
    return "\n".join(out)


def refresh_text(conn) -> str:
    failed = refresh(conn)
    when = datetime.now(TZ).strftime("%H:%M SGT")
    if failed:
        return f"Failed: {', '.join(failed)} (checked {when})"
    return f"Prices updated at {when}."


async def unknown_cmd(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    await _send(update, "Unknown command. Try /help.")


async def _send(update: Update, text: str, parse_mode: str | None = None) -> None:
    assert (
        update.effective_message
    )  # the owner filter only passes updates with a message
    for chunk in split(text):
        await update.effective_message.reply_text(
            chunk, parse_mode=parse_mode, link_preview_options=NO_PREVIEW
        )


async def portfolio_cmd(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    text = await asyncio.to_thread(
        _db, portfolio_text
    )  # shortcut: a <pre> block split across messages would break; holdings fit in one
    await _send(
        update, f"<pre>{colour_signed(html.escape(text))}</pre>", ParseMode.HTML
    )


async def brief_cmd(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    md = await asyncio.to_thread(_db, latest_brief)
    await _send(update, to_html(md), ParseMode.HTML)


async def news_cmd(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    text = await asyncio.to_thread(_db, news_text, " ".join(context.args or []))
    await _send(update, text, ParseMode.HTML)


async def refresh_cmd(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    # Price fetches can take several seconds, so show progress and then replace it with the result.
    assert update.effective_message
    progress = await update.effective_message.reply_text("Fetching prices…")
    await progress.edit_text(await asyncio.to_thread(_db, refresh_text))


async def help_cmd(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    """Replies to /help and /start with the command list."""
    lines = ["Private portfolio bot. Commands:"]
    lines += [f"/{name} - {text}" for name, text in context.bot_data["menu"]]
    await _send(update, "\n".join(lines))


async def _on_error(update: object, context: ContextTypes.DEFAULT_TYPE) -> None:
    """
    Keeps token out of error logs
    """
    token = os.environ["TELEGRAM_BOT_TOKEN"]
    logger.error("handler failed: %s", str(context.error).replace(token, "<token>"))


def build_app(token: str, owner: int) -> Application:
    app = Application.builder().token(token).post_init(_set_menu).build()
    only_owner = filters.Chat(chat_id=owner)
    commands = {
        "portfolio": (portfolio_cmd, "Value, P&L and day change"),
        "brief": (brief_cmd, "Latest AI brief"),
        "news": (news_cmd, "News for a ticker or name, e.g. /news D05.SI"),
        "refresh": (refresh_cmd, "Re-fetch prices"),
        "help": (help_cmd, "List these commands"),
    }
    for name, (handler, _) in commands.items():
        app.add_handler(CommandHandler(name, handler, filters=only_owner))
    app.add_handler(
        CommandHandler("start", help_cmd, filters=only_owner)
    )  # not in the menu
    # Registered after the commands, so it only catches what they do not match
    app.add_handler(MessageHandler(filters.COMMAND & only_owner, unknown_cmd))
    app.bot_data["menu"] = [(name, text) for name, (_, text) in commands.items()]
    app.add_error_handler(_on_error)
    return app


async def _set_menu(app: Application) -> None:
    """Make Telegram show these commands when the owner types /."""
    await app.bot.set_my_commands(app.bot_data["menu"])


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
        raise RuntimeError(
            "Telegram rejected TELEGRAM_BOT_TOKEN. Check .env."
        ) from None
