import asyncio
import json
import shutil
from pathlib import Path

from fastapi import APIRouter, HTTPException
from fastapi.responses import StreamingResponse

from ..config import get_settings
from ..database import delete_task, get_task, list_tasks, update_task
from ..event_bus import event_bus

router = APIRouter(prefix="/tasks", tags=["tasks"])


@router.get("")
async def api_list_tasks(status: str = None):
    return list_tasks(status)


@router.get("/{task_id}")
async def api_get_task(task_id: str):
    task = get_task(task_id)
    if not task:
        raise HTTPException(404, "Task not found")
    return task


@router.delete("/{task_id}")
async def api_delete_task(task_id: str):
    task = get_task(task_id)
    if not task:
        raise HTTPException(404, "Task not found")

    config = get_settings()
    project_dir = Path(config.projects_dir) / task_id
    if project_dir.exists():
        shutil.rmtree(project_dir, ignore_errors=True)

    delete_task(task_id)
    return {"ok": True}


@router.post("/{task_id}/cancel")
async def api_cancel_task(task_id: str):
    task = get_task(task_id)
    if not task:
        raise HTTPException(404, "Task not found")
    if task["status"] in ("completed", "failed"):
        raise HTTPException(400, "Task already finished")
    if task["status"] == "queued":
        update_task(task_id, status="failed", error_message="用户取消")
        return {"ok": True}
    if task["status"] in ("running", "uploading",
                          "extracting_frames", "feature_extraction",
                          "matching", "mapping", "undistorting",
                          "training", "compressing"):
        from ..main import get_worker
        w = get_worker()
        if w:
            w.cancel(task_id)
        return {"ok": True}
    raise HTTPException(400, f"Cannot cancel task in state: {task['status']}")


@router.post("/{task_id}/retry")
async def api_retry_task(task_id: str):
    task = get_task(task_id)
    if not task:
        raise HTTPException(404, "Task not found")
    if task["status"] != "failed":
        raise HTTPException(400, "Only failed tasks can be retried")
    update_task(task_id, status="queued", error_message=None, progress=0.0, progress_detail=None, stage=None)
    return {"ok": True}


@router.get("/{task_id}/events")
async def task_events(task_id: str):
    task = get_task(task_id)
    if not task:
        raise HTTPException(404, "Task not found")

    async def event_stream():
        queue = event_bus.subscribe(task_id)
        try:
            yield f"event: status\ndata: {json.dumps(task)}\n\n"

            if task["status"] in ("completed", "failed"):
                return

            while True:
                try:
                    msg = await asyncio.wait_for(queue.get(), timeout=30.0)
                    yield f"event: {msg['event']}\ndata: {json.dumps(msg['data'])}\n\n"
                    if msg["event"] in ("status_change", "error"):
                        break
                except asyncio.TimeoutError:
                    yield ": keepalive\n\n"
        finally:
            event_bus.unsubscribe(task_id, queue)

    return StreamingResponse(
        event_stream(),
        media_type="text/event-stream",
        headers={"Cache-Control": "no-cache", "X-Accel-Buffering": "no"},
    )
