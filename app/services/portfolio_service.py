from __future__ import annotations

from datetime import datetime
from typing import Any
from uuid import uuid4

import numpy as np
import pandas as pd

from app.config import ACCOUNT_FILE, ETF_POOL, ETF_SIGNAL_FILE, JOURNAL_FILE, POSITIONS_FILE, STOCK_SIGNAL_FILE
from app.services.risk_exit import ExitRiskConfig, calculate_exit_plan
from app.utils.csv_utils import read_csv_compatible, write_csv_compatible
from app.utils.logger import get_logger
from app.utils.validators import normalize_ticker


logger = get_logger(__name__)

PORTFOLIO_COLUMNS = [
    "symbol", "asset_type", "quantity", "avg_cost", "current_price", "market_value",
    "unrealized_pnl", "unrealized_pnl_pct", "entry_date", "highest_price", "atr",
    "initial_stop_loss", "trailing_stop_loss", "active_stop_loss", "risk_per_share",
    "profit_r", "unrealized_return_pct", "take_profit_1", "take_profit_2", "take_profit_3",
    "trailing_activated", "exit_action", "exit_sell_pct", "exit_reason",
    "tp1_done", "tp2_done", "tp3_done", "last_exit_action", "last_exit_reason",
    "should_close", "source", "updated_at", "note",
]

JOURNAL_COLUMNS = [
    "id", "datetime", "symbol", "asset_type", "action", "price", "quantity", "amount",
    "reason", "planned_position_pct", "active_stop_loss", "status", "note", "source",
]

NUMERIC_COLUMNS = [
    "quantity", "avg_cost", "current_price", "market_value", "unrealized_pnl",
    "unrealized_pnl_pct", "highest_price", "atr", "initial_stop_loss",
    "trailing_stop_loss", "active_stop_loss", "risk_per_share", "profit_r",
    "unrealized_return_pct", "take_profit_1", "take_profit_2", "take_profit_3",
    "exit_sell_pct",
]
BOOL_COLUMNS = ["trailing_activated", "tp1_done", "tp2_done", "tp3_done", "should_close"]
TEXT_COLUMNS = [
    column for column in PORTFOLIO_COLUMNS if column not in NUMERIC_COLUMNS and column not in BOOL_COLUMNS
]
JOURNAL_NUMERIC_COLUMNS = ["price", "quantity", "amount", "planned_position_pct", "active_stop_loss"]
JOURNAL_TEXT_COLUMNS = [column for column in JOURNAL_COLUMNS if column not in JOURNAL_NUMERIC_COLUMNS]
EXIT_CONFIG = ExitRiskConfig()


def _numeric(value: Any) -> float:
    try:
        result = float(value)
    except (TypeError, ValueError):
        return np.nan
    return result if np.isfinite(result) else np.nan


def _boolean(value: Any) -> bool:
    if isinstance(value, str):
        return value.strip().lower() in {"1", "true", "yes", "y"}
    return bool(value) if not pd.isna(value) else False


def _text(value: Any) -> str:
    return "" if value is None or pd.isna(value) else str(value).strip()


def _normalize_entry_date(value: Any, *, strict: bool = False) -> str:
    text = _text(value)
    if not text:
        return ""
    parsed = pd.to_datetime(text.replace(".", "-").replace("/", "-"), errors="coerce")
    if pd.isna(parsed):
        if strict:
            raise ValueError("建仓日期格式无效，请使用 YYYY-MM-DD，例如 2026-06-08。")
        return text
    return parsed.strftime("%Y-%m-%d")


def _migrate_legacy_columns(frame: pd.DataFrame) -> pd.DataFrame:
    """Read old CSV fields without continuing to use their old formulas."""

    output = frame.copy()
    aliases = {
        "shares": "quantity",
        "latest_price": "current_price",
        "cost_price": "avg_cost",
        "highest_close_since_entry": "highest_price",
    }
    for old, new in aliases.items():
        if old in output.columns and new not in output.columns:
            output[new] = output[old]
    return output


