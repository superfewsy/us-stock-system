from __future__ import annotations

from datetime import datetime, timedelta
from pathlib import Path
import sys

import pandas as pd


ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))


def sample_price_frame(ticker: str = "NVDA", *, falling: bool = False, volume_spike: bool = False) -> pd.DataFrame:
    start = datetime(2024, 1, 1)
    rows = []
    for index in range(320):
        base = 100 + index * 0.25
        if falling and index > 300:
            base = 180 - (index - 300) * 3
        volume = 1_000_000
        if volume_spike and index == 319:
            volume = 2_500_000
        rows.append(
            {
                "date": (start + timedelta(days=index)).strftime("%Y-%m-%d"),
                "open": base - 0.5,
                "high": base + 1.0,
                "low": base - 1.0,
                "close": base,
                "adjusted_close": base,
                "volume": volume,
                "adjusted_volume": volume,
                "source": "mock",
                "symbol": ticker,
            }
        )
    return pd.DataFrame(rows)

