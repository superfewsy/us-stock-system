from __future__ import annotations

import pandas as pd
import streamlit as st

from app.config import QUOTE_NOTE, RESEARCH_NOTICE, SYSTEM_NAME, TRADE_ASSISTANT_NOTICE, settings
from app.routes import dashboard, portfolio, settings as settings_page, signals
from app.services.system_service import load_existing_signals
from app.services.task_service import start_full_signal_task, task_snapshot
from app.utils.logger import get_logger


logger = get_logger(__name__)


st.set_page_config(page_title=SYSTEM_NAME, layout="wide")

st.markdown(
    """
    <style>
    .block-container { padding-top: 1.2rem; padding-bottom: 3rem; }
    div[data-testid="stMetric"] {
      border: 1px solid #263244; border-radius: 12px; padding: 12px;
      background: linear-gradient(145deg, rgba(30,41,59,.70), rgba(15,23,42,.70));
    }
    [data-testid="stDataFrame"] { border: 1px solid #263244; border-radius: 10px; }
    </style>
    """,
    unsafe_allow_html=True,
)


def require_password() -> None:
    if not settings.app_password or st.session_state.get("password_ok"):
        return
    st.title(SYSTEM_NAME)
    value = st.text_input("访问密码", type="password")
    if st.button("进入", type="primary"):
        if value == settings.app_password:
            st.session_state["password_ok"] = True
            st.rerun()
        st.error("密码错误。")
    st.stop()


def load_signals_into_state() -> None:
    etf, stock = load_existing_signals()
    st.session_state["etf_signals"] = etf
    st.session_state["stock_signals"] = stock


def start_calculation(provider: str, force_refresh: bool) -> None:
    started, message = start_full_signal_task(provider, force_refresh)
    if started:
        st.sidebar.success(message)
    else:
        st.sidebar.info(message)


@st.fragment(run_every="1s")
def render_task_monitor() -> None:
    snapshot = task_snapshot()
    if snapshot["status"] == "running":
        total = max(int(snapshot["total"]), 1)
        st.progress(int(snapshot["current"]) / total, text=snapshot["message"])
        st.caption(f"已完成 {snapshot['current']}/{snapshot['total'] or '?'} | 当前标的：{snapshot['ticker'] or '准备中'}")
    elif snapshot["status"] == "completed":
        completion = snapshot["finished_at"]
        st.success(snapshot["message"])
        if snapshot["errors"]:
            st.warning("部分标的使用旧缓存或未更新。")
            with st.expander("查看错误和数据更新提示"):
                for error in snapshot["errors"]:
                    st.write(error)
        if completion and st.session_state.get("loaded_task_completion") != completion:
            st.session_state["loaded_task_completion"] = completion
            load_signals_into_state()
            st.rerun()
    elif snapshot["status"] == "failed":
        st.error(snapshot["message"])


require_password()
if "etf_signals" not in st.session_state:
    load_signals_into_state()

st.title(SYSTEM_NAME)
st.caption(f"{RESEARCH_NOTICE} {QUOTE_NOTE}")

st.sidebar.header("运行控制")
provider = st.sidebar.selectbox("数据源", ["tiingo", "yahoo", "cache"], index=["tiingo", "yahoo", "cache"].index(settings.data_provider) if settings.data_provider in {"tiingo", "yahoo", "cache"} else 0)
if st.sidebar.button("读取已有信号", width="stretch"):
    load_signals_into_state()
    st.sidebar.success("已读取本地 CSV。")
if st.sidebar.button("计算新信号", type="primary", width="stretch"):
    start_calculation(provider, force_refresh=False)
if st.sidebar.button("强制刷新并计算", width="stretch"):
    start_calculation(provider, force_refresh=True)
st.sidebar.caption("“计算新信号”优先使用有效缓存；强制刷新才会重新请求全部标的。")
with st.sidebar:
    render_task_monitor()

etf = st.session_state.get("etf_signals", pd.DataFrame())
stock = st.session_state.get("stock_signals", pd.DataFrame())

tabs = st.tabs(["Dashboard", "股票信号", "股票搜索与详情", "持仓管理", "设置"])
with tabs[0]:
    dashboard.render(etf, stock)
with tabs[1]:
    signals.render_signal_table(etf, stock)
with tabs[2]:
    signals.render_search(provider)
with tabs[3]:
    portfolio.render(pd.concat([etf, stock], ignore_index=True) if not etf.empty or not stock.empty else pd.DataFrame())
with tabs[4]:
    settings_page.render()

st.divider()
st.caption(TRADE_ASSISTANT_NOTICE)
