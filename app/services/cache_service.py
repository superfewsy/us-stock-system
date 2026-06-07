from __future__ import annotations

from datetime import datetime, timedelta
import json
from pathlib import Path

import pandas as pd

from app.config import DATA_CACHE_DIR, FUNDAMENTALS_CACHE_DIR, ensure_runtime_dirs
from app.utils.logger import get_logger


logger = get_logger(__name__)


def price_cache_path(ticker: str) -> Path:
    ensure_runtime_dirs()
    return DATA_CACHE_DIR / f"{ticker.upper()}.csv"


def fundamentals_cache_path(ticker: str) -> Path:
    ensure_runtime_dirs()
    return FUNDAMENTALS_CACHE_DIR / f"{ticker.upper()}.json"


def cache_age(path: Path) -> timedelta | None:
    if not path.exists():
        return None
    return datetime.now() - datetime.fromtimestamp(path.stat().st_mtime)


def is_cache_fresh(path: Path, ttl_hours: float) -> bool:
    age = cache_age(path)
    return age is not None and age <= timedelta(hours=max(ttl_hours, 0.0))


def read_price_cache(ticker: str) -> pd.DataFrame | None:
    path = price_cache_path(ticker)
    if not path.exists():
        return None
    try:
        frame = pd.read_csv(path, encoding="utf-8-sig")
        logger.info("Cache hit: %s", ticker)
        return frame
    except Exception:
        logger.exception("Cache read failed: %s", ticker)
        return None


def write_price_cache(ticker: str, frame: pd.DataFrame) -> None:
    path = price_cache_path(ticker)
    frame.to_csv(path, index=False, encoding="utf-8-sig")


def read_fundamentals_cache(ticker: str) -> dict[str, object] | None:
    path = fundamentals_cache_path(ticker)
    if not path.exists():
        return None
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except Exception:
        logger.exception("Fundamentals cache read failed: %s", ticker)
        return None


def clear_price_cache() -> int:
    ensure_runtime_dirs()
    count = 0
    for path in DATA_CACHE_DIR.glob("*.csv"):
        path.unlink()
        count += 1
    logger.info("Price cache cleared: %s files", count)
    return count

