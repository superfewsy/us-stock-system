from __future__ import annotations

from concurrent.futures import ThreadPoolExecutor
from copy import deepcopy
from datetime import datetime
import threading
from typing import Any

from app.services.system_service import run_full_signal_system
from app.utils.logger import get_logger


logger = get_logger(__name__)
executor = ThreadPoolExecutor(max_workers=1, thread_name_prefix="signal-task")
lock = threading.Lock()
state: dict[str, Any] = {
    "status": "idle",
    "current": 0,
    "total": 0,
    "ticker": "",
    "message": "",
    "errors": [],
    "finished_at": "",
}


def task_snapshot() -> dict[str, Any]:
    with lock:
        return deepcopy(state)


def start_full_signal_task(provider: str, force_refresh: bool = False) -> tuple[bool, str]:
    with lock:
        if state["status"] == "running":
            return False, "已有信号计算任务正在运行。"
        state.update(
            {
                "status": "running",
                "current": 0,
                "total": 0,
                "ticker": "",
                "message": "后台任务已启动。",
                "errors": [],
                "finished_at": "",
            }
        )

    def progress(current: int, total: int, ticker: str) -> None:
        with lock:
            state.update({"current": current, "total": total, "ticker": ticker, "message": f"正在处理 {ticker}"})

    def work() -> None:
        try:
            etf, stock, errors = run_full_signal_system(provider=provider, force_refresh=force_refresh, progress=progress)
            with lock:
                state.update(
                    {
                        "status": "completed",
                        "current": len(etf) + len(stock),
                        "total": len(etf) + len(stock),
                        "message": f"已完成 {len(etf) + len(stock)} 个标的。",
                        "errors": errors,
                        "finished_at": datetime.now().isoformat(),
                    }
                )
            logger.info("Background signal task completed")
        except Exception:
            logger.exception("Background signal task failed")
            with lock:
                state.update(
                    {
                        "status": "failed",
                        "message": "信号计算失败，详细信息已写入日志。",
                        "finished_at": datetime.now().isoformat(),
                    }
                )

    executor.submit(work)
    return True, "信号计算已在后台启动。"

