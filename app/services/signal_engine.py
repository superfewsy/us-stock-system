from __future__ import annotations

from datetime import datetime
from typing import Any

import numpy as np
import pandas as pd

from app.config import ETF_POOL, QUOTE_NOTE, RESEARCH_NOTICE
from app.services.davis_analysis import analyze_davis
from app.services.market_data import MarketDataResult, standardize_price_frame
from app.services.risk_exit import calculate_atr
from app.services.vpa_analysis import analyze_vpa


LEGACY_SIGNAL_COLUMNS = [
    "symbol", "asset_type", "signal", "raw_close", "adjusted_close", "indicator_price_used",
    "ema20", "ema50", "sma200", "volume", "adjusted_volume", "volume_ma20",
    "adjusted_volume_ma20", "volume_ratio", "return_3m", "return_6m", "return_12m",
    "rsi14", "bias_ema20_pct", "etf_score", "stock_score", "rank", "risk_level",
    "suggested_position_pct", "suggested_multiplier", "avg_cost", "quantity", "current_price",
    "market_value", "unrealized_pnl", "unrealized_pnl_pct", "entry_price", "atr", "highest_price",
    "initial_stop_loss", "trailing_stop_loss", "active_stop_loss", "risk_per_share", "profit_r",
    "unrealized_return_pct", "take_profit_1", "take_profit_2", "take_profit_3",
    "trailing_activated", "exit_action", "exit_sell_pct", "exit_reason",
    "tp1_done", "tp2_done", "tp3_done", "entry_date", "reason", "action_advice",
    "risk_reason", "market_regime", "data_provider", "data_date", "generated_at", "data_quality",
    "data_warning_reason", "quote_note", "source", "updated_at", "note",
]

NEW_SIGNAL_COLUMNS = [
    "trend_score", "momentum_score", "volume_price_score", "vpa_score", "vpa_signal",
    "price_volume_status", "vpa_explanation", "vpa_risk_flag", "davis_score", "davis_status",
    "earnings_growth_status", "valuation_status", "davis_double_play_flag", "davis_double_kill_flag",
    "davis_explanation", "earnings_score", "valuation_score", "revision_score", "price_confirmation_score",
    "risk_score", "total_score", "signal_label", "signal_strength",
    "trend_status", "momentum_status", "price_type", "display_price_type", "indicator_price_type",
    "vpa_price_type", "quote_delay_note", "price_updated_at", "is_stale",
    "explanation", "research_notice", "macd", "macd_signal", "change_pct",
]
SIGNAL_COLUMNS = LEGACY_SIGNAL_COLUMNS + [column for column in NEW_SIGNAL_COLUMNS if column not in LEGACY_SIGNAL_COLUMNS]


def _number(value: Any, default: float = np.nan) -> float:
    try:
        result = float(value)
    except (TypeError, ValueError):
        return default
    return result if np.isfinite(result) else default


def _round(value: Any, digits: int = 2) -> float:
    number = _number(value)
    return round(number, digits) if np.isfinite(number) else np.nan


def _return(series: pd.Series, days: int) -> float:
    values = pd.to_numeric(series, errors="coerce").dropna()
    if len(values) <= days:
        return np.nan
    return (values.iloc[-1] / values.iloc[-days - 1] - 1) * 100


def _rsi(series: pd.Series, days: int = 14) -> float:
    values = pd.to_numeric(series, errors="coerce").dropna()
    if len(values) <= days:
        return np.nan
    delta = values.diff()
    gains = delta.clip(lower=0).ewm(alpha=1 / days, adjust=False).mean()
    losses = (-delta.clip(upper=0)).ewm(alpha=1 / days, adjust=False).mean()
    rs = gains / losses.replace(0, np.nan)
    return float(100 - 100 / (1 + rs.iloc[-1]))


