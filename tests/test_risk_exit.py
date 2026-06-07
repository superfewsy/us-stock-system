import pandas as pd
from pathlib import Path

from app.services.portfolio_service import update_position_exit_state
from app.services.risk_exit import calculate_atr, calculate_exit_plan


def test_initial_stop_loss_and_atr_fallback():
    plan = calculate_exit_plan("NVDA", 100, 100, 100, None)
    assert plan["atr"] == 3
    assert plan["initial_stop_loss"] < 100
    assert plan["active_stop_loss"] == plan["initial_stop_loss"]
    assert plan["action"] == "HOLD"


def test_take_profit_does_not_repeat_after_manual_confirmation():
    plan = calculate_exit_plan("NVDA", 100, 112, 112, 3)
    confirmed = update_position_exit_state({"tp1_done": False}, plan, mark_take_profit_done=True)
    assert confirmed["tp1_done"] is True
    repeated = calculate_exit_plan("NVDA", 100, 112, 112, 3, tp1_done=True)
    assert repeated["action"] != "TAKE_PROFIT_1"


def test_trailing_stop_never_moves_down_and_sell_all_is_manual_state():
    plan = calculate_exit_plan("NVDA", 100, 112, 130, 3, previous_trailing_stop_loss=120)
    state = update_position_exit_state({"trailing_stop_loss": 122}, plan)
    assert state["trailing_stop_loss"] >= 122
    assert state["should_close"] is True


def test_calculate_atr_from_ohlc():
    frame = pd.DataFrame(
        [{"high": 102 + index, "low": 98 + index, "close": 100 + index} for index in range(20)]
    )
    assert calculate_atr(frame) is not None


def test_services_use_only_unified_exit_calculation():
    portfolio_source = Path("app/services/portfolio_service.py").read_text(encoding="utf-8")
    signal_source = Path("app/services/signal_engine.py").read_text(encoding="utf-8")
    route_source = Path("app/routes/portfolio.py").read_text(encoding="utf-8")
    assert "calculate_exit_plan(" in portfolio_source
    assert "calculate_atr(" in signal_source
    assert "_default_fixed_stop_pct" not in portfolio_source
    assert "trailing_take_profit" not in portfolio_source
    assert "固定止损参考价" not in route_source
