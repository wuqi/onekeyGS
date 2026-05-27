import os
from pathlib import Path

from fastapi import APIRouter, HTTPException, UploadFile, File, Form
from pydantic import BaseModel

from ..config import get_settings
from ..database import create_task, get_task, update_task

router = APIRouter(prefix="/upload", tags=["upload"])


class UploadInitBody(BaseModel):
    filename: str
    total_size: int
    total_chunks: int


@router.post("/init")
async def upload_init(body: UploadInitBody):
    config = get_settings()
    ext = Path(body.filename).suffix.lower()
    if ext in (".mp4", ".mov", ".avi", ".mkv"):
        input_type = "video"
    else:
        input_type = "images"

    name = Path(body.filename).stem
    task = create_task(name, input_type, body.filename)
    task_id = task["id"]

    project_dir = Path(config.projects_dir) / task_id
    (project_dir / "raw").mkdir(parents=True, exist_ok=True)

    return {"task_id": task_id, "chunk_size": config.upload_chunk_size}


@router.post("/{task_id}/chunk")
async def upload_chunk(task_id: str, chunk: UploadFile = File(...), index: int = Form(...)):
    config = get_settings()
    task = get_task(task_id)
    if not task:
        raise HTTPException(404, "Task not found")

    raw_dir = Path(config.projects_dir) / task_id / "raw"
    raw_dir.mkdir(parents=True, exist_ok=True)

    chunk_path = raw_dir / f"chunk_{index:06d}"
    with open(chunk_path, "wb") as f:
        content = await chunk.read()
        f.write(content)

    return {"received": index, "ok": True}


@router.post("/{task_id}/complete")
async def upload_complete(task_id: str):
    config = get_settings()
    task = get_task(task_id)
    if not task:
        raise HTTPException(404, "Task not found")

    raw_dir = Path(config.projects_dir) / task_id / "raw"

    chunk_files = sorted(raw_dir.glob("chunk_*"))
    if chunk_files:
        filename = task["input_filename"]
        ext = Path(filename).suffix
        final_path = raw_dir / f"input{ext}"
        with open(final_path, "wb") as out:
            for cf in chunk_files:
                with open(cf, "rb") as inp:
                    out.write(inp.read())
                cf.unlink()

    update_task(task_id, status="queued")
    return {"task_id": task_id, "status": "queued"}


@router.post("/{task_id}/folder")
async def upload_folder(task_id: str, files: list[UploadFile] = File(...), paths: str = Form(...)):
    config = get_settings()
    task = get_task(task_id)
    if not task:
        raise HTTPException(404, "Task not found")

    import json
    rel_paths = json.loads(paths)
    raw_dir = Path(config.projects_dir) / task_id / "raw"
    raw_dir.mkdir(parents=True, exist_ok=True)

    for upload_file, rel_path in zip(files, rel_paths):
        dest = raw_dir / rel_path
        dest.parent.mkdir(parents=True, exist_ok=True)
        with open(dest, "wb") as f:
            content = await upload_file.read()
            f.write(content)

    update_task(task_id, status="queued")
    return {"task_id": task_id, "status": "queued", "file_count": len(files)}