def _technical_scores(close: pd.Series, volume: pd.Series) -> dict[str, Any]:
    ma20 = _number(close.rolling(20).mean().iloc[-1]) if len(close) >= 20 else np.nan
    ma50 = _number(close.rolling(50).mean().iloc[-1]) if len(close) >= 50 else np.nan
    ma200 = _number(close.rolling(200).mean().iloc[-1]) if len(close) >= 200 else np.nan
    ema12 = close.ewm(span=12, adjust=False).mean()
    ema26 = close.ewm(span=26, adjust=False).mean()
    macd_series = ema12 - ema26
    macd_signal_series = macd_series.ewm(span=9, adjust=False).mean()
    current = _number(close.iloc[-1])
    previous = _number(close.iloc[-2]) if len(close) >= 2 else current
    rsi14 = _rsi(close)
    return_20 = _return(close, 20)
    return_60 = _return(close, 60)

    trend_score = 20.0
    trend_score += 25 if np.isfinite(ma20) and current > ma20 else 0
    trend_score += 25 if np.isfinite(ma50) and current > ma50 else 0
    trend_score += 20 if np.isfinite(ma200) and current > ma200 else 0
    trend_score += 10 if np.isfinite(ma20) and np.isfinite(ma50) and ma20 > ma50 else 0
    trend_score = min(trend_score, 100.0)

    momentum_score = 50.0
    if np.isfinite(rsi14):
        if 50 <= rsi14 <= 68:
            momentum_score += 20
        elif rsi14 >= 78:
            momentum_score -= 25
        elif rsi14 < 35:
            momentum_score -= 20
    momentum_score += max(-20, min(20, _number(return_20, 0) * 1.5))
    momentum_score += 10 if _number(macd_series.iloc[-1]) > _number(macd_signal_series.iloc[-1]) else -10
    momentum_score = max(0.0, min(100.0, momentum_score))

    if current > ma20 > ma50 and (not np.isfinite(ma200) or current > ma200):
        trend_status = "趋势改善并保持强势"
    elif np.isfinite(ma50) and current < ma50:
        trend_status = "趋势转弱"
    else:
        trend_status = "趋势等待确认"

    if np.isfinite(rsi14) and rsi14 >= 75:
        momentum_status = "短线偏热"
    elif momentum_score >= 65:
        momentum_status = "动量改善"
    elif momentum_score <= 35:
        momentum_status = "动量偏弱"
    else:
        momentum_status = "动量中性"

    return {
        "ema20": _round(close.ewm(span=20, adjust=False).mean().iloc[-1]),
        "ema50": _round(close.ewm(span=50, adjust=False).mean().iloc[-1]) if len(close) >= 50 else np.nan,
        "sma200": _round(ma200),
        "trend_score": _round(trend_score),
        "momentum_score": _round(momentum_score),
        "trend_status": trend_status,
        "momentum_status": momentum_status,
        "rsi14": _round(rsi14),
        "macd": _round(macd_series.iloc[-1]),
        "macd_signal": _round(macd_signal_series.iloc[-1]),
        "return_3m": _round(return_60),
        "return_6m": _round(_return(close, 126)),
        "return_12m": _round(_return(close, 252)),
        "change_pct": _round((current / previous - 1) * 100 if previous else np.nan),
        "bias_ema20_pct": _round((current / ma20 - 1) * 100 if ma20 else np.nan),
    }


def _risk_score(technical: dict[str, Any], vpa: dict[str, Any], close: pd.Series) -> tuple[float, str, str]:
    score = 85.0
    reasons: list[str] = []
    volatility = _number(close.pct_change().tail(20).std() * np.sqrt(252) * 100, 0.0)
    if volatility >= 70:
        score -= 30
        reasons.append("波动率较高")
    elif volatility >= 45:
        score -= 15
        reasons.append("波动率偏高")
    if technical["trend_status"] == "趋势转弱":
        score -= 25
        reasons.append("中期趋势转弱")
    if technical["momentum_status"] == "短线偏热":
        score -= 10
        reasons.append("短线偏热")
    if bool(vpa["vpa_risk_flag"]):
        score -= 20
        reasons.append(str(vpa["vpa_signal"]))
    score = max(0.0, min(100.0, score))
    level = "低" if score >= 70 else ("中" if score >= 45 else "高")
    return round(score, 2), level, "、".join(reasons) or "暂无明显风险共振"


def _combined_score(technical: dict[str, Any], vpa: dict[str, Any], davis: dict[str, Any], risk_score: float) -> float:
    davis_score = _number(davis.get("davis_score"))
    if np.isfinite(davis_score):
        return round(
            technical["trend_score"] * 0.25
            + technical["momentum_score"] * 0.15
            + vpa["vpa_score"] * 0.25
            + davis_score * 0.20
            + risk_score * 0.15,
            2,
        )
    return round(
        technical["trend_score"] * 0.30
        + technical["momentum_score"] * 0.20
        + vpa["vpa_score"] * 0.25
        + risk_score * 0.25,
        2,
    )


def _label(total_score: float, risk_score: float, technical: dict[str, Any], vpa: dict[str, Any]) -> tuple[str, str, str]:
    if risk_score < 45 or technical["trend_status"] == "趋势转弱" or bool(vpa["vpa_risk_flag"]):
        return "卖出预警", "弱", "SELL"
    if total_score >= 80:
        return "强买入观察", "强", "BUY"
    if total_score >= 65:
        return "买入观察", "中强", "BUY"
    if total_score >= 50:
        return "持有 / 等待确认", "中", "HOLD"
    return "继续观察", "弱", "WATCH"


def data_error_signal(ticker: str, message: str) -> dict[str, Any]:
    now = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
    row = {column: pd.NA for column in SIGNAL_COLUMNS}
    row.update(
        {
            "symbol": ticker,
            "asset_type": "ETF" if ticker in ETF_POOL else "STOCK",
            "signal": "DATA_ERROR",
            "signal_label": "数据不足",
            "signal_strength": "无",
            "risk_level": "高",
            "reason": message,
            "explanation": message,
            "action_advice": "数据不足，暂不生成交易建议。",
            "data_quality": "DATA_ERROR",
            "data_warning_reason": message,
            "generated_at": now,
            "updated_at": now,
            "quote_note": QUOTE_NOTE,
            "quote_delay_note": "本系统为日线行情，不代表券商实时成交价。",
            "display_price_type": "原始收盘价",
            "indicator_price_type": "复权收盘价",
            "vpa_price_type": "原始 OHLC 日线",
            "research_notice": RESEARCH_NOTICE,
            "source": "signal_engine_v2",
        }
    )
    return row


