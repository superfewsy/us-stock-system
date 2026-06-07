from __future__ import annotations

from dataclasses import dataclass
import os
from pathlib import Path

from dotenv import load_dotenv

load_dotenv()


ROOT_DIR = Path(__file__).resolve().parents[1]
load_dotenv(ROOT_DIR / ".env")

SYSTEM_NAME = "美股量化观察系统"
ETF_POOL = ["QQQ", "VOO", "SMH"]
STOCK_POOL = ["NVDA", "HPE", "GOOGL", "ASTS", "AVGO", "MU", "NOK", "SNDK", "TSM"]
FORMAL_SYMBOLS = ETF_POOL + STOCK_POOL
TICKER_NAMES = {
    "QQQ": "Invesco QQQ",
    "VOO": "Vanguard S&P 500 ETF",
    "SMH": "VanEck Semiconductor ETF",
    "NVDA": "NVIDIA",
    "HPE": "Hewlett Packard Enterprise",
    "GOOGL": "Alphabet",
    "ASTS": "AST SpaceMobile",
    "AVGO": "Broadcom",
    "MU": "Micron Technology",
    "NOK": "Nokia",
    "SNDK": "Sandisk",
    "TSM": "Taiwan Semiconductor",
}

DATA_CACHE_DIR = ROOT_DIR / "data_cache"
FUNDAMENTALS_CACHE_DIR = ROOT_DIR / "fundamentals_cache"
BACKUP_DIR = ROOT_DIR / "backups"
LOG_DIR = ROOT_DIR / "logs"

ETF_SIGNAL_FILE = ROOT_DIR / "etf_signals.csv"
STOCK_SIGNAL_FILE = ROOT_DIR / "stock_signals.csv"
POSITIONS_FILE = ROOT_DIR / "portfolio_positions.csv"
JOURNAL_FILE = ROOT_DIR / "trading_journal.csv"
PORTFOLIO_ACTION_FILE = ROOT_DIR / "portfolio_actions.csv"
ACCOUNT_FILE = ROOT_DIR / "account_state.csv"
WATCHLIST_FILE = ROOT_DIR / "watchlist.csv"
CUSTOM_ANALYSIS_FILE = ROOT_DIR / "custom_symbol_analysis.csv"
SEARCH_HISTORY_FILE = ROOT_DIR / "symbol_search_history.csv"
DATA_SOURCE_FILE = ROOT_DIR / "data_source.txt"

QUOTE_NOTE = "本系统行情数据可能存在延迟，价格以券商成交系统为准。"
RESEARCH_NOTICE = "仅供个人研究参考，不构成任何投资建议。"
TRADE_ASSISTANT_NOTICE = (
    "本系统为个人交易辅助工具，信号仅用于辅助判断，不代表自动下单。"
    "实际交易需结合券商实时价格、仓位、风险承受能力和人工确认。"
)


def env_float(name: str, default: float) -> float:
    try:
        return float(os.getenv(name, default))
    except (TypeError, ValueError):
        return default


def env_int(name: str, default: int) -> int:
    try:
        return int(os.getenv(name, default))
    except (TypeError, ValueError):
        return default


@dataclass(frozen=True)
class AppSettings:
    data_provider: str = os.getenv("DATA_PROVIDER", "tiingo").lower()
    tiingo_api_token: str = ((os.getenv("TIINGO_API_TOKEN") or os.getenv("TIINGO_API_KEY") or "").strip())
    cache_ttl_hours: float = env_float("CACHE_TTL_HOURS", 12.0)
    request_min_interval_seconds: float = env_float("REQUEST_MIN_INTERVAL_SECONDS", 0.25)
    max_workers: int = env_int("MAX_WORKERS", 4)
    app_password: str = os.getenv("APP_PASSWORD", "").strip()


settings = AppSettings()


def ensure_runtime_dirs() -> None:
    for path in (DATA_CACHE_DIR, FUNDAMENTALS_CACHE_DIR, BACKUP_DIR, LOG_DIR):
        path.mkdir(parents=True, exist_ok=True)
