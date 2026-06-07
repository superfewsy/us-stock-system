from __future__ import annotations

from concurrent.futures import ThreadPoolExecutor, as_completed
from dataclasses import dataclass
from datetime import datetime, timedelta, timezone
import threading
import time
from typing import Callable
from urllib.parse import urlencode

import numpy as np
import pandas as pd
import requests

from app.config import settings
from app.services.cache_service import (
    is_cache_fresh,
    price_cache_path,
    read_price_cache,
    write_price_cache,
)
from app.utils.logger import get_logger
from app.utils.validators import validate_ticker


logger = get_logger(__name__)


@dataclass(frozen=True)
class MarketDataConfig:
    provider: str = settings.data_provider
    force_refresh: bool = False
    cache_ttl_hours: float = settings.cache_ttl_hours
    max_workers: int = settings.max_workers


@dataclass
class MarketDataResult:
    ticker: str
    frame: pd.DataFrame | None
    provider: str = "none"
    cache_hit: bool = False
    stale: bool = False
    message: str = ""


class RequestRateLimiter:
    def __init__(self, min_interval_seconds: float) -> None:
        self.min_interval_seconds = max(min_interval_seconds, 0.0)
        self._lock = threading.Lock()
        self._last_request = 0.0

    def wait(self) -> None:
        with self._lock:
            delay = self.min_interval_seconds - (time.monotonic() - self._last_request)
            if delay > 0:
                time.sleep(delay)
            self._last_request = time.monotonic()


rate_limiter = RequestRateLimiter(settings.request_min_interval_seconds)


def standardize_price_frame(frame: pd.DataFrame, ticker: str, provider: str) -> pd.DataFrame:
    output = frame.copy()
    output["date"] = pd.to_datetime(output["date"], errors="coerce").dt.strftime("%Y-%m-%d")
    for column in ["open", "high", "low", "close", "adjusted_close", "volume", "adjusted_volume"]:
        if column not in output.columns:
            output[column] = np.nan
        output[column] = pd.to_numeric(output[column], errors="coerce")
    output["source"] = provider
    output["symbol"] = ticker
    output = output[
        ["date", "open", "high", "low", "close", "adjusted_close", "volume", "adjusted_volume", "source", "symbol"]
    ]
    return output.dropna(subset=["date", "close"]).sort_values("date").tail(520).reset_index(drop=True)


def download_tiingo(ticker: str) -> pd.DataFrame:
    if not settings.tiingo_api_token:
        raise RuntimeError("Tiingo API Key 缺失。")
    rate_limiter.wait()
    start_date = (datetime.now() - timedelta(days=800)).strftime("%Y-%m-%d")
    params = urlencode({"startDate": start_date, "token": settings.tiingo_api_token})
    url = f"https://api.tiingo.com/tiingo/daily/{ticker}/prices?{params}"
    response = requests.get(url, timeout=20, headers={"User-Agent": "US-Observation-System/2"})
    response.raise_for_status()
    payload = response.json()
    if not isinstance(payload, list) or not payload:
        raise RuntimeError(f"{ticker} 没有返回日线数据。")
    raw = pd.DataFrame(payload)
    frame = pd.DataFrame(
        {
            "date": raw.get("date"),
            "open": raw.get("open"),
            "high": raw.get("high"),
            "low": raw.get("low"),
            "close": raw.get("close"),
            "adjusted_close": raw.get("adjClose", raw.get("close")),
            "volume": raw.get("volume"),
            "adjusted_volume": raw.get("adjVolume", raw.get("volume")),
        }
    )
    return standardize_price_frame(frame, ticker, "Tiingo EOD")


