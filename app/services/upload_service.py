from __future__ import annotations

import re
from typing import Any

import pandas as pd

from app.utils.logger import get_logger
from app.utils.validators import normalize_ticker, validate_ticker


logger = get_logger(__name__)

POSITION_PREVIEW_COLUMNS = [
    "symbol",
    "quantity",
    "avg_cost",
    "current_price",
    "market_value",
    "unrealized_pnl",
    "confidence",
    "parse_warning",
    "raw_line",
]

TICKER_BLACKLIST = {
    "CASH",
    "TOTAL",
    "USD",
    "COST",
    "VALUE",
    "PRICE",
    "P/L",
    "PL",
    "PROFIT",
    "LOSS",
    "MARKET",
    "POSITION",
    "QTY",
    "AVG",
}


def clean_numeric_value(value: Any) -> float | None:
    if value is None:
        return None
    text = str(value).strip().replace(",", "").replace("%", "").replace("$", "")
    text = text.replace("O", "0").replace("o", "0").replace("I", "1").replace("l", "1")
    match = re.search(r"-?\d+(?:\.\d+)?", text)
    if not match:
        return None
    try:
        return float(match.group(0))
    except ValueError:
        return None


def parse_positions_from_text(text: str) -> pd.DataFrame:
    rows: list[dict[str, Any]] = []
    ticker_pattern = re.compile(r"\b([A-Z]{1,5})(?:\.US)?\b")
    for line in str(text).splitlines():
        matches = ticker_pattern.findall(line.upper().replace("P/L", " "))
        ticker = next((normalize_ticker(value) for value in matches if normalize_ticker(value) not in TICKER_BLACKLIST), "")
        if not ticker:
            continue
        raw_numbers = re.findall(r"-?[\dOolI,]+(?:\.\d+)?%?", line)
        numbers = [clean_numeric_value(value) for value in raw_numbers]
        numbers = [value for value in numbers if value is not None]
        row: dict[str, Any] = {
            "symbol": ticker,
            "quantity": None,
            "avg_cost": None,
            "current_price": None,
            "market_value": None,
            "unrealized_pnl": None,
            "confidence": 0.25,
            "parse_warning": "字段识别不完整，请手动补充。",
            "raw_line": line.strip(),
        }
        if len(numbers) >= 4:
            row.update(
                {
                    "market_value": numbers[0],
                    "quantity": numbers[1],
                    "current_price": numbers[2],
                    "avg_cost": numbers[3],
                    "unrealized_pnl": numbers[4] if len(numbers) >= 5 else None,
                }
            )
        elif len(numbers) >= 3:
            row.update({"quantity": numbers[0], "avg_cost": numbers[1], "current_price": numbers[2]})
        elif len(numbers) >= 2:
            row.update({"quantity": numbers[0], "avg_cost": numbers[1]})
        elif len(numbers) == 1:
            row["quantity"] = numbers[0]
        required_complete = row["quantity"] is not None and row["avg_cost"] is not None
        recognized = sum(row[field] is not None for field in ["quantity", "avg_cost", "current_price", "market_value", "unrealized_pnl"])
        row["confidence"] = round(min(1.0, 0.35 + recognized * 0.13), 2)
        row["parse_warning"] = "" if required_complete else "字段识别不完整，请手动补充。"
        rows.append(row)
    return pd.DataFrame(rows, columns=POSITION_PREVIEW_COLUMNS)


def load_uploaded_positions_csv(file_obj: Any) -> pd.DataFrame:
    try:
        frame = pd.read_csv(file_obj)
        frame = frame.rename(columns={"shares": "quantity", "latest_price": "current_price", "cost_price": "avg_cost"})
        for column in POSITION_PREVIEW_COLUMNS:
            if column not in frame.columns:
                frame[column] = pd.NA
        frame["confidence"] = pd.to_numeric(frame["confidence"], errors="coerce").fillna(1.0)
        frame["raw_line"] = frame["raw_line"].fillna("")
        frame["parse_warning"] = frame.apply(
            lambda row: "" if pd.notna(row.get("quantity")) and pd.notna(row.get("avg_cost")) else "字段识别不完整，请手动补充。",
            axis=1,
        )
        return frame[POSITION_PREVIEW_COLUMNS]
    except Exception as exc:
        logger.exception("Uploaded portfolio CSV failed")
        raise RuntimeError("持仓 CSV 读取失败，请检查字段和编码。") from exc


def preview_validation_errors(frame: pd.DataFrame) -> list[str]:
    errors: list[str] = []
    for index, row in frame.reset_index(drop=True).iterrows():
        valid_ticker, ticker, message = validate_ticker(row.get("symbol"))
        quantity = clean_numeric_value(row.get("quantity"))
        avg_cost = clean_numeric_value(row.get("avg_cost"))
        issues: list[str] = []
        if not valid_ticker:
            issues.append(message)
        if quantity is None or quantity <= 0:
            issues.append("持仓数量必须大于 0")
        if avg_cost is None or avg_cost < 0:
            issues.append("成本价不能为空")
        if issues:
            errors.append(f"第 {index + 1} 行 {ticker or '未识别代码'}：{'；'.join(issues)}")
    return errors
