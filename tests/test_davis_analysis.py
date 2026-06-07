import math

from app.services.davis_analysis import analyze_davis
from conftest import sample_price_frame


def test_davis_missing_fundamentals_is_safe():
    result = analyze_davis(sample_price_frame(), {})
    assert math.isnan(result["davis_score"])
    assert result["davis_status"] == "暂未纳入评分"
    assert "基本面数据未接入" in result["davis_explanation"]
    assert math.isnan(result["earnings_score"])
    assert math.isnan(result["valuation_score"])
    assert math.isnan(result["revision_score"])
    assert result["price_confirmation_score"] >= 0


def test_davis_double_play_with_growth_and_reasonable_valuation():
    result = analyze_davis(
        sample_price_frame(),
        {
            "revenue_growth": 20,
            "eps_growth": 25,
            "net_income_growth": 18,
            "gross_margin_trend": 1,
            "valuation_percentile": 35,
            "analyst_revision": 1,
        },
    )
    assert result["davis_score"] >= 70
    assert result["davis_double_play_flag"]
    assert result["earnings_score"] >= 65
    assert result["valuation_score"] >= 55
