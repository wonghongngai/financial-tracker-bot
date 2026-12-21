"""Phase 1 spike: Google News RSS coverage per ticker, across several query shapes."""

import re
import time
from urllib.parse import quote_plus

import feedparser

from tickers import TICKERS

BASE = "https://news.google.com/rss/search?q={q}&hl=en-SG&gl=SG&ceid=SG:en"


def fetch(query: str) -> list[dict]:
    """Run one Google News RSS query (last 7 days) and return normalised article dicts."""
    feed = feedparser.parse(BASE.format(q=quote_plus(f"{query} when:7d")))
    return [
        {
            "title": e.title,
            "link": e.link,
            "published": e.get("published_parsed"),
            "source": e.get("source", {}).get("title", ""),
            "query": query,
        }
        for e in feed.entries
    ]


def norm_title(title: str) -> str:
    """Lowercase and strip the trailing ' - Publisher' so reposts dedupe."""
    return re.sub(r"\s+-\s+[^-]+$", "", title).lower().strip()


def is_relevant(title: str, aliases: list[str]) -> bool:
    """True if any alias appears as a whole word in the text."""
    # word boundaries so "STI" doesn't match "existing"
    return any(re.search(rf"\b{re.escape(a)}\b", title, re.I) for a in aliases)


def variants(t: dict) -> dict[str, str]:
    """Build the four query shapes to compare: full name, short alias, OR of aliases, sector."""
    q = lambda a: f'"{a}"'
    return {
        "name": q(t["name"]),
        "short": q(t["aliases"][0]),
        "any": " OR ".join(q(a) for a in t["aliases"]),
        "sector": t["sector"],
    }


if __name__ == "__main__":
    for t in TICKERS:
        for label, query in variants(t).items():
            arts = fetch(query)
            time.sleep(1)
            unique = {norm_title(a["title"]) for a in arts}
            relevant = {n for n in unique if is_relevant(n, t["aliases"])}
            print(
                f'{t["ticker"]:8} {label:6} raw={len(arts):3} unique={len(unique):3} relevant={len(relevant):3}'
            )
