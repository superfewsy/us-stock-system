from __future__ import annotations

from datetime import datetime

import pandas as pd

from app.config import ETF_POOL, WATCHLIST_FILE
from app.utils.csv_utils import read_csv_compatible, write_csv_compatible
from app.utils.validators import validate_ticker


WATCHLIST_COLUMNS = ["symbol", "name", "asset_type", "sector", "industry", "added_at", "status", "note"]


def load_watchlist() -> pd.DataFrame:
    return read_csv_compatible(WATCHLIST_FILE, WATCHLIST_COLUMNS)


def add_to_watchlist(ticker: str, note: str = "") -> tuple[bool, str]:
    valid, ticker, message = validate_ticker(ticker)
    if not valid:
        return False, message
    frame = load_watchlist()
    if ticker in set(frame["symbol"].astype(str)):
        return False, f"{ticker} 已在自选池。"
    row = {
        "symbol": ticker,
        "name": "",
        "asset_type": "ETF" if ticker in ETF_POOL else "STOCK",
        "sector": "",
        "industry": "",
        "added_at": datetime.now().strftime("%Y-%m-%d %H:%M:%S"),
        "status": "active",
        "note": note,
    }
    write_csv_compatible(pd.concat([frame, pd.DataFrame([row])], ignore_index=True), WATCHLIST_FILE, columns=WATCHLIST_COLUMNS)
    return True, f"{ticker} 已加入自选池。"

