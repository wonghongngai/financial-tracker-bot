"""Morning job: refresh prices and news, write today's brief and send it once."""

import logging
from collections.abc import Callable
from datetime import datetime

from .ai.brief import generate
from .config import TZ
from .news.pipeline import update
from .prices import refresh

logger = logging.getLogger(__name__)


def morning(conn, deliver: Callable[[str], None]) -> int:
    """Return the exit code. `deliver` sends Markdown; on failure it gets a short error instead."""
    date = datetime.now(TZ).date().isoformat()
    if conn.execute(
        "SELECT 1 FROM briefs WHERE date = ? AND sent_ok = 1", (date,)
    ).fetchone():
        logger.warning("brief for %s already sent, nothing to do", date)
        return 0
    try:
        failed = refresh(conn)
        if failed:
            logger.warning("prices failed: %s", ", ".join(failed))
        _, news_failed = update(conn)
        if news_failed:
            logger.warning("news failed: %s", ", ".join(news_failed))
        deliver(generate(conn))
    except Exception as e:
        logger.exception("morning brief failed")
        try:
            deliver(f"Morning brief failed for {date}: {str(e)[:300]}")
        except Exception:
            logger.exception("could not send the error message either")
        return 1
    with conn:
        conn.execute(
            "UPDATE briefs SET sent_ok = 1 WHERE date = ? AND sent_ok = 0", (date,)
        )
    return 0
