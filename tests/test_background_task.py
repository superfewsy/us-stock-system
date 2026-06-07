from time import sleep

from app.services import task_service


def test_background_task_starts_and_completes(monkeypatch):
    monkeypatch.setattr(task_service, "run_full_signal_system", lambda **kwargs: ([], [], []))
    started, _ = task_service.start_full_signal_task("cache")
    assert started
    for _ in range(50):
        if task_service.task_snapshot()["status"] == "completed":
            break
        sleep(0.01)
    assert task_service.task_snapshot()["status"] == "completed"
