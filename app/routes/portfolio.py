from __future__ import annotations

from typing import Any

import pandas as pd
import streamlit as st

from app.config import TICKER_NAMES
from app.services.portfolio_service import (
    PORTFOLIO_COLUMNS,
    add_position,
    append_import_journal,
    build_operational_portfolio,
    delete_position,
    load_cash,
    load_positions,
    portfolio_summary,
    save_cash,
    save_positions,
    update_position,
)
from app.services.upload_service import load_uploaded_positions_csv, preview_validation_errors
from app.utils.logger import get_logger


logger = get_logger(__name__)


def _number(value: Any, default: float = 0.0) -> float:
    number = pd.to_numeric(pd.Series([value]), errors="coerce").iloc[0]
    return float(number) if pd.notna(number) else float(default)


def _text(value: Any, default: str = "") -> str:
    return default if value is None or pd.isna(value) or str(value).strip() in {"", "nan", "None"} else str(value)


def _boolean(value: Any) -> bool:
    if isinstance(value, str):
        return value.strip().lower() in {"1", "true", "yes", "y"}
    return bool(value) if value is not None and not pd.isna(value) else False


def _portfolio_columns_only(frame: pd.DataFrame) -> pd.DataFrame:
    return frame[[column for column in PORTFOLIO_COLUMNS if column in frame.columns]].copy()


def _save_refreshed(positions: pd.DataFrame, signals: pd.DataFrame, source: str) -> object:
    refreshed = build_operational_portfolio(positions, signals)
    _, backup = save_positions(_portfolio_columns_only(refreshed), source=source)
    return backup


