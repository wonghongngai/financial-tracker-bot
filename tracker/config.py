"""Paths and timezone shared across the tracker.

TZ is for display and scheduling only; store timestamps in UTC.
"""

from pathlib import Path
from zoneinfo import ZoneInfo

ROOT = Path(__file__).resolve().parent.parent
DATA_DIR = ROOT / "data"
DB_PATH = DATA_DIR / "tracker.db"
TZ = ZoneInfo("Asia/Singapore")