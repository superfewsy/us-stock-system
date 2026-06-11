from __future__ import annotations

import pandas as pd
import streamlit as st

from app.config import ETF_POOL, SEARCH_HISTORY_FILE
from app.services.market_data import load_cached_market_data
from app.services.system_service import analyze_ticker
from app.services.watchlist_service import add_to_watchlist, load_active_watchlist
from app.ui import display_frame
from app.utils.csv_utils import read_csv_compatible
from app.utils.logger import get_logger


logger = get_logger(__name__)


SIGNAL_TABLE_COLUMNS = [
    "symbol", "raw_close", "change_pct", "total_score", "trend_score", "momentum_score",
    "volume_price_score", "davis_score", "risk_score", "signal", "signal_label",
    "signal_strength", "risk_level", "profit_r", "active_stop_loss", "exit_action",
    "exit_sell_pct", "exit_reason", "action_advice", "data_provider", "data_date", "explanation",
]


def render_signal_table(etf: pd.DataFrame, stock: pd.DataFrame) -> None:
    st.subheader("股票与 ETF 信号")
    signals = pd.concat([etf, stock], ignore_index=True) if not etf.empty or not stock.empty else pd.DataFrame()
    if signals.empty:
        st.info("暂无信号。")
        return
    col1, col2, col3 = st.columns(3)
    asset_filter = col1.selectbox("资产类型", ["全部", "ETF", "STOCK"])
    label_filter = col2.selectbox("信号标签", ["全部"] + sorted(signals["signal_label"].dropna().astype(str).unique().tolist()))
    risk_filter = col3.selectbox("风险等级", ["全部", "低", "中", "高"])
    view = signals.copy()
    if asset_filter != "全部":
        view = view[view["asset_type"] == asset_filter]
    if label_filter != "全部":
        view = view[view["signal_label"] == label_filter]
    if risk_filter != "全部":
        view = view[view["risk_level"] == risk_filter]
    view = view.sort_values("total_score", ascending=False)
    st.dataframe(display_frame(view, SIGNAL_TABLE_COLUMNS), width="stretch", hide_index=True)


def _price_chart(ticker: str) -> None:
    frame = load_cached_market_data(ticker)
    if frame is None or frame.empty:
        st.info("暂无可展示的行情缓存。")
        return
    try:
        import plotly.graph_objects as go
        from plotly.subplots import make_subplots
    except Exception:
        st.line_chart(frame.set_index("date")["close"])
        return
    data = frame.copy()
    data["ma20"] = pd.to_numeric(data["close"], errors="coerce").rolling(20).mean()
    data["ma50"] = pd.to_numeric(data["close"], errors="coerce").rolling(50).mean()
    fig = make_subplots(rows=2, cols=1, shared_xaxes=True, row_heights=[0.75, 0.25], vertical_spacing=0.03)
    fig.add_trace(
        go.Candlestick(
            x=data["date"], open=data["open"], high=data["high"], low=data["low"], close=data["close"], name=ticker
        ),
        row=1,
        col=1,
    )
    fig.add_trace(go.Scatter(x=data["date"], y=data["ma20"], name="MA20"), row=1, col=1)
    fig.add_trace(go.Scatter(x=data["date"], y=data["ma50"], name="MA50"), row=1, col=1)
    fig.add_trace(go.Bar(x=data["date"], y=data["volume"], name="成交量"), row=2, col=1)
    fig.update_layout(height=620, xaxis_rangeslider_visible=False, margin=dict(l=10, r=10, t=30, b=10))
    st.plotly_chart(fig, width="stretch")


