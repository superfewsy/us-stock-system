from pathlib import Path


def test_no_guaranteed_return_language_in_app_source():
    forbidden = ["必涨", "稳赚", "保证收益", "AI荐股", "智能荐股", "推荐购买", "立即买入", "强烈卖出"]
    text = "\n".join(path.read_text(encoding="utf-8") for path in Path("app").rglob("*.py"))
    text += Path("streamlit_app.py").read_text(encoding="utf-8")
    for phrase in forbidden:
        assert phrase not in text


def test_streamlit_home_opens():
    from streamlit.testing.v1 import AppTest

    app = AppTest.from_file("streamlit_app.py").run(timeout=30)
    assert not app.exception


def test_personal_trade_assistance_notice_and_davis_missing_copy_exist():
    source = Path("streamlit_app.py").read_text(encoding="utf-8")
    config = Path("app/config.py").read_text(encoding="utf-8")
    signals = Path("app/routes/signals.py").read_text(encoding="utf-8")
    assert "TRADE_ASSISTANT_NOTICE" in source
    assert "不代表自动下单" in config
    assert "基本面数据未接入，当前综合评分未纳入 Davis 模块" in signals


def test_operational_portfolio_uses_chinese_headers_and_no_legacy_advanced_editor():
    source = Path("app/routes/portfolio.py").read_text(encoding="utf-8")
    assert "我的持仓" in source
    assert "添加到持仓池" in source
    assert "删除持仓" in source
    assert "编辑 {symbol} 持仓" in source
    assert "有效止损" in source
    assert "ATR 动态止损与分批止盈算法说明" in source
    assert "高级：手动编辑持仓" not in source
    assert "上传券商持仓截图" not in source
