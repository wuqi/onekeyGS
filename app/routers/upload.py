import os
import zipfile
import shutil
from pathlib import Path

from fastapi import APIRouter, HTTPException, UploadFile, File, Form
from pydantic import BaseModel

from ..config import get_settings
from ..database import create_task, get_task, update_task

router = APIRouter(prefix="/upload", tags=["upload"])

VIDEO_EXTS = {".mp4", ".mov", ".avi", ".mkv", ".webm"}
SOG_EXTS = {".sog"}
PLY_EXTS = {".ply"}
COLMAP_MARKER_FILES = {"cameras.bin", "images.bin", "points3D.bin"}


class UploadInitBody(BaseModel):
    filename: str
    total_size: int
    total_chunks: int


def _detect_input_type(filename: str) -> str:
    ext = Path(filename).suffix.lower()
    if ext in VIDEO_EXTS:
        return "video"
    if ext in SOG_EXTS:
        return "sog"
    if ext in PLY_EXTS:
        return "ply"
    return "images"


@router.post("/init")
async def upload_init(body: UploadInitBody):
    config = get_settings()
    input_type = _detect_input_type(body.filename)

    name = Path(body.filename).stem
    task = create_task(name, input_type, body.filename)
    task_id = task["id"]

    project_dir = Path(config.projects_dir) / task_id
    (project_dir / "raw").mkdir(parents=True, exist_ok=True)

    return {"task_id": task_id, "chunk_size": config.upload_chunk_size, "input_type": input_type}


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
    project_dir = Path(config.projects_dir) / task_id

    chunk_files = sorted(raw_dir.glob("chunk_*"))
    if chunk_files:
        filename = task["input_filename"]
        ext = Path(filename).suffix

        if task["input_type"] == "sog":
            # SOG file: place directly in output
            final_path = project_dir / "output" / "scene.sog"
            final_path.parent.mkdir(parents=True, exist_ok=True)
            with open(final_path, "wb") as out:
                for cf in chunk_files:
                    with open(cf, "rb") as inp:
                        out.write(inp.read())
                    cf.unlink()
            _process_sog_file(project_dir)
            update_task(task_id, status="completed")
            return {"task_id": task_id, "status": "completed"}

        elif task["input_type"] == "ply":
            # PLY file: place in output for pipeline to pick up
            final_path = raw_dir / f"input{ext}"
            with open(final_path, "wb") as out:
                for cf in chunk_files:
                    with open(cf, "rb") as inp:
                        out.write(inp.read())
                    cf.unlink()
        else:
            # Video or other: normal chunk merge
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

    # Detect if this is a COLMAP folder
    is_colmap = _detect_colmap_folder(raw_dir)
    if is_colmap:
        input_type = "colmap"
    else:
        input_type = "images"

    update_task(task_id, status="queued", input_type=input_type)
    return {"task_id": task_id, "status": "queued", "file_count": len(files), "input_type": input_type}


def _detect_colmap_folder(raw_dir: Path) -> bool:
    """Check if the uploaded folder contains COLMAP output files."""
    # Check sparse/0/ or sparse/ subdirectories
    for sparse_sub in [raw_dir / "sparse" / "0", raw_dir / "sparse"]:
        if sparse_sub.is_dir():
            markers = COLMAP_MARKER_FILES
            found = sum(1 for m in markers if (sparse_sub / m).exists())
            if found >= 2:
                return True
    # Check top-level (some exports put bin files directly)
    found = sum(1 for m in COLMAP_MARKER_FILES if (raw_dir / m).exists())
    return found >= 2


def _process_sog_file(project_dir: Path) -> None:
    """Extract .sog (ZIP) and generate thumbnail."""
    output_dir = project_dir / "output"
    sog_path = output_dir / "scene.sog"

    if not sog_path.exists():
        return

    # Extract SOG
    sog_extract_dir = output_dir / "scene"
    sog_extract_dir.mkdir(parents=True, exist_ok=True)
    try:
        with zipfile.ZipFile(sog_path, "r") as zf:
            zf.extractall(sog_extract_dir)
    except zipfile.BadZipFile:
        pass

    # Generate thumbnail (1x1 placeholder if no image found)
    thumbnail = output_dir / "thumbnail.jpg"
    if not thumbnail.exists():
        # Try to find an image in the extracted SOG
        for img_ext in ("*.webp", "*.jpg", "*.jpeg", "*.png"):
            candidates = list(sog_extract_dir.glob(img_ext))
            if candidates:
                shutil.copy2(candidates[0], thumbnail)
                return
        # Create minimal placeholder
        thumbnail.write_bytes(_minimal_jpeg())


