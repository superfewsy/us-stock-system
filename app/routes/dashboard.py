from __future__ import annotations

import pandas as pd
import streamlit as st

from app.config import QUOTE_NOTE, RESEARCH_NOTICE
from app.services.portfolio_service import load_positions, portfolio_summary, update_positions_with_signals
from app.ui import display_frame


def render(etf: pd.DataFrame, stock: pd.DataFrame) -> None:
    signals = pd.concat([etf, stock], ignore_index=True) if not etf.empty or not stock.empty else pd.DataFrame()
    positions = update_positions_with_signals(load_positions(), signals)
    summary = portfolio_summary(positions)
    strong_count = int((signals.get("signal") == "BUY").sum()) if not signals.empty else 0
    high_risk_count = int((signals.get("risk_level") == "高").sum()) if not signals.empty else 0
    exit_checks = int(positions.get("exit_action", pd.Series(dtype=str)).astype(str).ne("HOLD").sum()) if not positions.empty else 0
    today_pnl = 0.0
    if not positions.empty and not signals.empty:
        daily = signals[["symbol", "change_pct"]].copy()
        merged = positions.merge(daily, on="symbol", how="left")
        values = pd.to_numeric(merged["market_value"], errors="coerce").fillna(0)
        changes = pd.to_numeric(merged["change_pct"], errors="coerce").fillna(0)
        today_pnl = float((values * changes / (100 + changes).replace(0, pd.NA)).fillna(0).sum())
    updated_at = ""
    if not signals.empty and "generated_at" in signals:
        updated_at = str(signals["generated_at"].dropna().max())

    st.subheader("Dashboard")
    columns = st.columns(6)
    columns[0].metric("总资产", f"${summary['total_assets']:,.2f}")
    columns[1].metric("今日盈亏估算", f"${today_pnl:,.2f}")
    columns[2].metric("总盈亏", f"${summary['total_pnl']:,.2f}")
    columns[3].metric("当前持仓", int(summary["position_count"]))
    columns[4].metric("买入观察标的", strong_count)
    columns[5].metric("高风险标的", high_risk_count)
    st.caption(f"统一 ATR 风控检查：{exit_checks} 条；最近更新时间：{updated_at or '暂无'}")

    left, right = st.columns([1.5, 1])
    with left:
        st.markdown("#### 核心观察清单")
        if signals.empty:
            st.info("暂无信号，请点击侧边栏的“计算新信号”。")
        else:
            focus = signals.sort_values("total_score", ascending=False).head(8)
            st.dataframe(
                display_frame(
                    focus,
                    [
                        "symbol", "signal", "signal_label", "raw_close", "total_score", "risk_level",
                        "profit_r", "active_stop_loss", "exit_action", "exit_reason", "action_advice", "data_date",
                    ],
                ),
                width="stretch",
                hide_index=True,
            )
    with right:
        st.markdown("#### 数据与风险说明")
        st.info(QUOTE_NOTE)
        st.caption(RESEARCH_NOTICE)