def render_search(provider: str) -> None:
    st.subheader("股票代码搜索与详情")
    st.caption("搜索单只股票时只计算该股票，不会重算整个股票池。")
    ticker = st.text_input("输入 ticker", placeholder="例如 MU、NVDA、DELL、TSM、QQQ").upper().strip()
    col1, col2, col3, col4 = st.columns([1, 1, 1, 0.8])
    analyze = col1.button("分析股票", width="stretch")
    refresh = col2.button("强制刷新该股票", width="stretch")
    add = col3.button("加入自选池", width="stretch")
    asset_type = col4.selectbox("加入类型", ["STOCK", "ETF"], index=1 if ticker in ETF_POOL else 0)
    st.caption("加入自选池后，该标的会在下次点击“计算新信号”时进入股票或 ETF 信号表。")

    if analyze or refresh:
        try:
            with st.spinner(f"正在分析 {ticker or 'ticker'}..."):
                st.session_state["ticker_analysis"] = analyze_ticker(ticker, provider=provider, force_refresh=refresh)
        except Exception:
            logger.exception("Ticker analysis failed: %s", ticker)
            st.error("股票分析失败，请稍后重试。详细信息已写入日志。")
    if add:
        ok, message = add_to_watchlist(ticker, "从股票搜索页加入", asset_type=asset_type)
        st.session_state["watchlist_feedback"] = ("success" if ok else "info", message)
    feedback = st.session_state.pop("watchlist_feedback", None)
    if feedback:
        getattr(st, feedback[0])(feedback[1])

    result = st.session_state.get("ticker_analysis", pd.DataFrame())
    if result is not None and not result.empty:
        row = result.iloc[0]
        if str(row.get("data_quality")) == "DATA_ERROR":
            st.error(str(row.get("explanation")))
        else:
            metrics = st.columns(6)
            metrics[0].metric("代码", str(row.get("symbol")))
            metrics[1].metric("最新收盘价", f"${float(row.get('raw_close')):,.2f}")
            metrics[2].metric("综合评分", f"{float(row.get('total_score')):.0f}")
            metrics[3].metric("信号标签", str(row.get("signal_label")))
            metrics[4].metric("交易信号", str(row.get("signal")))
            metrics[5].metric("风险等级", str(row.get("risk_level")))
            st.info(str(row.get("explanation")))
            st.success(str(row.get("action_advice")))
            score_cols = st.columns(5)
            score_cols[0].metric("趋势评分", str(row.get("trend_score")))
            score_cols[1].metric("动量评分", str(row.get("momentum_score")))
            score_cols[2].metric("VPA 量价评分", str(row.get("vpa_score")))
            davis_score = row.get("davis_score")
            score_cols[3].metric("Davis 评分", "暂未纳入评分" if pd.isna(davis_score) else str(davis_score))
            score_cols[4].metric("风险评分", str(row.get("risk_score")))
            tabs = st.tabs(["K线与成交量", "量价分析", "戴维斯分析", "风险与数据", "历史变化"])
            with tabs[0]:
                _price_chart(str(row.get("symbol")))
                st.dataframe(
                    display_frame(result, ["trend_status", "rsi14", "macd", "macd_signal", "trend_score", "momentum_score"]),
                    hide_index=True,
                    width="stretch",
                )
            with tabs[1]:
                st.write(str(row.get("vpa_explanation")))
                st.dataframe(display_frame(result, ["vpa_score", "vpa_signal", "volume_ratio", "price_volume_status"]), hide_index=True)
            with tabs[2]:
                if pd.isna(row.get("davis_score")):
                    st.info("基本面数据未接入，当前综合评分未纳入 Davis 模块。")
                st.write(str(row.get("davis_explanation")))
                st.dataframe(
                    display_frame(
                        result,
                        [
                            "davis_score", "davis_status", "earnings_growth_status", "valuation_status",
                            "earnings_score", "valuation_score", "revision_score", "price_confirmation_score",
                        ],
                    ),
                    hide_index=True,
                )
            with tabs[3]:
                st.write(str(row.get("risk_reason")))
                st.dataframe(
                    display_frame(
                        result,
                        [
                            "display_price_type", "indicator_price_type", "vpa_price_type", "data_provider",
                            "data_date", "price_updated_at", "is_stale", "quote_delay_note", "atr",
                            "initial_stop_loss", "trailing_stop_loss", "active_stop_loss",
                            "take_profit_1", "take_profit_2", "take_profit_3", "profit_r",
                            "exit_action", "exit_sell_pct", "exit_reason",
                        ],
                    ),
                    hide_index=True,
                    width="stretch",
                )
                st.caption("说明：本系统不是实时行情，价格以券商成交系统为准。")
            with tabs[4]:
                history = read_csv_compatible(SEARCH_HISTORY_FILE)
                if not history.empty:
                    history = history[history["symbol"].astype(str) == str(row.get("symbol"))]
                st.dataframe(display_frame(history.tail(20)), width="stretch", hide_index=True)

    with st.expander("自选池"):
        active_watchlist = load_active_watchlist()
        if active_watchlist.empty:
            st.info("自选池为空。")
        else:
            st.dataframe(display_frame(active_watchlist), width="stretch", hide_index=True)
