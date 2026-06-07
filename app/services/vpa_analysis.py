from __future__ import annotations

from typing import Any

import numpy as np
import pandas as pd


VPA_DEFAULT = {
    "vpa_score": 50.0,
    "vpa_signal": "数据不足",
    "volume_ratio": np.nan,
    "price_volume_status": "数据不足",
    "vpa_explanation": "量价历史数据不足，暂不计算 VPA。",
    "vpa_risk_flag": False,
}


def _number(value: Any, default: float = np.nan) -> float:
    try:
        number = float(value)
    except (TypeError, ValueError):
        return default
    return number if np.isfinite(number) else default


def analyze_vpa(frame: pd.DataFrame | None) -> dict[str, Any]:
    if frame is None or len(frame) < 21:
        return VPA_DEFAULT.copy()

    data = frame.copy()
    for column in ("open", "high", "low", "close", "volume"):
        data[column] = pd.to_numeric(data.get(column), errors="coerce")
    data = data.dropna(subset=["high", "low", "close", "volume"])
    if len(data) < 21:
        return VPA_DEFAULT.copy()

    latest = data.iloc[-1]
    previous = data.iloc[-2]
    close = _number(latest["close"])
    previous_close = _number(previous["close"])
    open_price = _number(latest["open"], previous_close)
    high = _number(latest["high"], close)
    low = _number(latest["low"], close)
    volume = _number(latest["volume"])
    previous_20 = data.iloc[-21:-1]
    volume_ma20 = _number(previous_20["volume"].mean())
    volume_ratio = volume / volume_ma20 if volume_ma20 > 0 else np.nan
    change_pct = (close / previous_close - 1) * 100 if previous_close > 0 else 0.0
    day_range = max(high - low, 0.000001)
    close_location = (close - low) / day_range
    upper_shadow_ratio = (high - max(open_price, close)) / day_range
    previous_high_20 = _number(previous_20["high"].max())
    previous_low_20 = _number(previous_20["low"].min())
    previous_ma20 = _number(previous_20["close"].mean())
    previous_ma50 = _number(data["close"].iloc[-51:-1].mean()) if len(data) >= 51 else np.nan
    near_high = close >= previous_high_20 * 0.97
    near_low = close <= previous_low_20 * 1.05
    intraday_breakout = high > previous_high_20
    closed_above_high = close > previous_high_20
    crossed_ma20 = previous_close <= previous_ma20 < close
    crossed_ma50 = np.isfinite(previous_ma50) and previous_close <= previous_ma50 < close
    key_average_breakout = crossed_ma20 or crossed_ma50
    breakout_level = previous_high_20 if closed_above_high else (previous_ma50 if crossed_ma50 else previous_ma20)
    stood_above_breakout = np.isfinite(breakout_level) and close > breakout_level
    above_key_average = close >= previous_ma20 or (np.isfinite(previous_ma50) and close >= previous_ma50)

    score = 50.0
    signal = "量价中性"
    status = "量价关系暂未出现明显特征"
    explanation = "价格与成交量暂未形成强烈共振，继续观察后续确认。"
    risk_flag = False

    if near_high and volume_ratio >= 2.0 and (change_pct < 0 or upper_shadow_ratio >= 0.35):
        score = 20.0
        signal = "高位爆量风险"
        status = "高位放量分歧"
        explanation = "高位出现异常放量，可能代表分歧加大或资金兑现，需提高风险等级。"
        risk_flag = True
    elif change_pct < -0.3 and volume_ratio >= 1.5:
        score = 20.0
        signal = "放量下跌"
        status = "放量下跌"
        explanation = "价格下跌伴随成交量放大，说明抛压较强，短线风险上升。"
        risk_flag = True
    elif intraday_breakout and (not closed_above_high or volume_ratio < 1.5 or upper_shadow_ratio >= 0.35):
        score = 35.0
        signal = "假突破风险"
        status = "突破未站稳"
        explanation = "股价尝试突破但未能有效站稳，存在假突破风险，不宜追高。"
        risk_flag = True
    elif (closed_above_high or key_average_breakout) and volume_ratio >= 1.5 and stood_above_breakout and close_location >= 0.65:
        score = 90.0
        signal = "有效突破"
        status = "放量突破关键位置"
        explanation = "股价放量突破关键位置，趋势确认度提高，可列入买入观察。"
    elif near_high and volume_ratio >= 1.5 and (abs(change_pct) <= 0.8 or upper_shadow_ratio >= 0.35):
        score = 30.0
        signal = "放量滞涨"
        status = "高位放量但价格承接不足"
        explanation = "高位成交量放大但价格未能有效上涨，说明上方抛压较重，存在派发或冲高回落风险。"
        risk_flag = True
    elif near_low and volume_ratio >= 1.5 and abs(change_pct) <= 1.0:
        score = 48.0
        signal = "低位放量分歧"
        status = "低位放量等待方向确认"
        explanation = "价格处于低位区域但成交量明显放大，说明多空分歧加大，可能是资金试探或换手增加，需要等待后续方向确认。"
    elif change_pct > 0.3 and volume_ratio >= 1.5 and close_location >= 0.65:
        score = 85.0
        signal = "放量上涨"
        status = "上涨获得成交量确认"
        explanation = "价格上涨伴随成交量放大，说明上涨得到成交量确认，短线资金参与度提升。"
    elif change_pct < -0.2 and volume_ratio < 1.0 and above_key_average:
        score = 70.0
        signal = "缩量回调"
        status = "缩量回踩关键均线"
        explanation = "价格回调但成交量萎缩，说明抛压暂时不强，属于健康回踩观察。"
    elif change_pct > 0.2 and volume_ratio < 1.0:
        score = 55.0
        signal = "缩量上涨"
        status = "上涨但量能确认不足"
        explanation = "价格上涨但成交量不足，上涨确认度一般，需要等待后续放量确认。"

    return {
        "vpa_score": round(score, 2),
        "vpa_signal": signal,
        "volume_ratio": round(volume_ratio, 2) if np.isfinite(volume_ratio) else np.nan,
        "price_volume_status": status,
        "vpa_explanation": explanation,
        "vpa_risk_flag": risk_flag,
    }
