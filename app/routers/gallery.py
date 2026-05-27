import mimetypes
from pathlib import Path

from fastapi import APIRouter, HTTPException
from fastapi.responses import FileResponse, HTMLResponse

from ..config import get_settings
from ..database import list_tasks

router = APIRouter(prefix="/gallery", tags=["gallery"])


@router.get("")
async def api_gallery():
    tasks = list_tasks("completed")
    config = get_settings()
    result = []
    for t in tasks:
        project_dir = Path(config.projects_dir) / t["id"]
        output_dir = project_dir / "output"
        if not (output_dir / "scene.sog").exists():
            continue
        result.append({
            "id": t["id"],
            "name": t["name"],
            "created_at": t["created_at"],
            "completed_at": t["completed_at"],
            "thumbnail_url": f"/api/gallery/{t['id']}/thumbnail",
            "viewer_url": f"/api/viewer/{t['id']}",
        })
    return result


@router.get("/{task_id}/thumbnail")
async def api_thumbnail(task_id: str):
    config = get_settings()
    project_dir = Path(config.projects_dir) / task_id
    thumbnail = project_dir / "output" / "thumbnail.jpg"
    if not thumbnail.exists():
        frames_dir = project_dir / "frames"
        if frames_dir.exists():
            candidates = list(frames_dir.glob("*.jpg"))
            if candidates:
                return FileResponse(candidates[0], media_type="image/jpeg")
        raise HTTPException(404, "Thumbnail not found")
    return FileResponse(thumbnail, media_type="image/jpeg")


@router.get("/{task_id}/sog/{filename:path}")
async def api_sog_file(task_id: str, filename: str):
    config = get_settings()
    project_dir = Path(config.projects_dir) / task_id
    sog_dir = project_dir / "output" / "scene"
    file_path = sog_dir / filename
    if not file_path.exists():
        file_path = project_dir / "output" / filename
    if not file_path.exists() or not file_path.resolve().is_relative_to(project_dir.resolve()):
        raise HTTPException(404, "File not found")

    content_type, _ = mimetypes.guess_type(str(file_path))
    if not content_type:
        if filename.endswith(".json"):
            content_type = "application/json"
        elif filename.endswith(".webp"):
            content_type = "image/webp"
        else:
            content_type = "application/octet-stream"
    return FileResponse(file_path, media_type=content_type)


@router.get("/viewer/{task_id}")
async def api_viewer(task_id: str):
    config = get_settings()
    project_dir = Path(config.projects_dir) / task_id
    output_dir = project_dir / "output"
    if not (output_dir / "scene.sog").exists():
        raise HTTPException(404, "SOG file not found")

    sog_base = f"/api/gallery/{task_id}/sog"
    html = f"""<!DOCTYPE html>
<html>
<head>
<meta charset="utf-8">
<title>3DGS Viewer</title>
<style>
body {{ margin:0; overflow:hidden; background:#0a0a0f; font-family:system-ui }}
#loading {{
  position:fixed; inset:0; display:flex; flex-direction:column;
  align-items:center; justify-content:center; z-index:10;
  background:#0a0a0f; color:#888; font-size:14px;
}}
#loading .spinner {{
  width:40px; height:40px; border:3px solid #2a2a3a;
  border-top-color:#4f6ef7; border-radius:50%;
  animation:spin 0.8s linear infinite; margin-bottom:16px;
}}
@keyframes spin {{ to {{ transform:rotate(360deg) }} }}
canvas {{ display:block }}
#error {{ display:none; position:fixed; inset:0; align-items:center;
  justify-content:center; background:#0a0a0f; color:#f87171; font-size:14px; }}
</style>
</head>
<body>
<div id="loading"><div class="spinner"></div>加载3D场景...</div>
<div id="error">加载失败</div>
<canvas id="canvas"></canvas>
<script src="https://code.playcanvas.com/playcanvas-latest.js"></script>
<script>
const canvas = document.getElementById('canvas');
const loading = document.getElementById('loading');
const errorDiv = document.getElementById('error');

try {{
  const app = new pc.Application(canvas, {{ mouse: new pc.Mouse(canvas) }});
  app.setCanvasFillMode(pc.FILLMODE_FILL_WINDOW);
  app.setCanvasResolution(pc.RESOLUTION_AUTO);
  window.addEventListener('resize', () => app.resizeCanvas());

  const asset = new pc.Asset('scene', 'gsplat', {{ url: '{sog_base}/meta.json' }});
  app.assets.add(asset);
  app.assets.load(asset);
  asset.on('error', (err) => {{
    loading.style.display = 'none';
    errorDiv.style.display = 'flex';
    errorDiv.textContent = '加载失败: ' + (err.message || err);
  }});
  asset.ready(() => {{
    loading.style.display = 'none';
    const entity = new pc.Entity();
    entity.addComponent('gsplat', {{ asset: asset }});
    app.root.addChild(entity);

    // Auto-frame camera
    const assetInst = asset.resource;
    if (assetInst && assetInst.aabb) {{
      const center = assetInst.aabb.center;
      const halfExtents = assetInst.aabb.halfExtents;
      const maxDim = Math.max(halfExtents.x, halfExtents.y, halfExtents.z);
      const dist = maxDim * 2.5;
      app.scene.root.children[0].setPosition(center.x, center.y, center.z + dist);
    }}
  }});
  app.start();
}} catch(e) {{
  loading.style.display = 'none';
  errorDiv.style.display = 'flex';
  errorDiv.textContent = '初始化失败: ' + e.message;
}}
</script>
</body>
</html>"""
    return HTMLResponse(html)