def download_yahoo(ticker: str) -> pd.DataFrame:
    rate_limiter.wait()
    url = (
        f"https://query1.finance.yahoo.com/v8/finance/chart/{ticker}"
        "?range=2y&interval=1d&events=history&includeAdjustedClose=true"
    )
    response = requests.get(url, timeout=20, headers={"User-Agent": "US-Observation-System/2"})
    response.raise_for_status()
    payload = response.json()
    result = payload.get("chart", {}).get("result") or []
    if not result:
        raise RuntimeError(f"{ticker} 无有效行情数据。")
    item = result[0]
    timestamps = item.get("timestamp") or []
    quote = item.get("indicators", {}).get("quote", [{}])[0]
    adjusted = item.get("indicators", {}).get("adjclose", [{}])[0].get("adjclose") or quote.get("close")
    frame = pd.DataFrame(
        {
            "date": [datetime.fromtimestamp(value, timezone.utc).strftime("%Y-%m-%d") for value in timestamps],
            "open": quote.get("open"),
            "high": quote.get("high"),
            "low": quote.get("low"),
            "close": quote.get("close"),
            "adjusted_close": adjusted,
            "volume": quote.get("volume"),
            "adjusted_volume": quote.get("volume"),
        }
    )
    return standardize_price_frame(frame, ticker, "Yahoo EOD")


def fetch_market_data(ticker: str, config: MarketDataConfig | None = None) -> MarketDataResult:
    config = config or MarketDataConfig()
    valid, ticker, message = validate_ticker(ticker)
    if not valid:
        logger.warning("Invalid ticker: %s", ticker)
        return MarketDataResult(ticker=ticker, frame=None, message=message)

    cache = read_price_cache(ticker)
    path = price_cache_path(ticker)
    cached_provider = "cache"
    if cache is not None and not cache.empty and "source" in cache.columns:
        cached_provider = str(cache["source"].dropna().iloc[-1]) if not cache["source"].dropna().empty else "cache"
    if cache is not None and not config.force_refresh and is_cache_fresh(path, config.cache_ttl_hours):
        return MarketDataResult(ticker=ticker, frame=cache, provider=cached_provider, cache_hit=True)
    if cache is not None and not config.force_refresh:
        logger.info("Cache expired: %s", ticker)
    if config.provider == "cache":
        if cache is None:
            return MarketDataResult(ticker=ticker, frame=None, message="本地缓存不存在。")
        return MarketDataResult(ticker=ticker, frame=cache, provider=cached_provider, cache_hit=True, stale=True, message="数据未更新。")

    errors: list[str] = []
    downloaders = [download_yahoo] if config.provider == "yahoo" else [download_tiingo, download_yahoo]
    for downloader in downloaders:
        try:
            frame = downloader(ticker)
            write_price_cache(ticker, frame)
            logger.info("Market data updated: %s via %s", ticker, frame["source"].iloc[-1])
            return MarketDataResult(ticker=ticker, frame=frame, provider=str(frame["source"].iloc[-1]))
        except Exception as exc:
            errors.append(str(exc))
            logger.warning("Market data fetch failed: %s: %s", ticker, exc)

    if cache is not None:
        return MarketDataResult(
            ticker=ticker,
            frame=cache,
            provider=cached_provider,
            cache_hit=True,
            stale=True,
            message="数据源连接失败，当前展示最近一次成功结果，数据未更新。",
        )
    return MarketDataResult(ticker=ticker, frame=None, message="；".join(errors) or "行情数据获取失败。")


def fetch_many(
    tickers: list[str],
    config: MarketDataConfig | None = None,
    progress: Callable[[int, int, str], None] | None = None,
) -> tuple[dict[str, MarketDataResult], list[str]]:
    config = config or MarketDataConfig()
    clean = sorted({ticker.upper().strip() for ticker in tickers if ticker and ticker.strip()})
    results: dict[str, MarketDataResult] = {}
    errors: list[str] = []
    total = len(clean)
    with ThreadPoolExecutor(max_workers=max(1, min(config.max_workers, total or 1))) as executor:
        futures = {executor.submit(fetch_market_data, ticker, config): ticker for ticker in clean}
        for index, future in enumerate(as_completed(futures), start=1):
            ticker = futures[future]
            try:
                result = future.result()
            except Exception as exc:
                logger.exception("Signal input task failed: %s", ticker)
                result = MarketDataResult(ticker=ticker, frame=None, message="行情任务执行失败。")
                errors.append(f"{ticker}: {exc}")
            results[ticker] = result
            if result.message:
                errors.append(f"{ticker}: {result.message}")
            if progress:
                progress(index, total, ticker)
    return results, errors


def load_cached_market_data(ticker: str) -> pd.DataFrame | None:
    valid, ticker, _ = validate_ticker(ticker)
    return read_price_cache(ticker) if valid else None
