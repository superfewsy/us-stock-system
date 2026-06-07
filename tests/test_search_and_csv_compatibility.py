from pathlib import Path

import pandas as pd
import pytest

from app.services import system_service
from app.services.market_data import MarketDataResult
from app.services.portfolio_service import JOURNAL_COLUMNS, PORTFOLIO_COLUMNS
from app.services.signal_engine import SIGNAL_COLUMNS
from conftest import sample_price_frame


def test_single_ticker_search_only_fetches_requested_ticker(monkeypatch, tmp_path):
    called = []

    def fake_fetch(ticker, config):
        called.append(ticker)
        return MarketDataResult(ticker=ticker, frame=sample_price_frame(ticker), provider="mock")

    monkeypatch.setattr(system_service, "fetch_market_data", fake_fetch)
    monkeypatch.setattr(system_service, "read_fundamentals_cache", lambda ticker: None)
    monkeypatch.setattr(system_service, "SEARCH_HISTORY_FILE", tmp_path / "history.csv")
    monkeypatch.setattr(system_service, "CUSTOM_ANALYSIS_FILE", tmp_path / "analysis.csv")
    result = system_service.analyze_ticker("NVDA", provider="cache")
    assert called == ["NVDA"]
    assert result["symbol"].iloc[0] == "NVDA"


@pytest.mark.parametrize("ticker, expected", [("", "请输入股票代码"), ("INVALID!!!", "格式无效")])
def test_invalid_ticker_does_not_fetch_cache(monkeypatch, ticker, expected):
    monkeypatch.setattr(
        system_service,
        "fetch_market_data",
        lambda *args, **kwargs: (_ for _ in ()).throw(AssertionError("invalid ticker should not fetch")),
    )
    result = system_service.analyze_ticker(ticker, provider="cache")
    assert result["signal"].iloc[0] == "DATA_ERROR"
    assert expected in result["explanation"].iloc[0]


@pytest.mark.parametrize("ticker", ["NVDA", "MU", "QQQ"])
def test_required_ticker_searches(monkeypatch, tmp_path, ticker):
    monkeypatch.setattr(
        system_service,
        "fetch_market_data",
        lambda requested, config: MarketDataResult(ticker=requested, frame=sample_price_frame(requested), provider="mock"),
    )
    monkeypatch.setattr(system_service, "read_fundamentals_cache", lambda requested: None)
    monkeypatch.setattr(system_service, "SEARCH_HISTORY_FILE", tmp_path / f"{ticker}-history.csv")
    monkeypatch.setattr(system_service, "CUSTOM_ANALYSIS_FILE", tmp_path / f"{ticker}-analysis.csv")
    result = system_service.analyze_ticker(ticker, provider="cache")
    assert result["symbol"].iloc[0] == ticker


def test_core_csv_files_remain_compatible():
    files = {
        "stock_signals.csv": SIGNAL_COLUMNS,
        "etf_signals.csv": SIGNAL_COLUMNS,
        "portfolio_positions.csv": PORTFOLIO_COLUMNS,
        "trading_journal.csv": JOURNAL_COLUMNS,
    }
    for name, required in files.items():
        frame = pd.read_csv(Path(name), encoding="utf-8-sig")
        assert set(required).issubset(frame.columns)
