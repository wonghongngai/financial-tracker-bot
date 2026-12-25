"""Paths and timezone shared across the tracker.

TZ is for display and scheduling only; store timestamps in UTC.
"""

import os
from pathlib import Path
from zoneinfo import ZoneInfo

ROOT = Path(__file__).resolve().parent.parent
DATA_DIR = ROOT / "data"
DB_PATH = DATA_DIR / "tracker.db"
TZ = ZoneInfo("Asia/Singapore")


def load_env(path: Path = ROOT / ".env") -> None:
    """Put KEY=value lines from .env into the environment, without overriding what is already set."""
    if not path.exists():
        return
    for line in path.read_text(encoding="utf-8-sig").splitlines():
        key, sep, value = line.partition("=")
        if sep and value.strip() and not key.strip().startswith("#"):
            os.environ.setdefault(key.strip(), value.strip().strip('"'))