def _minimal_jpeg() -> bytes:
    return bytes([
        0xFF, 0xD8, 0xFF, 0xE0, 0x00, 0x10, 0x4A, 0x46, 0x49, 0x46, 0x00, 0x01,
        0x01, 0x00, 0x00, 0x01, 0x00, 0x01, 0x00, 0x00, 0xFF, 0xDB, 0x00, 0x43,
        0x00, 0x08, 0x06, 0x06, 0x07, 0x06, 0x05, 0x08, 0x07, 0x07, 0x07, 0x09,
        0x09, 0x08, 0x0A, 0x0C, 0x14, 0x0D, 0x0C, 0x0B, 0x0B, 0x0C, 0x19, 0x12,
        0x13, 0x0F, 0x14, 0x1D, 0x1A, 0x1F, 0x1E, 0x1D, 0x1A, 0x1C, 0x1C, 0x20,
        0x24, 0x2E, 0x27, 0x20, 0x22, 0x2C, 0x23, 0x1C, 0x1C, 0x28, 0x37, 0x29,
        0x2C, 0x30, 0x31, 0x34, 0x34, 0x34, 0x1F, 0x27, 0x39, 0x3D, 0x38, 0x32,
        0x3C, 0x2E, 0x33, 0x34, 0x32, 0xFF, 0xC0, 0x00, 0x0B, 0x08, 0x00, 0x01,
        0x00, 0x01, 0x01, 0x01, 0x11, 0x00, 0xFF, 0xC4, 0x00, 0x1F, 0x00, 0x00,
        0x01, 0x05, 0x01, 0x01, 0x01, 0x01, 0x01, 0x01, 0x00, 0x00, 0x00, 0x00,
        0x00, 0x00, 0x00, 0x00, 0x01, 0x02, 0x03, 0x04, 0x05, 0x06, 0x07, 0x08,
        0x09, 0x0A, 0x0B, 0xFF, 0xC4, 0x00, 0xB5, 0x10, 0x00, 0x02, 0x01, 0x03,
        0x03, 0x02, 0x04, 0x03, 0x05, 0x05, 0x04, 0x04, 0x00, 0x00, 0x01, 0x7D,
        0x01, 0x02, 0x03, 0x00, 0x04, 0x11, 0x05, 0x12, 0x21, 0x31, 0x41, 0x06,
        0x13, 0x51, 0x61, 0x07, 0x22, 0x71, 0x14, 0x32, 0x81, 0x91, 0xA1, 0x08,
        0x23, 0x42, 0xB1, 0xC1, 0x15, 0x52, 0xD1, 0xF0, 0x24, 0x33, 0x62, 0x72,
        0x82, 0x09, 0x0A, 0x16, 0x17, 0x18, 0x19, 0x1A, 0x25, 0x26, 0x27, 0x28,
        0x29, 0x2A, 0x34, 0x35, 0x36, 0x37, 0x38, 0x39, 0x3A, 0x43, 0x44, 0x45,
        0x46, 0x47, 0x48, 0x49, 0x4A, 0x53, 0x54, 0x55, 0x56, 0x57, 0x58, 0x59,
        0x5A, 0x63, 0x64, 0x65, 0x66, 0x67, 0x68, 0x69, 0x6A, 0x73, 0x74, 0x75,
        0x76, 0x77, 0x78, 0x79, 0x7A, 0x83, 0x84, 0x85, 0x86, 0x87, 0x88, 0x89,
        0x8A, 0x92, 0x93, 0x94, 0x95, 0x96, 0x97, 0x98, 0x99, 0x9A, 0xA2, 0xA3,
        0xA4, 0xA5, 0xA6, 0xA7, 0xA8, 0xA9, 0xAA, 0xB2, 0xB3, 0xB4, 0xB5, 0xB6,
        0xB7, 0xB8, 0xB9, 0xBA, 0xC2, 0xC3, 0xC4, 0xC5, 0xC6, 0xC7, 0xC8, 0xC9,
        0xCA, 0xD2, 0xD3, 0xD4, 0xD5, 0xD6, 0xD7, 0xD8, 0xD9, 0xDA, 0xE1, 0xE2,
        0xE3, 0xE4, 0xE5, 0xE6, 0xE7, 0xE8, 0xE9, 0xEA, 0xF1, 0xF2, 0xF3, 0xF4,
        0xF5, 0xF6, 0xF7, 0xF8, 0xF9, 0xFA, 0xFF, 0xDA, 0x00, 0x08, 0x01, 0x01,
        0x00, 0x00, 0x3F, 0x00, 0x7B, 0x94, 0x11, 0x00, 0x00, 0x00, 0x00, 0x00,
        0x00, 0x00, 0x00, 0x00, 0x00, 0x00, 0x00, 0x00, 0x00, 0xFF, 0xD9,
    ])
