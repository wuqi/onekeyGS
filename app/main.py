import asyncio
from contextlib import asynccontextmanager
from pathlib import Path

import uvicorn
from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware
from fastapi.staticfiles import StaticFiles

from .config import get_settings
from .database import init_db
from .event_bus import event_bus
from .worker import PipelineWorker
from .routers import upload, tasks, gallery

config = get_settings()
worker: PipelineWorker | None = None


def get_worker() -> PipelineWorker | None:
    return worker


@asynccontextmanager
async def lifespan(app: FastAPI):
    global worker
    projects_dir = Path(config.projects_dir)
    projects_dir.mkdir(parents=True, exist_ok=True)

    init_db(config.database_path)
    event_bus.set_loop(asyncio.get_event_loop())

    worker = PipelineWorker(config, event_bus)
    worker.start()
    yield
    if worker:
        worker.stop()


app = FastAPI(title="onekeyGS", lifespan=lifespan)

app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_methods=["*"],
    allow_headers=["*"],
)

app.include_router(upload.router, prefix="/api")
app.include_router(tasks.router, prefix="/api")
app.include_router(gallery.router, prefix="/api")


@app.get("/api/settings")
async def api_get_settings():
    c = get_settings()
    return {
        "frame_fps": c.frame_fps,
        "gpu_index": c.gpu_index,
        "gsplat_max_steps": c.gsplat_max_steps,
        "blur_filter": c.blur_filter,
        "blur_remove_pct": c.blur_remove_pct,
        "outlier_removal": c.outlier_removal,
        "outlier_sigma": c.outlier_sigma,
    }


@app.put("/api/settings")
async def api_put_settings(body: dict):
    env_path = Path(__file__).parent.parent / ".env"
    lines = []
    if env_path.exists():
        lines = env_path.read_text(encoding="utf-8").splitlines()
    # Update or add settings
    mapping = {
        "frame_fps": "ONEKEYGS_FRAME_FPS",
        "gpu_index": "ONEKEYGS_GPU_INDEX",
        "gsplat_max_steps": "ONEKEYGS_GSPLAT_MAX_STEPS",
        "blur_filter": "ONEKEYGS_BLUR_FILTER",
        "blur_remove_pct": "ONEKEYGS_BLUR_REMOVE_PCT",
        "outlier_removal": "ONEKEYGS_OUTLIER_REMOVAL",
        "outlier_sigma": "ONEKEYGS_OUTLIER_SIGMA",
    }
    updated_keys = set()
    new_lines = []
    for line in lines:
        stripped = line.strip()
        if stripped.startswith("#") or "=" not in stripped:
            new_lines.append(line)
            continue
        key = stripped.split("=", 1)[0].strip()
        found = False
        for js_key, env_key in mapping.items():
            if key == env_key and js_key in body:
                new_lines.append(f"{env_key}={body[js_key]}")
                updated_keys.add(js_key)
                found = True
                break
        if not found:
            new_lines.append(line)
    for js_key, env_key in mapping.items():
        if js_key in body and js_key not in updated_keys:
            new_lines.append(f"{env_key}={body[js_key]}")
    env_path.write_text("\n".join(new_lines) + "\n", encoding="utf-8")
    return {"ok": True}

static_dir = Path(__file__).parent.parent / "static"
templates_dir = Path(__file__).parent.parent / "templates"

if static_dir.exists():
    app.mount("/static", StaticFiles(directory=str(static_dir)), name="static")

viewer_dir = Path(__file__).parent.parent / "node_modules" / "@playcanvas" / "supersplat-viewer" / "public"
if viewer_dir.exists():
    app.mount("/viewer", StaticFiles(directory=str(viewer_dir)), name="viewer")


@app.get("/")
async def index():
    index_file = static_dir / "index.html"
    if index_file.exists():
        from fastapi.responses import HTMLResponse
        return HTMLResponse(index_file.read_text(encoding="utf-8"))
    return {"message": "onekeyGS running. Static files not found."}


def main():
    uvicorn.run(
        "app.main:app",
        host=config.host,
        port=config.port,
        reload=False,
    )


if __name__ == "__main__":
    main()
