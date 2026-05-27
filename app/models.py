from pydantic import BaseModel
from typing import Optional


class UploadInitRequest(BaseModel):
    filename: str
    total_size: int
    total_chunks: int


class UploadInitResponse(BaseModel):
    task_id: str
    chunk_size: int


class TaskResponse(BaseModel):
    id: str
    name: str
    status: str
    stage: Optional[str] = None
    progress: float = 0.0
    progress_detail: Optional[str] = None
    input_type: Optional[str] = None
    input_filename: Optional[str] = None
    error_message: Optional[str] = None
    created_at: str
    updated_at: str
    completed_at: Optional[str] = None
    cleanup_done: int = 0


class GalleryItem(BaseModel):
    id: str
    name: str
    created_at: str
    completed_at: Optional[str] = None
    thumbnail_url: str
    viewer_url: str
