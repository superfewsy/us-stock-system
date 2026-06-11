from pathlib import Path

import pandas as pd
import pytest

from app.services import system_service
from app.services.market_data import MarketDataResult
from app.services.portfolio_service import JOURNAL_COLUMNS, PORTFOLIO_COLUMNS, load_journal, load_positions
from app.services.signal_engine import SIGNAL_COLUMNS
from app.services import watchlist_service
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


def test_add_to_watchlist_persists_and_reports_signal_refresh(monkeypatch, tmp_path):
    watchlist_file = tmp_path / "watchlist.csv"
    monkeypatch.setattr(watchlist_service, "WATCHLIST_FILE", watchlist_file)

    ok, message = watchlist_service.add_to_watchlist("dell", asset_type="STOCK")

    assert ok is True
    assert "下次计算新信号" in message
    saved = watchlist_service.load_active_watchlist()
    assert saved["symbol"].tolist() == ["DELL"]
    assert saved["asset_type"].tolist() == ["STOCK"]


def test_add_to_watchlist_reactivates_inactive_symbol(monkeypatch, tmp_path):
    watchlist_file = tmp_path / "watchlist.csv"
    pd.DataFrame([{"symbol": "AMD", "asset_type": "STOCK", "status": "inactive"}]).to_csv(
        watchlist_file, index=False, encoding="utf-8-sig"
    )
    monkeypatch.setattr(watchlist_service, "WATCHLIST_FILE", watchlist_file)

    ok, message = watchlist_service.add_to_watchlist("AMD")

    assert ok is True
    assert "重新启用" in message
    assert watchlist_service.load_active_watchlist()["symbol"].tolist() == ["AMD"]


def test_full_signal_system_includes_active_watchlist(monkeypatch, tmp_path):
    requested = []
    watchlist = pd.DataFrame(
        [
            {"symbol": "DELL", "asset_type": "STOCK"},
            {"symbol": "ARKK", "asset_type": "ETF"},
        ]
    )

    monkeypatch.setattr(system_service, "load_active_watchlist", lambda: watchlist)
    monkeypatch.setattr(
        system_service,
        "analyze_market_result",
        lambda result, fundamentals: {"symbol": result.ticker},
    )

    def fake_fetch_many_with_results(tickers, config, progress=None):
        requested.extend(tickers)
        return {ticker: MarketDataResult(ticker=ticker, frame=None) for ticker in tickers}, []

    monkeypatch.setattr(system_service, "fetch_many", fake_fetch_many_with_results)
    monkeypatch.setattr(system_service, "read_fundamentals_cache", lambda ticker: None)
    monkeypatch.setattr(system_service, "enrich_signal_rows_with_positions", lambda rows: rows)
    monkeypatch.setattr(system_service, "rank_signals", lambda rows: pd.DataFrame(rows))
    monkeypatch.setattr(system_service, "write_csv_compatible", lambda *args, **kwargs: None)
    monkeypatch.setattr(system_service, "_build_portfolio_actions", lambda signals: pd.DataFrame())
    monkeypatch.setattr(system_service, "load_positions", lambda: pd.DataFrame())
    monkeypatch.setattr(system_service, "DATA_SOURCE_FILE", tmp_path / "data_source.txt")

    etf, stock, errors = system_service.run_full_signal_system(provider="cache")

    assert set(system_service.FORMAL_SYMBOLS).issubset(requested)
    assert {"DELL", "ARKK"}.issubset(requested)
    assert "ARKK" in set(etf["symbol"])
    assert "DELL" in set(stock["symbol"])
    assert errors == []


def test_core_csv_files_remain_compatible():
    signal_files = {
        "stock_signals.csv": SIGNAL_COLUMNS,
        "etf_signals.csv": SIGNAL_COLUMNS,
    }
    for name, required in signal_files.items():
        frame = pd.read_csv(Path(name), encoding="utf-8-sig")
        assert set(required).issubset(frame.columns)

    # Personal portfolio CSVs may retain legacy headers. Compatibility is
    # provided by the service layer, which migrates and types them on read.
    assert set(PORTFOLIO_COLUMNS).issubset(load_positions().columns)
    assert set(JOURNAL_COLUMNS).issubset(load_journal().columns)