def _ensure_portfolio_schema(frame: pd.DataFrame) -> pd.DataFrame:
    output = _migrate_legacy_columns(frame)
    for column in PORTFOLIO_COLUMNS:
        if column not in output.columns:
            if column in NUMERIC_COLUMNS:
                output[column] = np.nan
            elif column in BOOL_COLUMNS:
                output[column] = False
            else:
                output[column] = ""
    output["symbol"] = output["symbol"].map(normalize_ticker)
    output["asset_type"] = output.apply(
        lambda row: _text(row["asset_type"]).upper()
        if _text(row["asset_type"]).upper() in {"ETF", "STOCK"}
        else ("ETF" if row["symbol"] in ETF_POOL else "STOCK"),
        axis=1,
    )
    output["entry_date"] = output["entry_date"].map(_normalize_entry_date).astype("object")
    for column in NUMERIC_COLUMNS:
        output[column] = pd.to_numeric(output[column], errors="coerce")
    for column in BOOL_COLUMNS:
        output[column] = output[column].map(_boolean)
    for column in TEXT_COLUMNS:
        if column not in {"symbol", "asset_type", "entry_date"}:
            output[column] = output[column].map(_text).astype("object")
    output["symbol"] = output["symbol"].astype("object")
    output["asset_type"] = output["asset_type"].astype("object")
    return output


def _assign_portfolio_value(frame: pd.DataFrame, index: Any, field: str, value: Any) -> None:
    if field in NUMERIC_COLUMNS:
        frame.at[index, field] = _numeric(value)
    elif field in BOOL_COLUMNS:
        frame.at[index, field] = _boolean(value)
    elif field == "symbol":
        frame.at[index, field] = normalize_ticker(value)
    elif field == "asset_type":
        frame.at[index, field] = _text(value).upper()
    elif field == "entry_date":
        frame.at[index, field] = _normalize_entry_date(value)
    elif field in TEXT_COLUMNS:
        frame.at[index, field] = _text(value)


def _ensure_journal_schema(frame: pd.DataFrame) -> pd.DataFrame:
    output = frame.copy()
    for column in JOURNAL_COLUMNS:
        if column not in output.columns:
            output[column] = np.nan if column in JOURNAL_NUMERIC_COLUMNS else ""
    for column in JOURNAL_NUMERIC_COLUMNS:
        output[column] = pd.to_numeric(output[column], errors="coerce")
    for column in JOURNAL_TEXT_COLUMNS:
        output[column] = output[column].map(_text).astype("object")
    return output[JOURNAL_COLUMNS]


def load_positions() -> pd.DataFrame:
    frame = read_csv_compatible(POSITIONS_FILE)
    if frame.empty:
        return pd.DataFrame(columns=PORTFOLIO_COLUMNS)
    return _ensure_portfolio_schema(frame)[PORTFOLIO_COLUMNS]


def update_position_exit_state(
    position: dict[str, Any],
    exit_plan: dict[str, Any],
    *,
    mark_take_profit_done: bool = False,
) -> dict[str, Any]:
    """Persist exit state only; all prices are calculated by risk_exit.calculate_exit_plan."""

    output = dict(position)
    current_price = _numeric(exit_plan.get("current_price"))
    old_highest = _numeric(output.get("highest_price"))
    output["highest_price"] = max(
        current_price,
        old_highest if np.isfinite(old_highest) else current_price,
    )
    old_trailing = _numeric(output.get("trailing_stop_loss"))
    new_trailing = _numeric(exit_plan.get("trailing_stop_loss"))
    trailing_values = [value for value in [old_trailing, new_trailing] if np.isfinite(value)]
    output["trailing_stop_loss"] = max(trailing_values) if trailing_values else pd.NA

    action = str(exit_plan.get("action", "HOLD"))
    if mark_take_profit_done:
        if action == "TAKE_PROFIT_1":
            output["tp1_done"] = True
        elif action == "TAKE_PROFIT_2":
            output["tp2_done"] = True
        elif action == "TAKE_PROFIT_3":
            output["tp3_done"] = True
    for field in ["tp1_done", "tp2_done", "tp3_done"]:
        output[field] = _boolean(output.get(field))
    output["should_close"] = action == "SELL_ALL" or _boolean(output.get("should_close"))
    output["last_exit_action"] = action
    output["last_exit_reason"] = exit_plan.get("reason", "")
    return output


def _exit_fields(plan: dict[str, Any]) -> dict[str, Any]:
    output = dict(plan)
    output["exit_action"] = output.pop("action", "HOLD")
    output["exit_sell_pct"] = output.pop("sell_pct", 0.0)
    output["exit_reason"] = output.pop("reason", "")
    return output


