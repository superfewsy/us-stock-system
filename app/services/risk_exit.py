from __future__ import annotations

from dataclasses import asdict, dataclass
import math
from typing import Any, Dict, Optional

import pandas as pd


@dataclass(frozen=True)
class ExitRiskConfig:
    """美股多头持仓的统一 ATR 风控参数。"""

    max_loss_pct: float = 0.08
    initial_atr_mult: float = 2.2
    trailing_atr_mult: float = 2.8
    trailing_activate_r: float = 1.0
    min_atr_pct: float = 0.005
    max_atr_pct: float = 0.20
    tp1_r: float = 1.5
    tp2_r: float = 2.5
    tp3_r: float = 4.0
    tp1_sell_pct: float = 0.30
    tp2_sell_pct: float = 0.30
    tp3_sell_pct: float = 0.20


@dataclass
class ExitPlan:
    symbol: str
    entry_price: float
    current_price: float
    highest_price: float
    atr: float
    initial_stop_loss: float
    trailing_stop_loss: Optional[float]
    active_stop_loss: float
    risk_per_share: float
    profit_r: float
    unrealized_return_pct: float
    take_profit_1: float
    take_profit_2: float
    take_profit_3: float
    trailing_activated: bool
    action: str
    sell_pct: float
    reason: str
    tp1_done: bool
    tp2_done: bool
    tp3_done: bool

    def to_dict(self) -> Dict[str, Any]:
        return asdict(self)


def _is_valid_number(value: Optional[float]) -> bool:
    return value is not None and isinstance(value, (int, float)) and math.isfinite(value) and value > 0


def _round_price(value: float) -> float:
    return round(float(value), 2)


def _sanitize_atr(entry_price: float, atr: Optional[float], config: ExitRiskConfig) -> float:
    if not _is_valid_number(atr):
        atr = entry_price * 0.03
    return min(max(float(atr), entry_price * config.min_atr_pct), entry_price * config.max_atr_pct)


def calculate_atr(df: pd.DataFrame, period: int = 14) -> Optional[float]:
    """根据 OHLC 日线数据计算最新 ATR。"""

    if df is None or df.empty:
        return None
    data = df.copy()
    data.columns = [str(column).lower() for column in data.columns]
    if not {"high", "low", "close"}.issubset(data.columns):
        return None
    data = data.dropna(subset=["high", "low", "close"])
    if len(data) < period + 1:
        return None
    previous_close = data["close"].shift(1)
    true_range = pd.concat(
        [
            data["high"] - data["low"],
            (data["high"] - previous_close).abs(),
            (data["low"] - previous_close).abs(),
        ],
        axis=1,
    ).max(axis=1)
    atr = true_range.rolling(window=period).mean().iloc[-1]
    return None if pd.isna(atr) else float(atr)


def calculate_exit_plan(
    symbol: str,
    entry_price: float,
    current_price: float,
    highest_price: Optional[float],
    atr: Optional[float],
    tp1_done: bool = False,
    tp2_done: bool = False,
    tp3_done: bool = False,
    config: Optional[ExitRiskConfig] = None,
    previous_trailing_stop_loss: Optional[float] = None,
) -> Dict[str, Any]:
    """统一止损止盈计算入口；只生成风险建议，不执行任何真实交易。"""

    config = config or ExitRiskConfig()
    if not _is_valid_number(entry_price):
        raise ValueError(f"{symbol}: entry_price is invalid: {entry_price}")
    if not _is_valid_number(current_price):
        raise ValueError(f"{symbol}: current_price is invalid: {current_price}")

    entry_price = float(entry_price)
    current_price = float(current_price)
    atr = _sanitize_atr(entry_price, atr, config)
    highest_price = (
        max(float(highest_price), entry_price, current_price)
        if _is_valid_number(highest_price)
        else max(entry_price, current_price)
    )

    atr_stop = entry_price - config.initial_atr_mult * atr
    max_loss_stop = entry_price * (1 - config.max_loss_pct)
    initial_stop_loss = min(max(atr_stop, max_loss_stop), entry_price * 0.995)
    risk_per_share = entry_price - initial_stop_loss
    if risk_per_share <= 0:
        risk_per_share = entry_price * config.max_loss_pct
        initial_stop_loss = entry_price - risk_per_share

    take_profit_1 = entry_price + config.tp1_r * risk_per_share
    take_profit_2 = entry_price + config.tp2_r * risk_per_share
    take_profit_3 = entry_price + config.tp3_r * risk_per_share
    profit_r = (current_price - entry_price) / risk_per_share
    trailing_activated = (
        highest_price >= entry_price + config.trailing_activate_r * risk_per_share
        or highest_price >= take_profit_1
        or _is_valid_number(previous_trailing_stop_loss)
    )

    trailing_stop_loss = None
    if trailing_activated:
        trailing_stop_loss = max(highest_price - config.trailing_atr_mult * atr, initial_stop_loss)
        if _is_valid_number(previous_trailing_stop_loss):
            trailing_stop_loss = max(trailing_stop_loss, float(previous_trailing_stop_loss))

    active_stop_loss = trailing_stop_loss if trailing_stop_loss is not None else initial_stop_loss
    action = "HOLD"
    sell_pct = 0.0
    reason = "未触发止损或止盈，继续持有"

    if current_price <= active_stop_loss:
        action = "SELL_ALL"
        sell_pct = 1.0
        reason = (
            "触发 ATR 动态追踪止盈，建议卖出剩余仓位"
            if trailing_activated and trailing_stop_loss is not None
            else "触发初始止损，建议卖出全部仓位"
        )
    elif current_price >= take_profit_3 and not tp3_done:
        action = "TAKE_PROFIT_3"
        sell_pct = config.tp3_sell_pct
        reason = f"达到第 3 档止盈位，建议卖出 {int(config.tp3_sell_pct * 100)}% 仓位，剩余仓位继续用 ATR 追踪"
    elif current_price >= take_profit_2 and not tp2_done:
        action = "TAKE_PROFIT_2"
        sell_pct = config.tp2_sell_pct
        reason = f"达到第 2 档止盈位，建议卖出 {int(config.tp2_sell_pct * 100)}% 仓位"
    elif current_price >= take_profit_1 and not tp1_done:
        action = "TAKE_PROFIT_1"
        sell_pct = config.tp1_sell_pct
        reason = f"达到第 1 档止盈位，建议卖出 {int(config.tp1_sell_pct * 100)}% 仓位，并启动 ATR 动态追踪止盈"

    return ExitPlan(
        symbol=str(symbol).upper(),
        entry_price=_round_price(entry_price),
        current_price=_round_price(current_price),
        highest_price=_round_price(highest_price),
        atr=_round_price(atr),
        initial_stop_loss=_round_price(initial_stop_loss),
        trailing_stop_loss=_round_price(trailing_stop_loss) if trailing_stop_loss is not None else None,
        active_stop_loss=_round_price(active_stop_loss),
        risk_per_share=_round_price(risk_per_share),
        profit_r=round(float(profit_r), 2),
        unrealized_return_pct=round(float((current_price / entry_price - 1) * 100), 2),
        take_profit_1=_round_price(take_profit_1),
        take_profit_2=_round_price(take_profit_2),
        take_profit_3=_round_price(take_profit_3),
        trailing_activated=trailing_activated,
        action=action,
        sell_pct=round(float(sell_pct), 2),
        reason=reason,
        tp1_done=bool(tp1_done),
        tp2_done=bool(tp2_done),
        tp3_done=bool(tp3_done),
    ).to_dict()
