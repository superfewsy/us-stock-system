from __future__ import annotations

from datetime import datetime
from typing import Callable

import pandas as pd

from app.config import (
    CUSTOM_ANALYSIS_FILE,
    DATA_SOURCE_FILE,
    ETF_POOL,
    ETF_SIGNAL_FILE,
    FORMAL_SYMBOLS,
    PORTFOLIO_ACTION_FILE,
    SEARCH_HISTORY_FILE,
    STOCK_SIGNAL_FILE,
)
from app.services.market_data import MarketDataConfig, fetch_many, fetch_market_data
from app.services.cache_service import read_fundamentals_cache
from app.services.portfolio_service import (
    enrich_signal_rows_with_positions,
    load_positions,
    save_positions,
    update_positions_with_signals,
)
from app.services.signal_engine import SIGNAL_COLUMNS, analyze_market_result, data_error_signal, rank_signals
from app.services.watchlist_service import load_active_watchlist
from app.utils.csv_utils import read_csv_compatible, write_csv_compatible
from app.utils.logger import get_logger
from app.utils.validators import validate_ticker


logger = get_logger(__name__)


def build_signal_universe() -> tuple[list[str], set[str]]:
    """Combine the fixed default pool with the user's active watchlist."""

    watchlist = load_active_watchlist()
    watchlist_symbols = watchlist["symbol"].astype(str).tolist() if not watchlist.empty else []
    universe = list(dict.fromkeys([*FORMAL_SYMBOLS, *watchlist_symbols]))
    watchlist_etfs = set(
        watchlist.loc[watchlist["asset_type"].astype(str).str.upper() == "ETF", "symbol"].astype(str)
    ) if not watchlist.empty else set()
    return universe, set(ETF_POOL) | watchlist_etfs


def load_existing_signals() -> tuple[pd.DataFrame, pd.DataFrame]:
    return read_csv_compatible(ETF_SIGNAL_FILE), read_csv_compatible(STOCK_SIGNAL_FILE)


def analyze_ticker(ticker: str, provider: str = "tiingo", force_refresh: bool = False) -> pd.DataFrame:
    valid, ticker, message = validate_ticker(ticker)
    if not valid:
        return rank_signals([data_error_signal(ticker, message)])
    result = fetch_market_data(ticker, MarketDataConfig(provider=provider, force_refresh=force_refresh))
    row = analyze_market_result(result, read_fundamentals_cache(ticker))
    output = rank_signals([row])
    history_row = output.copy()
    history_row["searched_at"] = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
    existing = read_csv_compatible(SEARCH_HISTORY_FILE)
    write_csv_compatible(pd.concat([existing, history_row], ignore_index=True), SEARCH_HISTORY_FILE)
    write_csv_compatible(output, CUSTOM_ANALYSIS_FILE, columns=SIGNAL_COLUMNS)
    return output


def run_full_signal_system(
    provider: str = "tiingo",
    force_refresh: bool = False,
    progress: Callable[[int, int, str], None] | None = None,
) -> tuple[pd.DataFrame, pd.DataFrame, list[str]]:
    universe, etf_symbols = build_signal_universe()
    results, errors = fetch_many(
        universe,
        MarketDataConfig(provider=provider, force_refresh=force_refresh),
        progress=progress,
    )
    rows = [
        analyze_market_result(results[ticker], read_fundamentals_cache(ticker))
        for ticker in universe
        if ticker in results
    ]
    rows = enrich_signal_rows_with_positions(rows)
    ranked = rank_signals(rows)
    etf = ranked[ranked["symbol"].isin(etf_symbols)].copy()
    stock = ranked[~ranked["symbol"].isin(etf_symbols)].copy()
    write_csv_compatible(etf, ETF_SIGNAL_FILE, columns=SIGNAL_COLUMNS, backup=True)
    write_csv_compatible(stock, STOCK_SIGNAL_FILE, columns=SIGNAL_COLUMNS, backup=True)
    actions = _build_portfolio_actions(ranked)
    write_csv_compatible(actions, PORTFOLIO_ACTION_FILE, backup=True)
    positions = load_positions()
    if not positions.empty:
        save_positions(update_positions_with_signals(positions, ranked), source="signal_refresh")
    DATA_SOURCE_FILE.write_text(provider, encoding="utf-8")
    logger.info(
        "Full signal task completed: %s tickers (%s default, %s watchlist), %s warnings",
        len(ranked),
        len(FORMAL_SYMBOLS),
        max(0, len(universe) - len(FORMAL_SYMBOLS)),
        len(errors),
    )
    return etf, stock, errors


def _build_portfolio_actions(signals: pd.DataFrame) -> pd.DataFrame:
    positions = update_positions_with_signals(load_positions(), signals)
    if positions.empty:
        return pd.DataFrame(
            columns=[
                "symbol", "asset_type", "current_signal", "signal_label", "action_advice",
                "risk_reason", "exit_action", "exit_sell_pct", "exit_reason",
                "active_stop_loss", "generated_at",
            ]
        )
    signal_map = signals.set_index("symbol").to_dict("index")
    rows = []
    for _, position in positions.iterrows():
        ticker = str(position["symbol"])
        signal = signal_map.get(ticker, {})
        rows.append(
            {
                "symbol": ticker,
                "asset_type": position["asset_type"],
                "current_signal": signal.get("signal", "NO_SIGNAL"),
                "signal_label": signal.get("signal_label", "数据不足"),
                "action_advice": signal.get("action_advice", "请先计算信号。"),
                "risk_reason": signal.get("risk_reason", ""),
                "exit_action": position.get("exit_action", "HOLD"),
                "exit_sell_pct": position.get("exit_sell_pct", 0.0),
                "exit_reason": position.get("exit_reason", ""),
                "active_stop_loss": position.get("active_stop_loss", pd.NA),
                "generated_at": datetime.now().strftime("%Y-%m-%d %H:%M:%S"),
            }
        )
    return pd.DataFrame(rows)
