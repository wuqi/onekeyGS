import threading
import traceback
from pathlib import Path
from typing import Any

from .config import Settings, get_settings
from .database import pick_queued_task, update_task
from .event_bus import EventBus
from .pipeline import PipelineRunner


class PipelineWorker(threading.Thread):
    def __init__(self, config: Settings, bus: EventBus) -> None:
        super().__init__(daemon=True)
        self.config = config
        self.bus = bus
        self._stop = threading.Event()
        self._cancelled: set[str] = set()

    def run(self) -> None:
        while not self._stop.is_set():
            task = pick_queued_task()
            if task:
                self._process(task)
            else:
                self._stop.wait(timeout=2.0)

    def stop(self) -> None:
        self._stop.set()

    def cancel(self, task_id: str) -> None:
        self._cancelled.add(task_id)

    def _process(self, task: dict[str, Any]) -> None:
        task_id = task["id"]
        config = get_settings()  # fresh config each run
        project_dir = Path(config.projects_dir) / task_id
        try:
            runner = PipelineRunner(
                task_id, project_dir, config,
                on_progress=lambda stage, prog, detail: self._on_progress(task_id, stage, prog, detail),
                input_type=task.get("input_type", ""),
                is_cancelled=lambda: task_id in self._cancelled,
            )
            runner.execute()
            update_task(task_id, status="completed")
            self.bus.publish(task_id, "status_change", {"status": "completed"})
        except Exception as e:
            if task_id in self._cancelled:
                update_task(task_id, status="failed", error_message="用户取消")
                self.bus.publish(task_id, "error", {"message": "用户取消"})
            else:
                tb = traceback.format_exc()
                update_task(task_id, status="failed", error_message=tb)
                self.bus.publish(task_id, "error", {"message": str(e)})
        finally:
            self._cancelled.discard(task_id)

    def _on_progress(self, task_id: str, stage: str, progress: float, detail: dict | None) -> None:
        kwargs: dict[str, Any] = {"progress": progress}
        if stage:
            kwargs["stage"] = stage
        if detail:
            import json
            kwargs["progress_detail"] = json.dumps(detail)
        update_task(task_id, **kwargs)
        self.bus.publish(task_id, "progress", {
            "stage": stage,
            "progress": progress,
            "detail": detail,
        })
