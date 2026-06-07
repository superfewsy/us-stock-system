from __future__ import annotations

import streamlit as st

from app.config import DATA_CACHE_DIR, ETF_SIGNAL_FILE, FORMAL_SYMBOLS, JOURNAL_FILE, POSITIONS_FILE, STOCK_SIGNAL_FILE, settings
from app.services.cache_service import clear_price_cache


def render() -> None:
    st.subheader("设置")
    st.markdown("#### 数据源")
    st.write(f"默认数据源：`{settings.data_provider}`")
    st.write(f"Tiingo API Key：{'已配置' if settings.tiingo_api_token else '未配置，将使用 Yahoo 或本地缓存降级'}")
    st.write(f"行情缓存时间：`{settings.cache_ttl_hours}` 小时")
    st.write(f"并发任务数：`{settings.max_workers}`")
    st.write(f"缓存文件数：`{len(list(DATA_CACHE_DIR.glob('*.csv')))}`")
    st.code(", ".join(FORMAL_SYMBOLS), language="text")
    if st.button("清除行情缓存"):
        st.success(f"已清除 {clear_price_cache()} 个行情缓存文件。")
    st.markdown("#### 部署安全")
    st.info("API Key 只从 .env 读取；.env 已被 Git 忽略。启动端口由启动命令指定，本项目不会修改其他系统端口。")
    st.markdown("#### 环境变量")
    st.code(
        "DATA_PROVIDER=tiingo\nTIINGO_API_TOKEN=\nCACHE_TTL_HOURS=12\nREQUEST_MIN_INTERVAL_SECONDS=0.25\nMAX_WORKERS=4",
        language="text",
    )
    st.markdown("#### CSV 导出")
    for path in [STOCK_SIGNAL_FILE, ETF_SIGNAL_FILE, POSITIONS_FILE, JOURNAL_FILE]:
        if path.exists():
            st.download_button(
                f"导出 {path.name}",
                data=path.read_bytes(),
                file_name=path.name,
                mime="text/csv",
                width="stretch",
            )
    st.caption("戴维斯基本面抓取接口已预留。没有基本面数据时系统会自动调整评分权重，不会报错。")
    st.caption("系统不会连接券商自动下单；所有 BUY / SELL / HOLD / WATCH 信号均需人工确认。")
