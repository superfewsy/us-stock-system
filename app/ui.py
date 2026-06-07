from __future__ import annotations

import pandas as pd


DISPLAY_NAMES = {
    "symbol": "代码",
    "asset_type": "类型",
    "name": "名称",
    "signal": "交易信号",
    "signal_label": "信号标签",
    "signal_strength": "信号强度",
    "raw_close": "最新收盘价",
    "change_pct": "日涨跌幅 %",
    "total_score": "综合评分",
    "trend_score": "趋势评分",
    "momentum_score": "动量评分",
    "volume_price_score": "量价评分",
    "davis_score": "戴维斯评分",
    "earnings_score": "盈利增长评分",
    "valuation_score": "估值评分",
    "revision_score": "预期修正评分",
    "price_confirmation_score": "价格趋势确认评分",
    "risk_score": "风险健康分",
    "risk_level": "风险等级",
    "trend_status": "趋势状态",
    "vpa_signal": "VPA 信号",
    "price_volume_status": "量价状态",
    "davis_status": "戴维斯状态",
    "explanation": "信号解释",
    "data_provider": "数据源",
    "data_date": "价格日期",
    "price_type": "价格类型",
    "display_price_type": "展示价格口径",
    "indicator_price_type": "技术指标价格口径",
    "vpa_price_type": "VPA 价格口径",
    "quote_delay_note": "行情说明",
    "price_updated_at": "价格更新时间",
    "is_stale": "是否旧缓存",
    "data_quality": "数据状态",
    "quantity": "持仓数量",
    "avg_cost": "成本价",
    "current_price": "当前参考价",
    "market_value": "市值",
    "unrealized_pnl": "盈亏金额",
    "unrealized_pnl_pct": "盈亏比例 %",
    "position_weight_pct": "仓位占比 %",
    "entry_date": "建仓日期",
    "highest_price": "持仓后最高价",
    "atr": "ATR",
    "initial_stop_loss": "初始止损",
    "trailing_stop_loss": "动态止损",
    "active_stop_loss": "有效止损",
    "risk_per_share": "每股风险",
    "profit_r": "当前 R 倍数",
    "unrealized_return_pct": "浮盈浮亏 %",
    "take_profit_1": "止盈 1",
    "take_profit_2": "止盈 2",
    "take_profit_3": "止盈 3",
    "trailing_activated": "动态止损已启动",
    "exit_action": "风控动作",
    "exit_sell_pct": "建议卖出比例",
    "exit_reason": "风控原因",
    "tp1_done": "止盈 1 已执行",
    "tp2_done": "止盈 2 已执行",
    "tp3_done": "止盈 3 已执行",
    "should_close": "待人工清仓",
    "source": "数据来源",
    "updated_at": "更新时间",
    "note": "备注",
    "action_advice": "操作建议",
    "risk_reason": "风险提示",
}


def display_frame(frame: pd.DataFrame | None, columns: list[str] | None = None) -> pd.DataFrame:
    if frame is None or frame.empty:
        return pd.DataFrame()
    output = frame.copy()
    if columns:
        for column in columns:
            if column not in output.columns:
                output[column] = pd.NA
        output = output[columns]
    if "davis_score" in output.columns:
        output["davis_score"] = output["davis_score"].where(output["davis_score"].notna(), "暂未纳入评分")
    for column in ["earnings_score", "valuation_score", "revision_score", "price_confirmation_score"]:
        if column in output.columns:
            output[column] = output[column].where(output[column].notna(), "数据不足")
    return output.rename(columns=DISPLAY_NAMES)