def _render_position_card(
    row: pd.Series,
    stored_positions: pd.DataFrame,
    signals: pd.DataFrame,
) -> None:
    symbol = str(row.get("symbol", "")).upper()
    name = TICKER_NAMES.get(symbol, "")
    stored_rows = stored_positions[stored_positions["symbol"].astype(str).str.upper() == symbol]
    stored = stored_rows.iloc[0] if not stored_rows.empty else row
    exit_action = _text(row.get("exit_action"), "HOLD")

    with st.container(border=True):
        title_col, signal_col, delete_col = st.columns([3, 2, 1])
        title_col.markdown(f"### {symbol} · {name or row.get('asset_type', '')}")
        signal_col.markdown(f"**当前信号：{_text(row.get('signal'), 'NO_SIGNAL')}**")
        if delete_col.button("删除持仓", key=f"delete_{symbol}", width="stretch"):
            st.session_state["pending_delete_symbol"] = symbol

        metrics = st.columns(6)
        metrics[0].metric("数量", f"{_number(row.get('quantity')):,.4f}")
        metrics[1].metric("持仓成本", f"${_number(row.get('avg_cost')):,.3f}")
        metrics[2].metric("当前参考价", f"${_number(row.get('current_price')):,.2f}")
        metrics[3].metric("持仓市值", f"${_number(row.get('market_value')):,.2f}")
        metrics[4].metric("浮动盈亏", f"${_number(row.get('unrealized_pnl')):,.2f}", f"{_number(row.get('unrealized_pnl_pct')):.2f}%")
        metrics[5].metric("当前 R 倍数", f"{_number(row.get('profit_r')):.2f}R")

        risk_metrics = st.columns(6)
        risk_metrics[0].metric("ATR", f"${_number(row.get('atr')):,.2f}")
        risk_metrics[1].metric("初始止损", f"${_number(row.get('initial_stop_loss')):,.2f}")
        risk_metrics[2].metric(
            "动态止损",
            f"${_number(row.get('trailing_stop_loss')):,.2f}" if pd.notna(row.get("trailing_stop_loss")) else "未启动",
        )
        risk_metrics[3].metric("有效止损", f"${_number(row.get('active_stop_loss')):,.2f}")
        risk_metrics[4].metric("风控动作", exit_action)
        risk_metrics[5].metric("建议卖出比例", f"{_number(row.get('exit_sell_pct')) * 100:.0f}%")

        take_profit = st.columns(3)
        for index, field in enumerate(["take_profit_1", "take_profit_2", "take_profit_3"], start=1):
            take_profit[index - 1].metric(
                f"止盈 {index}",
                f"${_number(row.get(field)):,.2f}",
                "已确认" if _boolean(row.get(f"tp{index}_done")) else "未确认",
            )

        risk_text = f"{exit_action} ｜ {_text(row.get('exit_reason'), '未触发退出条件')}"
        if exit_action == "SELL_ALL":
            st.error(risk_text)
        elif exit_action.startswith("TAKE_PROFIT_"):
            st.warning(risk_text)
        else:
            st.info(risk_text)
        st.caption(f"操作建议：{_text(row.get('action_advice'), '等待最新信号。')}")

        if exit_action in {"TAKE_PROFIT_1", "TAKE_PROFIT_2", "TAKE_PROFIT_3"}:
            stage = {"TAKE_PROFIT_1": "tp1_done", "TAKE_PROFIT_2": "tp2_done", "TAKE_PROFIT_3": "tp3_done"}[exit_action]
            if st.button(f"确认已执行 {exit_action}", key=f"confirm_{exit_action}_{symbol}", width="stretch"):
                updated = update_position(stored_positions, symbol, **{stage: True})
                backup = _save_refreshed(updated, signals, "take_profit_confirmation")
                st.session_state["portfolio_notice"] = f"已确认 {symbol} 的 {exit_action}。旧持仓备份：{backup or '无旧文件'}。"
                st.rerun()

        if st.session_state.get("pending_delete_symbol") == symbol:
            st.warning(f"确认删除 {symbol}？保存前会自动备份旧持仓文件。")
            confirm_col, cancel_col = st.columns(2)
            if confirm_col.button("确认删除", key=f"confirm_delete_{symbol}", type="primary", width="stretch"):
                remaining = delete_position(stored_positions, symbol)
                backup = _save_refreshed(remaining, signals, "manual_delete")
                st.session_state.pop("pending_delete_symbol", None)
                st.session_state["portfolio_notice"] = f"已删除 {symbol}。旧持仓备份：{backup or '无旧文件'}。"
                st.rerun()
            if cancel_col.button("取消", key=f"cancel_delete_{symbol}", width="stretch"):
                st.session_state.pop("pending_delete_symbol", None)
                st.rerun()

        with st.expander(f"编辑 {symbol} 持仓"):
            with st.form(f"edit_{symbol}"):
                edit_cols = st.columns(3)
                quantity = edit_cols[0].number_input(
                    "持仓数量", min_value=0.0001, value=_number(stored.get("quantity"), 0.0001), step=0.1, format="%.4f"
                )
                avg_cost = edit_cols[1].number_input(
                    "持仓成本", min_value=0.0001, value=_number(stored.get("avg_cost"), 0.0001), step=1.0, format="%.4f"
                )
                entry_date = edit_cols[2].text_input("建仓日期", value=_text(stored.get("entry_date")))
                note = st.text_input("备注", value=_text(stored.get("note")))
                submitted = st.form_submit_button("保存此持仓", type="primary", width="stretch")
            if submitted:
                try:
                    updated = update_position(
                        stored_positions,
                        symbol,
                        quantity=quantity,
                        avg_cost=avg_cost,
                        entry_date=entry_date,
                        note=note,
                    )
                    backup = _save_refreshed(updated, signals, "manual_edit")
                    st.session_state["portfolio_notice"] = f"已更新 {symbol}。旧持仓备份：{backup or '无旧文件'}。"
                    st.rerun()
                except Exception as exc:
                    st.error(str(exc))


