"""Phase 1 spike: do Singapore business RSS feeds add anything beyond Google News?"""

import time
from google_news import fetch, is_relevant, norm_title, variants
from tickers import TICKERS

import feedparser

FEEDS = {
    "ST business": "https://www.straitstimes.com/news/business/rss.xml",
    "CNA business": "https://www.channelnewsasia.com/api/v1/rss-outbound-feed?_format=xml&category=6936",
    "BT companies-market": "https://www.businesstimes.com.sg/rss/companies-markets",
    "BT banking-finance": "https://www.businesstimes.com.sg/rss/banking-finance",
    "BT reits-property": "https://www.businesstimes.com.sg/rss/reits-property",
}


def fetch_feed(label: str, url: str) -> list[dict]:
    """Fetch one RSS feed as article dicts; raises RuntimeError if it cannot be parsed at all."""
    feed = feedparser.parse(url, agent="Mozilla/5.0")
    if feed.bozo and not feed.entries:
        raise RuntimeError(f"{label}: {feed.bozo_exception}")
    return [
        {
            "title": e.title,
            "link": e.link,
            "published": e.get("published_parsed"),
            "source": label,
            "summary": e.get("summary", ""),
        }
        for e in feed.entries
    ]


if __name__ == "__main__":
    feeds = {}
    for label, url in FEEDS.items():
        try:
            feeds[label] = fetch_feed(label, url)
        except RuntimeError as e:
            print(f"FAILED {e}")

    for t in TICKERS:
        google = {norm_title(a["title"]) for a in fetch(variants(t)["any"])}
        time.sleep(1)
        for label, items in feeds.items():
            rel = [
                i
                for i in items
                if is_relevant(f'{i["title"]} {i["summary"]}', t["aliases"])
            ]
            new = [i for i in rel if norm_title(i["title"]) not in google]
            sec = [
                i
                for i in items
                if is_relevant(f'{i["title"]} {i["summary"]}', t["sector_keywords"])
            ]
            dates = [i["published"] for i in items if i["published"]]
            oldest = time.strftime("%Y-%m-%d", min(dates)) if dates else "n/a"
            print(
                f'{t["ticker"]:8} {label:20} items={len(items):3} relevant={len(rel):3} '
                f"sector={len(sec):3} not_in_google={len(new):3} oldest={oldest}"
            )
