from __future__ import annotations

import re


TICKER_PATTERN = re.compile(r"^[A-Z][A-Z0-9.-]{0,9}$")


def normalize_ticker(value: object) -> str:
    return str(value or "").upper().strip()


def validate_ticker(value: object) -> tuple[bool, str, str]:
    ticker = normalize_ticker(value)
    if not ticker:
        return False, ticker, "请输入股票代码。"
    if not TICKER_PATTERN.fullmatch(ticker):
        return False, ticker, "股票代码格式无效，请输入类似 NVDA、TSM 或 QQQ 的代码。"
    return True, ticker, ""