def render(signals: pd.DataFrame) -> None:
    st.subheader("持仓管理")
    notice = st.session_state.pop("portfolio_notice", "")
    if notice:
        st.success(notice)

    stored_positions = load_positions()
    positions = build_operational_portfolio(stored_positions, signals)
    summary = portfolio_summary(positions)
    cols = st.columns(5)
    cols[0].metric("持仓市值", f"${summary['market_value']:,.2f}")
    cols[1].metric("现金", f"${summary['cash']:,.2f}")
    cols[2].metric("总盈亏", f"${summary['total_pnl']:,.2f}")
    cols[3].metric("持仓数量", int(summary["position_count"]))
    cols[4].metric("最大单一仓位", f"{summary['largest_position_pct']:.1f}%")

    with st.expander("添加新持仓", expanded=True):
        with st.form("add_position_form", clear_on_submit=True):
            add_cols = st.columns(4)
            symbol = add_cols[0].text_input("股票代码", placeholder="例如 AMD")
            quantity = add_cols[1].number_input("持仓数量", min_value=0.0, value=0.0, step=0.1, format="%.4f")
            avg_cost = add_cols[2].number_input("持仓成本", min_value=0.0, value=0.0, step=1.0, format="%.4f")
            entry_date = add_cols[3].text_input("建仓日期（可选）", placeholder="YYYY-MM-DD")
            note = st.text_input("备注（可选）")
            submitted = st.form_submit_button("添加到持仓池", type="primary", width="stretch")
        if submitted:
            try:
                added = add_position(stored_positions, symbol, quantity, avg_cost, entry_date, note)
                backup = _save_refreshed(added, signals, "manual_add")
                st.session_state["portfolio_notice"] = f"已添加 {str(symbol).upper()}。旧持仓备份：{backup or '无旧文件'}。"
                st.rerun()
            except Exception as exc:
                st.error(str(exc))

    st.markdown("#### 我的持仓")
    st.caption("每只持仓均可独立编辑或删除；ATR 风控价格由统一模块自动计算，系统不会自动下单。")
    if positions.empty:
        st.info("当前没有持仓，请使用上方表单添加。")
    for _, row in positions.iterrows():
        _render_position_card(row, stored_positions, signals)

    cash_cols = st.columns([4, 1])
    cash = cash_cols[0].number_input("账户现金", min_value=0.0, value=float(load_cash()), step=100.0)
    if cash_cols[1].button("保存现金", width="stretch"):
        save_cash(cash)
        st.success("账户现金已保存。")

    with st.expander("ATR 动态止损与分批止盈算法说明"):
        st.markdown(
            """
            - **初始止损**：`max(持仓成本 - 2.2 × ATR, 持仓成本 × 92%)`。
            - **风险单位 R**：`持仓成本 - 初始止损`。
            - **止盈 1 / 2 / 3**：`1.5R / 2.5R / 4R`，建议卖出 `30% / 30% / 20%`。
            - 盈利达到 1R 后启动动态止损：`持仓后最高价 - 2.8 × ATR`。
            - 有效止损取初始止损与动态止损中的较高值，且只能上移。
            - 所有退出动作均需人工确认，系统不会自动下单。
            """
        )

    st.divider()
    with st.expander("CSV 持仓导入"):
        uploaded_csv = st.file_uploader("上传持仓 CSV", type=["csv"])
        if uploaded_csv and st.button("读取 CSV"):
            try:
                st.session_state["position_import_preview"] = load_uploaded_positions_csv(uploaded_csv)
            except Exception as exc:
                st.error(str(exc))
        preview = st.session_state.get("position_import_preview")
        if isinstance(preview, pd.DataFrame) and not preview.empty:
            preview_edited = st.data_editor(preview, width="stretch", hide_index=True, num_rows="dynamic", key="position_import_editor")
            sync_journal = st.checkbox("同时向 trading_journal.csv 追加持仓导入记录")
            if st.button("确认覆盖持仓 CSV", type="primary"):
                errors = preview_validation_errors(preview_edited)
                if errors:
                    st.error("仍有字段需要补充，未写入持仓 CSV：\n\n" + "\n\n".join(errors))
                    return
                saved, backup = save_positions(_portfolio_columns_only(preview_edited), source="csv_import")
                if sync_journal:
                    append_import_journal(saved, "csv_import")
                st.success(f"已确认写入 {len(saved)} 条持仓。旧文件备份：{backup or '无旧文件'}")
