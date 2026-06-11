import pandas as pd

from app.services import portfolio_service
from app.services.portfolio_service import (
    add_position,
    apply_exit_plans,
    build_operational_portfolio,
    delete_position,
    normalize_positions,
    update_position,
)
from app.services.upload_service import parse_positions_from_text, preview_validation_errors


def test_screenshot_parse_requires_confirmation_layer_only():
    preview = parse_positions_from_text("NVDA.US 1814.71 8.5948 211.140 232.698")
    assert preview["symbol"].iloc[0] == "NVDA"
    assert preview["quantity"].iloc[0] == 8.5948
    assert "raw_line" in preview.columns
    assert "confidence" in preview.columns


def test_old_portfolio_field_names_are_accepted():
    result = normalize_positions(pd.DataFrame([{"symbol": "QQQ", "shares": 2, "cost_price": 400, "latest_price": 450}]))
    assert result["quantity"].iloc[0] == 2
    assert result["avg_cost"].iloc[0] == 400


def test_incomplete_ocr_row_stays_in_preview_and_blacklist_is_ignored():
    preview = parse_positions_from_text("TOTAL 9999\nMU 10")
    assert len(preview) == 1
    assert preview["symbol"].iloc[0] == "MU"
    assert "字段识别不完整" in preview["parse_warning"].iloc[0]
    assert preview_validation_errors(preview)


def test_portfolio_save_creates_backup(monkeypatch, tmp_path):
    positions_file = tmp_path / "portfolio_positions.csv"
    positions_file.write_text("symbol,quantity,avg_cost\nQQQ,1,400\n", encoding="utf-8-sig")
    monkeypatch.setattr(portfolio_service, "POSITIONS_FILE", positions_file)
    saved, backup = portfolio_service.save_positions(
        pd.DataFrame([{"symbol": "QQQ", "quantity": 2, "avg_cost": 410}])
    )
    assert len(saved) == 1
    assert backup is not None and backup.exists()


def test_operational_portfolio_uses_signal_price_and_calculates_profit():
    positions = pd.DataFrame([{"symbol": "NVDA", "quantity": 2, "avg_cost": 100, "asset_type": "STOCK"}])
    signals = pd.DataFrame([{"symbol": "NVDA", "raw_close": 120, "signal": "HOLD"}])
    result = build_operational_portfolio(positions, signals)
    assert result["current_price"].iloc[0] == 120
    assert result["market_value"].iloc[0] == 240
    assert result["unrealized_pnl"].iloc[0] == 40
    assert result["unrealized_pnl_pct"].iloc[0] == 20


def test_portfolio_uses_unified_atr_exit_plan():
    result = apply_exit_plans(
        pd.DataFrame(
            [
                {
                    "symbol": "NVDA",
                    "asset_type": "STOCK",
                    "avg_cost": 100,
                    "current_price": 112,
                    "highest_price": 130,
                    "atr": 3,
                }
            ]
        )
    )
    assert result["initial_stop_loss"].iloc[0] == 93.4
    assert result["trailing_stop_loss"].iloc[0] == 121.6
    assert result["exit_action"].iloc[0] == "SELL_ALL"


def test_card_portfolio_add_update_delete_helpers():
    positions = pd.DataFrame()
    positions = add_position(positions, "amd", 2, 100, entry_date="2026.6.8")
    assert positions["symbol"].iloc[0] == "AMD"
    assert positions["entry_date"].iloc[0] == "2026-06-08"
    assert positions["entry_date"].dtype == object
    positions = update_position(positions, "AMD", quantity=3, avg_cost=110)
    assert positions["quantity"].iloc[0] == 3
    assert positions["avg_cost"].iloc[0] == 110
    assert delete_position(positions, "AMD").empty


def test_exit_actions_are_text_and_exit_prices_are_numeric():
    result = apply_exit_plans(
        pd.DataFrame(
            [{"symbol": "NVDA", "avg_cost": 100, "current_price": 90, "highest_price": 105, "atr": 3}]
        )
    )
    assert result["exit_action"].iloc[0] == "SELL_ALL"
    assert result["exit_action"].dtype == object
    assert pd.api.types.is_numeric_dtype(result["active_stop_loss"])
    assert pd.api.types.is_numeric_dtype(result["exit_sell_pct"])
