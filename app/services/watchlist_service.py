from __future__ import annotations

from datetime import datetime

import pandas as pd

from app.config import ETF_POOL, WATCHLIST_FILE
from app.utils.csv_utils import read_csv_compatible, write_csv_compatible
from app.utils.validators import normalize_ticker, validate_ticker


WATCHLIST_COLUMNS = ["symbol", "name", "asset_type", "sector", "industry", "added_at", "status", "note"]


def load_watchlist() -> pd.DataFrame:
    frame = read_csv_compatible(WATCHLIST_FILE, WATCHLIST_COLUMNS)
    if frame.empty:
        return frame
    output = frame.copy()
    output["symbol"] = output["symbol"].map(normalize_ticker)
    output["asset_type"] = output["asset_type"].fillna("").astype(str).str.upper()
    output["asset_type"] = output.apply(
        lambda row: row["asset_type"] if row["asset_type"] in {"ETF", "STOCK"} else (
            "ETF" if row["symbol"] in ETF_POOL else "STOCK"
        ),
        axis=1,
    )
    output["status"] = output["status"].fillna("active").astype(str).str.lower().str.strip()
    return output[WATCHLIST_COLUMNS]


def load_active_watchlist() -> pd.DataFrame:
    """Return valid active symbols without changing the fixed default pool."""

    frame = load_watchlist()
    if frame.empty:
        return frame
    active = frame[~frame["status"].isin({"inactive", "disabled", "deleted"})].copy()
    valid_mask = active["symbol"].map(lambda ticker: validate_ticker(ticker)[0])
    return active.loc[valid_mask].drop_duplicates("symbol", keep="last").reset_index(drop=True)


def add_to_watchlist(ticker: str, note: str = "", asset_type: str | None = None) -> tuple[bool, str]:
    valid, ticker, message = validate_ticker(ticker)
    if not valid:
        return False, message
    frame = load_watchlist()
    normalized_asset_type = str(asset_type or "").upper().strip()
    if normalized_asset_type not in {"ETF", "STOCK"}:
        normalized_asset_type = "ETF" if ticker in ETF_POOL else "STOCK"
    matched = frame["symbol"].astype(str) == ticker
    if matched.any():
        active = ~frame.loc[matched, "status"].isin({"inactive", "disabled", "deleted"})
        if active.any():
            return False, f"{ticker} 已在自选池。"
        index = frame.index[matched][-1]
        frame.at[index, "status"] = "active"
        frame.at[index, "asset_type"] = normalized_asset_type
        frame.at[index, "note"] = note
        write_csv_compatible(frame, WATCHLIST_FILE, columns=WATCHLIST_COLUMNS)
        return True, f"{ticker} 已重新启用，下次计算新信号时会进入信号表。"
    row = {
        "symbol": ticker,
        "name": "",
        "asset_type": normalized_asset_type,
        "sector": "",
        "industry": "",
        "added_at": datetime.now().strftime("%Y-%m-%d %H:%M:%S"),
        "status": "active",
        "note": note,
    }
    write_csv_compatible(pd.concat([frame, pd.DataFrame([row])], ignore_index=True), WATCHLIST_FILE, columns=WATCHLIST_COLUMNS)
    return True, f"{ticker} 已加入自选池，下次计算新信号时会进入信号表。"