def apply_exit_plans(frame: pd.DataFrame) -> pd.DataFrame:
    """Apply the single ATR exit model to every position."""

    output = _ensure_portfolio_schema(frame)
    for index, row in output.iterrows():
        avg_cost = _numeric(row.get("avg_cost"))
        current_price = _numeric(row.get("current_price"))
        if not np.isfinite(avg_cost) or avg_cost <= 0 or not np.isfinite(current_price) or current_price <= 0:
            continue
        plan = calculate_exit_plan(
            symbol=str(row.get("symbol", "")),
            entry_price=avg_cost,
            current_price=current_price,
            highest_price=_numeric(row.get("highest_price")),
            atr=_numeric(row.get("atr")),
            tp1_done=_boolean(row.get("tp1_done")),
            tp2_done=_boolean(row.get("tp2_done")),
            tp3_done=_boolean(row.get("tp3_done")),
            config=EXIT_CONFIG,
            previous_trailing_stop_loss=_numeric(row.get("trailing_stop_loss")),
        )
        state = update_position_exit_state(row.to_dict(), plan)
        fields = _exit_fields(plan)
        fields["trailing_stop_loss"] = state["trailing_stop_loss"]
        fields["active_stop_loss"] = max(
            _numeric(fields.get("initial_stop_loss")),
            _numeric(state.get("trailing_stop_loss"))
            if np.isfinite(_numeric(state.get("trailing_stop_loss")))
            else _numeric(fields.get("initial_stop_loss")),
        )
        fields.update(
            {
                "highest_price": state["highest_price"],
                "tp1_done": state["tp1_done"],
                "tp2_done": state["tp2_done"],
                "tp3_done": state["tp3_done"],
                "last_exit_action": state["last_exit_action"],
                "last_exit_reason": state["last_exit_reason"],
                "should_close": state["should_close"],
            }
        )
        for field, value in fields.items():
            if field in output.columns:
                _assign_portfolio_value(output, index, field, value)
    return _ensure_portfolio_schema(output)[PORTFOLIO_COLUMNS]


def apply_position_risk_controls(frame: pd.DataFrame) -> pd.DataFrame:
    """Deprecated compatibility alias; delegates to the unified ATR exit model."""

    return apply_exit_plans(frame)


def normalize_positions(frame: pd.DataFrame, source: str = "manual") -> pd.DataFrame:
    output = _ensure_portfolio_schema(frame)
    output = output[(output["symbol"] != "") & (output["quantity"].fillna(0) > 0)].copy()
    output["asset_type"] = output["symbol"].map(lambda value: "ETF" if value in ETF_POOL else "STOCK")
    output["market_value"] = output["market_value"].fillna(output["quantity"] * output["current_price"])
    output["unrealized_pnl"] = output["unrealized_pnl"].fillna(
        output["market_value"] - output["quantity"] * output["avg_cost"]
    )
    cost_value = output["quantity"] * output["avg_cost"]
    output["unrealized_pnl_pct"] = output["unrealized_pnl_pct"].fillna(
        output["unrealized_pnl"] / cost_value.replace(0, np.nan) * 100
    )
    output["highest_price"] = output["highest_price"].fillna(output["current_price"])
    output = apply_exit_plans(output)
    output["source"] = source
    output["updated_at"] = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
    output["note"] = output["note"].fillna("")
    return _ensure_portfolio_schema(output)[PORTFOLIO_COLUMNS]


def save_positions(frame: pd.DataFrame, source: str = "manual") -> tuple[pd.DataFrame, object]:
    output = normalize_positions(frame, source)
    backup = write_csv_compatible(output, POSITIONS_FILE, columns=PORTFOLIO_COLUMNS, backup=True)
    logger.info("Portfolio updated: %s positions", len(output))
    return output, backup


def add_position(
    positions: pd.DataFrame,
    symbol: str,
    quantity: float,
    avg_cost: float,
    entry_date: str = "",
    note: str = "",
) -> pd.DataFrame:
    ticker = normalize_ticker(symbol)
    if not ticker:
        raise ValueError("请输入有效的股票代码。")
    if not np.isfinite(_numeric(quantity)) or _numeric(quantity) <= 0:
        raise ValueError("持仓数量必须大于 0。")
    if not np.isfinite(_numeric(avg_cost)) or _numeric(avg_cost) <= 0:
        raise ValueError("持仓成本必须大于 0。")
    output = _ensure_portfolio_schema(positions)
    if ticker in set(output["symbol"].astype(str)):
        raise ValueError(f"{ticker} 已存在，请直接编辑原持仓。")
    row = {
        "symbol": ticker,
        "asset_type": "ETF" if ticker in ETF_POOL else "STOCK",
        "quantity": round(float(quantity), 4),
        "avg_cost": round(float(avg_cost), 4),
        "current_price": round(float(avg_cost), 4),
        "highest_price": round(float(avg_cost), 4),
        "entry_date": _normalize_entry_date(entry_date, strict=True),
        "source": "manual",
        "updated_at": datetime.now().strftime("%Y-%m-%d %H:%M:%S"),
        "note": str(note).strip(),
    }
    return pd.concat([output, pd.DataFrame([row])], ignore_index=True)


