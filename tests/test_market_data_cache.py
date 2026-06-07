from app.services import market_data
from app.services.market_data import MarketDataConfig, fetch_market_data
from conftest import sample_price_frame


def test_data_source_failure_uses_old_cache(monkeypatch):
    cached = sample_price_frame("MU")
    monkeypatch.setattr(market_data, "read_price_cache", lambda ticker: cached)
    monkeypatch.setattr(market_data, "is_cache_fresh", lambda path, ttl: False)
    monkeypatch.setattr(market_data, "download_tiingo", lambda ticker: (_ for _ in ()).throw(RuntimeError("offline")))
    monkeypatch.setattr(market_data, "download_yahoo", lambda ticker: (_ for _ in ()).throw(RuntimeError("offline")))
    result = fetch_market_data("MU", MarketDataConfig(provider="tiingo"))
    assert result.frame is not None
    assert result.stale
    assert "数据未更新" in result.message


def test_invalid_ticker_has_friendly_message():
    result = fetch_market_data("INVALID!!!", MarketDataConfig(provider="cache"))
    assert result.frame is None
    assert "格式无效" in result.message


def test_missing_primary_api_key_can_fallback(monkeypatch):
    monkeypatch.setattr(market_data, "read_price_cache", lambda ticker: None)
    monkeypatch.setattr(market_data, "download_tiingo", lambda ticker: (_ for _ in ()).throw(RuntimeError("Tiingo API Key 缺失。")))
    monkeypatch.setattr(market_data, "download_yahoo", lambda ticker: sample_price_frame(ticker))
    monkeypatch.setattr(market_data, "write_price_cache", lambda ticker, frame: None)
    result = fetch_market_data("QQQ", MarketDataConfig(provider="tiingo"))
    assert result.frame is not None
    assert result.ticker == "QQQ"
