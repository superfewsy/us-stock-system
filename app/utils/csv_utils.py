from __future__ import annotations

from datetime import datetime
from pathlib import Path
import shutil

import pandas as pd

from app.config import BACKUP_DIR
from app.utils.logger import get_logger


logger = get_logger(__name__)


def read_csv_compatible(path: Path, columns: list[str] | None = None) -> pd.DataFrame:
    if not path.exists():
        return pd.DataFrame(columns=columns or [])
    try:
        frame = pd.read_csv(path, encoding="utf-8-sig")
    except Exception as exc:
        logger.exception("CSV read failed: %s", path)
        raise RuntimeError(f"无法读取 {path.name}。") from exc
    if columns:
        for column in columns:
            if column not in frame.columns:
                frame[column] = pd.NA
        return frame[columns]
    return frame


def backup_file(path: Path, category: str = "csv") -> Path | None:
    if not path.exists():
        return None
    target_dir = BACKUP_DIR / category
    target_dir.mkdir(parents=True, exist_ok=True)
    stamp = datetime.now().strftime("%Y%m%d_%H%M%S_%f")
    target = target_dir / f"{path.stem}_{stamp}{path.suffix}"
    shutil.copy2(path, target)
    return target


def write_csv_compatible(
    frame: pd.DataFrame,
    path: Path,
    *,
    columns: list[str] | None = None,
    backup: bool = False,
) -> Path | None:
    backup_path = backup_file(path) if backup else None
    output = frame.copy()
    if columns:
        for column in columns:
            if column not in output.columns:
                output[column] = pd.NA
        extra = [column for column in output.columns if column not in columns]
        output = output[columns + extra]
    path.parent.mkdir(parents=True, exist_ok=True)
    output.to_csv(path, index=False, encoding="utf-8-sig")
    return backup_path