def update_position(positions: pd.DataFrame, symbol: str, **changes: Any) -> pd.DataFrame:
    ticker = normalize_ticker(symbol)
    output = _ensure_portfolio_schema(positions)
    matched = output["symbol"].astype(str) == ticker
    if not matched.any():
        raise ValueError(f"未找到持仓 {ticker}。")
    old_avg_cost = _numeric(output.loc[matched, "avg_cost"].iloc[0])
    quantity = _numeric(changes.get("quantity", output.loc[matched, "quantity"].iloc[0]))
    avg_cost = _numeric(changes.get("avg_cost", old_avg_cost))
    if not np.isfinite(quantity) or quantity <= 0:
        raise ValueError("持仓数量必须大于 0；如需移除请使用删除按钮。")
    if not np.isfinite(avg_cost) or avg_cost <= 0:
        raise ValueError("持仓成本必须大于 0。")
    allowed = {"quantity", "avg_cost", "entry_date", "tp1_done", "tp2_done", "tp3_done", "should_close", "note"}
    for key, value in changes.items():
        if key in allowed:
            if key == "entry_date":
                value = _normalize_entry_date(value, strict=True)
            elif key in BOOL_COLUMNS:
                value = _boolean(value)
            elif key in TEXT_COLUMNS:
                value = _text(value)
            output.loc[matched, key] = value
    output.loc[matched, "quantity"] = round(quantity, 4)
    output.loc[matched, "avg_cost"] = round(avg_cost, 4)
    if avg_cost != old_avg_cost:
        for field in [
            "highest_price", "initial_stop_loss", "trailing_stop_loss", "active_stop_loss",
            "risk_per_share", "profit_r", "take_profit_1", "take_profit_2", "take_profit_3",
        ]:
            output.loc[matched, field] = np.nan
        for field in ["last_exit_action", "last_exit_reason"]:
            output.loc[matched, field] = ""
        for field in ["tp1_done", "tp2_done", "tp3_done", "should_close"]:
            output.loc[matched, field] = False
    output.loc[matched, "updated_at"] = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
    return _ensure_portfolio_schema(output)


def delete_position(positions: pd.DataFrame, symbol: str) -> pd.DataFrame:
    ticker = normalize_ticker(symbol)
    output = _ensure_portfolio_schema(positions)
    matched = output["symbol"].astype(str) == ticker
    if not matched.any():
        raise ValueError(f"未找到持仓 {ticker}。")
    return output.loc[~matched].reset_index(drop=True)


def update_positions_with_signals(positions: pd.DataFrame, signals: pd.DataFrame) -> pd.DataFrame:
    if positions.empty:
        return positions.copy()
    if signals is None or signals.empty:
        signals = pd.concat(
            [read_csv_compatible(ETF_SIGNAL_FILE), read_csv_compatible(STOCK_SIGNAL_FILE)],
            ignore_index=True,
        )
    output = _ensure_portfolio_schema(positions)
    if signals.empty:
        return apply_exit_plans(output)

    signal_rows = signals.copy()
    signal_rows["symbol"] = signal_rows["symbol"].map(normalize_ticker)
    signal_map = signal_rows.drop_duplicates("symbol", keep="last").set_index("symbol").to_dict("index")
    for index, row in output.iterrows():
        signal = signal_map.get(normalize_ticker(row["symbol"]), {})
        price = _numeric(signal.get("raw_close", signal.get("adjusted_close", signal.get("current_price"))))
        if not np.isfinite(price):
            continue
        quantity = _numeric(row["quantity"])
        avg_cost = _numeric(row["avg_cost"])
        output.at[index, "current_price"] = round(price, 2)
        output.at[index, "market_value"] = round(quantity * price, 2)
        output.at[index, "unrealized_pnl"] = round(quantity * (price - avg_cost), 2)
        output.at[index, "unrealized_pnl_pct"] = round((price / avg_cost - 1) * 100, 2) if avg_cost > 0 else np.nan
        output.at[index, "atr"] = _numeric(signal.get("atr"))
        highest = _numeric(row["highest_price"])
        output.at[index, "highest_price"] = max(price, highest) if np.isfinite(highest) else price
    return apply_exit_plans(output)


