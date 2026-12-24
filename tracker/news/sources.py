import logging
import time
from urllib.parse import quote_plus

import feedparser
import requests

log = logging.getLogger(__name__)

GOOGLE = "https://news.google.com/rss/search?q={q}&hl=en-SG&gl=SG&ceid=SG:en"
FEEDS = {
    "Business Times": "https://www.businesstimes.com.sg/rss/companies-markets",
    "Business Times banking": "https://www.businesstimes.com.sg/rss/banking-finance",
}


def parse_feed(content: bytes, source: str = "") -> list[dict]:
    items = []
    for e in feedparser.parse(content).entries:
        publisher = source or e.get("source", {}).get("title", "")
        title = e.get("title", "").removesuffix(f" - {publisher}")
        items.append(
            {
                "url": e.get("link", ""),
                "title": title,
                "source": publisher,
                "summary": e.get("summary", "") if source else "",
                "published": e.get("published_parsed"),
            }
        )
    return items


def get(url: str, source: str = "") -> list[dict]:
    r = requests.get(url, timeout=20, headers={"User-Agent": "Mozilla/5.0"})
    r.raise_for_status()
    return parse_feed(r.content, source)


def fetch_all(queries: list[str], days: int = 2) -> tuple[list[dict], list[str]]:
    jobs = [(name, url, name) for name, url in FEEDS.items()]
    jobs += [(q, GOOGLE.format(q=quote_plus(f"{q} when:{days}d")), "") for q in queries]
    items: list[dict] = []
    failed: list[str] = []
    for label, url, source in jobs:
        try:
            items += get(url, source)
        except requests.RequestException as e:
            log.warning("%s: %s", label, e)
            failed.append(label)
        time.sleep(1)
    return items, failed
