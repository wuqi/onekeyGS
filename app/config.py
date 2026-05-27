import os
from pathlib import Path
from pydantic_settings import BaseSettings


class Settings(BaseSettings):
    host: str = "127.0.0.1"
    port: int = 8000

    projects_dir: str = str(Path(__file__).parent.parent / "projects")
    database_path: str = str(Path(__file__).parent.parent / "onekeygs.db")

    ffmpeg_path: str = "ffmpeg"
    ffprobe_path: str = "ffprobe"
    colmap_path: str = "colmap"
    splat_transform_path: str = "splat-transform"
    gsplat_script: str = ""  # auto-detected; set if not in standard location

    frame_fps: int = 2
    gpu_index: int = 0
    gsplat_max_steps: int = 7000
    cleanup_intermediate: bool = True
    upload_chunk_size: int = 4 * 1024 * 1024
    mock_pipeline: bool = False

    model_config = {"env_prefix": "ONEKEYGS_"}


def get_settings() -> Settings:
    return Settings()
