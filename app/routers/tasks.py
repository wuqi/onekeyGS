import asyncio
import json
import shutil
from pathlib import Path

from fastapi import APIRouter, HTTPException
from fastapi.responses import StreamingResponse

from ..config import get_settings
from ..database import delete_task, get_task, list_tasks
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
