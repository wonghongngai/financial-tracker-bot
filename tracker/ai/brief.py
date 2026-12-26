import json
import os
from datetime import datetime
from typing import Literal

import anthropic
from pydantic import BaseModel

from ..config import TZ
from ..holdings import load_holdings
from ..news.pipeline import cutoff, recent
from ..portfolio import Position, build_positions, totals
from ..prices import latest_closes
from .prompts import SYSTEM

DEFAULT_MODEL = "claude-opus-5-6"
FOOTER = "_This is an AI's opinion for personal use, not licensed financial advice._"

News = dict[str, dict[int, dict]]  # ticker -> article id -> article


class View(BaseModel):
    # Model's view one holding
    ticker: str
    what_happened: str
    why_it_matters: str
    stance: Literal["positive", "negative", "neutral"]
    confidence: Literal["low", "medium", "high"]
    reasoning: str
    would_change_if: str
    source_ids: list[int]


class Brief(BaseModel):
    views: list[View]


Grounded = dict[str, tuple[View, list[str]]]  # ticker -> (view, source URLs)


def gather_news(conn, positions: list[Position]) -> News:
    """Recent articles per holding, numbered so the model cites ids instead of typing URLs."""
    news: News = {}
    next_id = 1
    for p in positions:
        articles = recent(conn, p.ticker, p.sector, days=2, limit=8)
        if articles:
            news[p.ticker] = dict(enumerate(articles, next_id))
            next_id += len(articles)
    return news


def day_pct(ticker: str, closes: dict) -> float | None:
    last, prev = closes.get(ticker, (None, None))
    return None if not prev else (last / prev - 1) * 100


def build_prompts(positions: list[Position], news: News, closes: dict) -> str:
    holdings = []
    for p in positions:
        if p.ticker not in news:
            continue
        pct = day_pct(p.ticker, closes)
        holdings.append(
            {
                "ticker": p.ticker,
                "name": p.name,
                "sector": p.sector,
                "day_change_pct": None if pct is None else round(pct, 2),
                "articles": [
                    {
                        "id": i,
                        "about": "company" if a["company"] else "sector",
                        "title": a["title"],
                        "summary": a["summary"][:300],
                        "source": a["source"],
                        "published_utc": a["published_at"],
                    }
                    for i, a in news[p.ticker].items()
                ],
            }
        )
    return json.dumps({"holdings": holdings}, ensure_ascii=False)


def ask(prompt: str, client: anthropic.Anthropic | None = None) -> Brief:
    client = client or anthropic.Anthropic()
    response = client.beta.messages.parse(
        model=os.environ.get("ANTHROPIC_MODEL") or DEFAULT_MODEL,
        max_tokens=16000,
        system=SYSTEM,
        messages=[{"role": "user", "content": prompt}],
        output_config={"effort": "medium"},
        output_format=Brief,
        # if a safety check declines the request, the API retries it on another model
        betas=["server-side-fallback-2026-07-01"],
        fallbacks="default",
    )
    if response.stop_reason != "end_turn" or response.parsed_output is None:
        raise RuntimeError(f"no usable reply: {response.stop_reason}")
    return response.parsed_output


def ground(brief: Brief, news: News) -> Grounded:
    """Drop views about unknown holdings or citing no article that was actually supplied."""
    out: Grounded = {}
    for view in brief.views:
        articles = news.get(view.ticker, {})
        urls = [articles[i]["url"] for i in view.source_ids if i in articles]
        if urls and view.ticker not in out:
            out[view.ticker] = (view, urls)
    return out


def render(
    date: str, positions: list[Position], news: News, views: Grounded, closes: dict
) -> str:
    """Renders a markdown file for terminal, Telegram and dashboard"""
    total = totals(positions)
    value, change = total["value_sgd"], total["day_change_sgd"]
    pct = f" ({change / (value - change):+.2%})" if value != change else ""
    lines = [
        f"**Portfolio brief {date}**",
        f"Value S${value:,.0f} | day {change:+,.0f}{pct}",
    ]
    if total["missing"]:
        lines.append(f"Not priced: {', '.join(total['missing'])}")

    quiet = []
    for p in positions:
        move = day_pct(p.ticker, closes)
        head = f"**{p.ticker}** {p.name}" + ("" if move is None else f" ({move:+.1f}%)")
        if p.ticker in views:
            v, urls = views[p.ticker]
            links = " ".join(f"[{n}]({url})" for n, url in enumerate(urls, 1))
            lines += [
                "",
                head,
                f"What happened: {v.what_happened} {links}",
                f"Why it matters: {v.why_it_matters}",
                f"My view: {v.stance}, {v.confidence} confidence. {v.reasoning}",
                f"Would change if: {v.would_change_if}",
            ]
        else:
            quiet.append(
                f"{p.ticker}: "
                + (
                    "nothing usable in today's articles"
                    if p.ticker in news
                    else "no new news"
                )
            )
    return "\n".join([*lines, "", *quiet, "", FOOTER])


def save(conn, date: str, content: str, views: Grounded) -> None:
    """Store the brief and views. Re-running a day replaces the unsent brief and that day's views."""
    with conn:
        conn.execute("DELETE FROM briefs WHERE date = ? AND sent_ok = 0", (date,))
        conn.execute("DELETE FROM views WHERE date = ?", (date,))
        conn.execute(
            "INSERT INTO briefs (date, created_at, content_md) VALUES (?, ?, ?)",
            (date, cutoff(0), content),
        )
        conn.executemany(
            """INSERT INTO views (date, ticker, stance, confidence, reasoning, would_change_if, source_urls)
               VALUES (?, ?, ?, ?, ?, ?, ?)""",
            [
                (
                    date,
                    t,
                    v.stance,
                    v.confidence,
                    v.reasoning,
                    v.would_change_if,
                    json.dumps(urls),
                )
                for t, (v, urls) in views.items()
            ],
        )


def view_history(conn) -> list:
    """Every stored view, newest first. `base_close` is the last close before the view's date."""
    return conn.execute("""SELECT v.*, (SELECT close FROM prices p
                        WHERE p.ticker = v.ticker AND p.date < v.date
                        ORDER BY p.date DESC LIMIT 1) AS base_close
           FROM views v ORDER BY v.date DESC, v.ticker""").fetchall()


def generate(conn, client: anthropic.Anthropic | None = None) -> str:
    """Make today's brief from stored prices and news, save it and return the Markdown."""
    holdings = load_holdings(conn)
    if not holdings:
        raise RuntimeError("no holdings: import a CSV first")
    closes = latest_closes(conn)
    positions = build_positions(holdings, closes)
    news = gather_news(conn, positions)
    views = (
        ground(ask(build_prompts(positions, news, closes), client), news)
        if news
        else {}
    )
    date = datetime.now(TZ).date().isoformat()
    content = render(date, positions, news, views, closes)
    save(conn, date, content, views)
    return content
