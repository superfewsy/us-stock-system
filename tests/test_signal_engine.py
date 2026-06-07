from app.services.market_data import MarketDataResult
from app.services.signal_engine import SIGNAL_COLUMNS, _combined_score, _label, analyze_market_result
from conftest import sample_price_frame


def test_signal_engine_dynamic_weight_without_davis():
    result = analyze_market_result(MarketDataResult(ticker="NVDA", frame=sample_price_frame(), provider="mock"))
    assert result["davis_status"] == "暂未纳入评分"
    assert 0 <= result["total_score"] <= 100
    assert result["signal"] in {"BUY", "SELL", "HOLD", "WATCH"}
    assert result["explanation"]


def test_signal_schema_keeps_legacy_and_new_fields():
    for column in [
        "signal", "stock_score", "raw_close", "total_score", "vpa_score", "davis_score", "risk_score",
        "display_price_type", "indicator_price_type", "vpa_price_type", "quote_delay_note",
        "atr", "initial_stop_loss", "active_stop_loss", "take_profit_1", "exit_action",
    ]:
        assert column in SIGNAL_COLUMNS


def test_signal_labels_keep_personal_trade_assistance_actions():
    technical = {"trend_status": "趋势改善并保持强势"}
    vpa = {"vpa_risk_flag": False}
    assert _label(82, 75, technical, vpa) == ("强买入观察", "强", "BUY")
    assert _label(68, 70, technical, vpa) == ("买入观察", "中强", "BUY")
    assert _label(55, 70, technical, vpa)[2] == "HOLD"
    assert _label(40, 70, technical, vpa)[2] == "WATCH"
    assert _label(90, 30, technical, vpa)[2] == "SELL"


def test_risk_weight_is_increased_when_davis_is_missing():
    technical = {"trend_score": 100, "momentum_score": 100}
    vpa = {"vpa_score": 100}
    no_davis = {"davis_score": float("nan")}
    assert _combined_score(technical, vpa, no_davis, 0) == 75


def test_signal_engine_calculates_atr_from_market_data():
    result = analyze_market_result(MarketDataResult(ticker="NVDA", frame=sample_price_frame(), provider="mock"))
    assert result["atr"] > 0