def build_operational_portfolio(positions: pd.DataFrame, signals: pd.DataFrame) -> pd.DataFrame:
    output = update_positions_with_signals(positions, signals)
    if output.empty:
        return output
    signal_rows = signals.copy() if signals is not None else pd.DataFrame()
    if signal_rows.empty:
        signal_rows = pd.concat(
            [read_csv_compatible(ETF_SIGNAL_FILE), read_csv_compatible(STOCK_SIGNAL_FILE)],
            ignore_index=True,
        )
    signal_columns = ["symbol", "signal", "signal_label", "action_advice", "risk_reason", "data_provider", "data_date"]
    for column in signal_columns:
        if column not in signal_rows.columns:
            signal_rows[column] = pd.NA
    output = output.merge(signal_rows[signal_columns].drop_duplicates("symbol", keep="last"), on="symbol", how="left")
    total = pd.to_numeric(output["market_value"], errors="coerce").fillna(0).sum()
    output["position_weight_pct"] = (
        pd.to_numeric(output["market_value"], errors="coerce").fillna(0) / total * 100 if total else 0.0
    )
    return output


def enrich_signal_rows_with_positions(rows: list[dict[str, Any]]) -> list[dict[str, Any]]:
    positions = load_positions()
    if positions.empty:
        return rows
    refreshed = update_positions_with_signals(positions, pd.DataFrame(rows))
    position_map = refreshed.set_index("symbol").to_dict("index")
    fields = [
        "avg_cost", "quantity", "current_price", "market_value", "unrealized_pnl",
        "unrealized_pnl_pct", "highest_price", "atr", "initial_stop_loss",
        "trailing_stop_loss", "active_stop_loss", "risk_per_share", "profit_r",
        "unrealized_return_pct", "take_profit_1", "take_profit_2", "take_profit_3",
        "trailing_activated", "exit_action", "exit_sell_pct", "exit_reason",
        "tp1_done", "tp2_done", "tp3_done", "entry_date",
    ]
    for row in rows:
        position = position_map.get(str(row["symbol"]), {})
        for field in fields:
            row[field] = position.get(field, row.get(field, pd.NA))
    return rows


def portfolio_summary(positions: pd.DataFrame | None = None) -> dict[str, float]:
    positions = load_positions() if positions is None else positions
    cash = load_cash()
    market_value = float(pd.to_numeric(positions.get("market_value"), errors="coerce").fillna(0).sum()) if not positions.empty else 0.0
    pnl = float(pd.to_numeric(positions.get("unrealized_pnl"), errors="coerce").fillna(0).sum()) if not positions.empty else 0.0
    largest_weight = 0.0
    if market_value > 0 and not positions.empty:
        largest_weight = float(pd.to_numeric(positions["market_value"], errors="coerce").fillna(0).max() / market_value * 100)
    return {
        "cash": cash,
        "market_value": market_value,
        "total_assets": market_value + cash,
        "total_pnl": pnl,
        "position_count": float(len(positions)),
        "largest_position_pct": largest_weight,
    }


def load_cash() -> float:
    if not ACCOUNT_FILE.exists():
        return 0.0
    try:
        return float(pd.read_csv(ACCOUNT_FILE, encoding="utf-8-sig")["cash"].iloc[0])
    except Exception:
        return 0.0


def save_cash(value: float) -> None:
    pd.DataFrame([{"cash": float(value), "updated_at": datetime.now().strftime("%Y-%m-%d %H:%M:%S")}]).to_csv(
        ACCOUNT_FILE, index=False, encoding="utf-8-sig"
    )


def load_journal() -> pd.DataFrame:
    frame = read_csv_compatible(JOURNAL_FILE)
    if "active_stop_loss" not in frame.columns and "stop_loss_price" in frame.columns:
        frame["active_stop_loss"] = frame["stop_loss_price"]
    return _ensure_journal_schema(frame)


def append_import_journal(positions: pd.DataFrame, source: str) -> object:
    normalized = normalize_positions(positions, source=source)
    existing = load_journal()
    rows = []
    for _, row in normalized.iterrows():
        rows.append(
            {
                "id": f"IMPORT-{row['symbol']}-{uuid4().hex[:10]}",
                "datetime": datetime.now().strftime("%Y-%m-%d %H:%M:%S"),
                "symbol": row["symbol"],
                "asset_type": row["asset_type"],
                "action": "IMPORT_POSITION",
                "price": row["avg_cost"],
                "quantity": row["quantity"],
                "amount": _numeric(row["avg_cost"]) * _numeric(row["quantity"]),
                "reason": "持仓导入记录",
                "planned_position_pct": pd.NA,
                "active_stop_loss": row["active_stop_loss"],
                "status": "imported",
                "note": "仅记录持仓导入，不代表真实成交时间。",
                "source": source,
            }
        )
    output = _ensure_journal_schema(pd.concat([existing, pd.DataFrame(rows)], ignore_index=True))
    return write_csv_compatible(output, JOURNAL_FILE, columns=JOURNAL_COLUMNS, backup=True)
