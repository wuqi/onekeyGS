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

static_dir = Path(__file__).parent.parent / "static"
templates_dir = Path(__file__).parent.parent / "templates"

if static_dir.exists():
    app.mount("/static", StaticFiles(directory=str(static_dir)), name="static")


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
