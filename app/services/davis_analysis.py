from __future__ import annotations

from typing import Any

import numpy as np
import pandas as pd


DAVIS_FIELDS = [
    "revenue_growth",
    "eps_growth",
    "net_income_growth",
    "gross_margin_trend",
    "pe_ratio",
    "ps_ratio",
    "forward_pe",
    "valuation_percentile",
    "analyst_revision",
]

DAVIS_SCORE_FIELDS = [
    "earnings_score",
    "valuation_score",
    "revision_score",
    "price_confirmation_score",
]


def _number(value: Any) -> float:
    try:
        result = float(value)
    except (TypeError, ValueError):
        return np.nan
    return result if np.isfinite(result) else np.nan


def _average(values: list[float]) -> float:
    available = [value for value in values if np.isfinite(value)]
    return float(np.mean(available)) if available else np.nan


def _price_confirmation(price_frame: pd.DataFrame | None) -> tuple[float, bool, bool, bool]:
    if price_frame is None or len(price_frame) < 50:
        return np.nan, False, False, False
    close = pd.to_numeric(price_frame["close"], errors="coerce").dropna()
    volume = pd.to_numeric(price_frame["volume"], errors="coerce").dropna()
    if len(close) < 50:
        return np.nan, False, False, False
    ma20 = close.iloc[-20:].mean()
    ma50 = close.iloc[-50:].mean()
    trend_improving = close.iloc[-1] > ma20 > ma50
    trend_weak = close.iloc[-1] < ma20 < ma50
    volume_down = False
    if len(volume) >= 21 and len(close) >= 2:
        previous_volume_ma20 = volume.iloc[-21:-1].mean()
        volume_down = close.iloc[-1] < close.iloc[-2] and volume.iloc[-1] > previous_volume_ma20 * 1.5
    score = 75.0 if trend_improving else (25.0 if trend_weak else 50.0)
    if volume_down:
        score = max(0.0, score - 20.0)
    return score, trend_improving, trend_weak, volume_down


def analyze_davis(
    price_frame: pd.DataFrame | None,
    fundamentals: dict[str, Any] | None = None,
) -> dict[str, Any]:
    fundamentals = fundamentals or {}
    available = {key: _number(fundamentals.get(key)) for key in DAVIS_FIELDS}
    has_fundamentals = any(np.isfinite(value) for value in available.values())
    price_confirmation_score, trend_improving, trend_weak, volume_down = _price_confirmation(price_frame)
    if not has_fundamentals:
        return {
            "davis_score": np.nan,
            "davis_status": "暂未纳入评分",
            "earnings_growth_status": "数据不足",
            "valuation_status": "数据不足",
            "earnings_score": np.nan,
            "valuation_score": np.nan,
            "revision_score": np.nan,
            "price_confirmation_score": price_confirmation_score,
            "davis_double_play_flag": False,
            "davis_double_kill_flag": False,
            "davis_explanation": "基本面数据未接入，当前综合评分未纳入 Davis 模块。",
        }

    growth_values = [
        available["revenue_growth"],
        available["eps_growth"],
        available["net_income_growth"],
    ]
    positive_growth = sum(value > 10 for value in growth_values if np.isfinite(value))
    negative_growth = sum(value < 0 for value in growth_values if np.isfinite(value))
    has_growth = any(np.isfinite(value) for value in growth_values) or np.isfinite(available["gross_margin_trend"])
    earnings_score = 50.0 + positive_growth * 12 - negative_growth * 15 if has_growth else np.nan
    margin = available["gross_margin_trend"]
    if np.isfinite(margin):
        earnings_score += 10 if margin > 0 else -10
    if np.isfinite(earnings_score):
        earnings_score = max(0.0, min(100.0, earnings_score))

    valuation_percentile = available["valuation_percentile"]
    valuation_inputs = [
        available["pe_ratio"],
        available["ps_ratio"],
        available["forward_pe"],
        valuation_percentile,
    ]
    valuation_score = 50.0 if any(np.isfinite(value) for value in valuation_inputs) else np.nan
    if np.isfinite(valuation_percentile):
        if valuation_percentile <= 40:
            valuation_score = 75.0
        elif valuation_percentile >= 80:
            valuation_score = 25.0

    analyst_revision = available["analyst_revision"]
    revision_score = 75.0 if analyst_revision > 0 else (25.0 if analyst_revision < 0 else 50.0)
    if not np.isfinite(analyst_revision):
        revision_score = np.nan

    score = _average([earnings_score, valuation_score, revision_score, price_confirmation_score])
    score = max(0.0, min(100.0, score)) if np.isfinite(score) else np.nan
    high_valuation = np.isfinite(valuation_percentile) and valuation_percentile >= 80
    double_play = (
        np.isfinite(earnings_score)
        and earnings_score >= 65
        and np.isfinite(valuation_score)
        and valuation_score >= 55
        and (trend_improving or score >= 70)
    )
    double_kill = negative_growth >= 1 and (high_valuation or trend_weak or volume_down)

    if double_kill:
        status = "戴维斯双杀风险观察"
        explanation = "当前盈利增速放缓，估值仍处高位或价格趋势转弱，存在戴维斯双杀风险。"
    elif double_play:
        status = "戴维斯双击潜力观察"
        explanation = "公司盈利增速改善，同时估值处于合理区间，价格趋势也开始确认，具备潜在戴维斯双击观察条件。"
    else:
        status = "戴维斯条件中性"
        explanation = "盈利增长与估值暂未形成明显双击或双杀共振，继续观察后续变化。"

    earnings_status = "改善" if positive_growth >= 2 else ("放缓" if negative_growth else "中性")
    if not np.isfinite(valuation_percentile):
        valuation_status = "数据不足"
    elif valuation_percentile <= 40:
        valuation_status = "相对合理或偏低"
    elif valuation_percentile >= 80:
        valuation_status = "相对偏高"
    else:
        valuation_status = "中性"

    return {
        "davis_score": round(score, 2),
        "davis_status": status,
        "earnings_growth_status": earnings_status,
        "valuation_status": valuation_status,
        "earnings_score": round(earnings_score, 2) if np.isfinite(earnings_score) else np.nan,
        "valuation_score": round(valuation_score, 2) if np.isfinite(valuation_score) else np.nan,
        "revision_score": round(revision_score, 2) if np.isfinite(revision_score) else np.nan,
        "price_confirmation_score": round(price_confirmation_score, 2) if np.isfinite(price_confirmation_score) else np.nan,
        "davis_double_play_flag": double_play,
        "davis_double_kill_flag": double_kill,
        "davis_explanation": explanation,
    }
