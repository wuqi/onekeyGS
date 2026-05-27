import threading
import traceback
from pathlib import Path
from typing import Any

from .config import Settings
from .database import pick_queued_task, update_task
from .event_bus import EventBus
from .pipeline import PipelineRunner


class PipelineWorker(threading.Thread):
    def __init__(self, config: Settings, bus: EventBus) -> None:
        super__(daemon=True)
        self.config = config
        self.bus = bus
        self._stop = threading.Event()

    def run(self) -> None:
        while not self._stop.is_set():
            task = pick_queued_task()
            if task:
                self._process(task)
            else:
                self._stop.wait(timeout=2.0)

    def stop(self) -> None:
        self._stop.set()

    def _process(self, task: dict[str, Any]) -> None:
        task_id = task["id"]
        project_dir = Path(self.config.projects_dir) / task_id
        try:
            runner = PipelineRunner(
                task_id, project_dir, self.config,
                on_progress=lambda stage, prog, detail: self._on_progress(task_id, stage, prog, detail),
            )
            runner.execute()
            update_task(task_id, status="completed")
            self.bus.publish(task_id, "status_change", {"status": "completed"})
        except Exception as e:
            tb = traceback.format_exc()
            update_task(task_id, status="failed", error_message=tb)
            self.bus.publish(task_id, "error", {"message": str(e)})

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