def analyze_market_result(
    result: MarketDataResult,
    fundamentals: dict[str, Any] | None = None,
) -> dict[str, Any]:
    if result.frame is None or result.frame.empty:
        return data_error_signal(result.ticker, result.message or "行情数据不足。")

    frame = standardize_price_frame(result.frame, result.ticker, result.provider)
    close = pd.to_numeric(frame["adjusted_close"], errors="coerce").fillna(frame["close"]).dropna()
    volume = pd.to_numeric(frame["adjusted_volume"], errors="coerce").fillna(frame["volume"]).dropna()
    if len(close) < 20:
        return data_error_signal(result.ticker, "历史行情不足 20 个交易日。")

    technical = _technical_scores(close, volume)
    vpa = analyze_vpa(frame)
    davis = analyze_davis(frame, fundamentals)
    risk_score, risk_level, risk_reason = _risk_score(technical, vpa, close)
    total_score = _combined_score(technical, vpa, davis, risk_score)
    signal_label, strength, legacy_signal = _label(total_score, risk_score, technical, vpa)
    latest = frame.iloc[-1]
    raw_close = _round(latest["close"])
    adjusted_close = _round(latest["adjusted_close"])
    atr = calculate_atr(frame)
    volume_ma20 = _round(volume.iloc[-21:-1].mean(), 0) if len(volume) >= 21 else np.nan

    explanation = (
        f"趋势：{technical['trend_status']}，趋势评分 {technical['trend_score']:.0f}。"
        f"动量：{technical['momentum_status']}，动量评分 {technical['momentum_score']:.0f}。"
        f"量价：{vpa['vpa_explanation']} "
        f"戴维斯：{davis['davis_explanation']} "
        f"风险：{risk_reason}。"
    )
    action_advice = {
        "BUY": "系统条件满足买入观察，可考虑分批建仓，具体价格以券商实时行情为准。",
        "SELL": "系统检测到趋势或量价风险上升，建议检查是否减仓、止损或退出。",
        "HOLD": "当前趋势尚未明显破坏，可继续持有观察，但需跟踪风险信号。",
        "WATCH": "当前信号不足，建议继续观察，等待趋势或量能进一步确认。",
    }[legacy_signal]
    now = datetime.now().strftime("%Y-%m-%d %H:%M:%S")

    row = {column: pd.NA for column in SIGNAL_COLUMNS}
    row.update(
        {
            "symbol": result.ticker,
            "asset_type": "ETF" if result.ticker in ETF_POOL else "STOCK",
            "signal": legacy_signal,
            "raw_close": raw_close,
            "adjusted_close": adjusted_close,
            "indicator_price_used": adjusted_close,
            "atr": _round(atr),
            "volume": _round(latest["volume"], 0),
            "adjusted_volume": _round(latest["adjusted_volume"], 0),
            "volume_ma20": volume_ma20,
            "adjusted_volume_ma20": volume_ma20,
            "volume_ratio": vpa["volume_ratio"],
            **technical,
            **vpa,
            **davis,
            "volume_price_score": vpa["vpa_score"],
            "risk_score": risk_score,
            "total_score": total_score,
            "stock_score": total_score if result.ticker not in ETF_POOL else np.nan,
            "etf_score": total_score if result.ticker in ETF_POOL else np.nan,
            "signal_label": signal_label,
            "signal_strength": strength,
            "risk_level": risk_level,
            "reason": explanation,
            "explanation": explanation,
            "action_advice": action_advice,
            "risk_reason": risk_reason,
            "suggested_position_pct": 0.0,
            "suggested_multiplier": 1.0,
            "data_provider": result.provider,
            "data_date": str(latest["date"]),
            "price_updated_at": str(latest["date"]),
            "price_type": "最新收盘价",
            "display_price_type": "原始收盘价",
            "indicator_price_type": "复权收盘价",
            "vpa_price_type": "原始 OHLC 日线",
            "quote_delay_note": "本系统为日线行情，不代表券商实时成交价。",
            "generated_at": now,
            "updated_at": now,
            "data_quality": "STALE" if result.stale else "OK",
            "data_warning_reason": result.message,
            "is_stale": result.stale,
            "quote_note": QUOTE_NOTE,
            "research_notice": RESEARCH_NOTICE,
            "source": "signal_engine_v2",
        }
    )
    return row


def rank_signals(rows: list[dict[str, Any]]) -> pd.DataFrame:
    frame = pd.DataFrame(rows)
    for column in SIGNAL_COLUMNS:
        if column not in frame.columns:
            frame[column] = pd.NA
    valid = pd.to_numeric(frame["total_score"], errors="coerce")
    frame["rank"] = valid.rank(method="min", ascending=False)
    return frame[SIGNAL_COLUMNS]
