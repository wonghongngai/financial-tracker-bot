"""Step 5: does Finnhub's free company-news cover SGX? Compare against a US control."""

import datetime as dt
import os
from pathlib import Path

import requests

from tickers import TICKERS

URL = "https://finnhub.io/api/v1/company-news"
# control: if AAPL works and the .SI tickers don't, the API is US-only
SYMBOLS = ["AAPL"] + [t["ticker"] for t in TICKERS]


def api_key() -> str:
    """Read the Finnhub key from the environment or the root .env; exit with a message if missing."""
    if key := os.environ.get("FINNHUB_API_KEY"):
        return key
    env = (
        Path(__file__).resolve().parent.parent / ".env"
    )  # project root, avoids a dotenv dependency
    for line in env.read_text().splitlines() if env.exists() else []:
        if line.startswith("FINNHUB_API_KEY="):
            return line.split("=", 1)[1].strip()
    raise SystemExit(
        "Set FINNHUB_API_KEY in the environment or in .env at the project root"
    )


if __name__ == "__main__":
    key = api_key()
    today = dt.date.today()
    for sym in SYMBOLS:
        r = requests.get(
            URL,
            timeout=20,
            params={
                "symbol": sym,
                "from": (today - dt.timedelta(days=7)).isoformat(),
                "to": today.isoformat(),
                "token": key,
            },
        )
        body = r.json() if r.ok else r.text[:80]
        n = len(body) if isinstance(body, list) else "-"
        print(
            f"{sym:8} http={r.status_code} articles={n}" + ("" if r.ok else f"  {body}")
        )
