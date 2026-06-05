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
    colmap_lib_path: str = ""  # DLL path for COLMAP (Windows), e.g. C:\colmap\lib
    splat_transform_path: str = "splat-transform"
    gsplat_script: str = ""  # auto-detected; set if not in standard location

    frame_fps: int = 2
    gpu_index: int = 0
    gsplat_max_steps: int = 7000
    blur_filter: bool = True
    blur_remove_pct: int = 10
    outlier_removal: bool = True
    outlier_sigma: float = 2.0
    cleanup_intermediate: bool = True
    upload_chunk_size: int = 4 * 1024 * 1024
    mock_pipeline: bool = False

    model_config = {
        "env_prefix": "ONEKEYGS_",
        "env_file": str(Path(__file__).parent.parent / ".env"),
        "env_file_encoding": "utf-8",
    }


def get_settings() -> Settings:
    return Settings()
