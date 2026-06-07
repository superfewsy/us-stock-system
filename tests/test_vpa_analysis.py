from app.services.vpa_analysis import analyze_vpa
from conftest import sample_price_frame
import pandas as pd


def test_vpa_outputs_structured_explanation():
    result = analyze_vpa(sample_price_frame(volume_spike=True))
    assert 0 <= result["vpa_score"] <= 100
    assert result["vpa_signal"]
    assert result["vpa_explanation"]
    assert "volume_ratio" in result


def test_vpa_data_shortage_does_not_crash():
    result = analyze_vpa(sample_price_frame().head(5))
    assert result["vpa_signal"] == "数据不足"


def test_vpa_volume_ratio_uses_previous_20_days_only():
    frame = sample_price_frame().tail(21).copy()
    frame.loc[:, "volume"] = 100
    frame.loc[frame.index[-1], "volume"] = 200
    result = analyze_vpa(frame)
    assert result["volume_ratio"] == 2.0


def test_vpa_breakout_uses_previous_high_not_todays_high():
    frame = sample_price_frame().tail(21).copy()
    prior_high = pd.to_numeric(frame.iloc[:-1]["high"]).max()
    index = frame.index[-1]
    frame.loc[index, ["open", "low", "close", "high", "volume"]] = [
        prior_high,
        prior_high - 0.5,
        prior_high + 1.5,
        prior_high + 2,
        2_000_000,
    ]
    result = analyze_vpa(frame)
    assert result["vpa_signal"] == "有效突破"
