import html
import re
from difflib import SequenceMatcher

Terms = dict[str, list[str]]


def clean(text: str) -> str:
    return " ".join(html.unescape(re.sub(r"<[^>]+>", " ", text)).split())


def mentions(text: str, words: list[str]) -> bool:
    return any(re.search(rf"\b{re.escape(w)}\b", text, re.I) for w in words)


def similar(a: str, b: str) -> bool:
    return SequenceMatcher(None, a.lower(), b.lower()).ratio() > 0.9


def select(items: list[dict], tickers: Terms, sectors: Terms, known: list[dict]) -> list[dict]:
    """
    Keep relevant, new articles, tagged with the tickers and sectors they match.

    `known` holds already stored rows (url, title, tickers, sector).
    """
    seen_urls = {k["url"] for k in known}
    seen = [(k["title"], k["tickers"], k["sector"]) for k in known]
    kept = []
    for item in items:
        url, title = item["url"], clean(item["title"])
        summary = clean(item["summary"])
        text = f"{title} {summary}"
        hit_tickers = ",".join(t for t, words in tickers.items() if mentions(text, words))
        hit_sectors = ",".join(s for s, words in sectors.items() if mentions(text, words))
        if not (hit_sectors or hit_tickers) or not url.startswith(("http://", "https://")):
            continue
        if title.startswith("$"):
            continue
        if url in seen_urls or any(
            t == hit_tickers and s == hit_sectors and similar(title, old) for old, t, s in seen
        ):
            continue
        seen_urls.add(url)
        seen.append((title, hit_tickers, hit_sectors))
        kept.append({**item, "title": title, "summary": summary, "tickers": hit_tickers, "sector": hit_sectors})
    return kept
    