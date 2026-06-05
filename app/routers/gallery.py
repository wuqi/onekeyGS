import logging
import mimetypes
import shutil
from pathlib import Path

from fastapi import APIRouter, HTTPException, UploadFile, File
from fastapi.responses import FileResponse, HTMLResponse, RedirectResponse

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
            "viewer_url": f"/api/gallery/viewer/{t['id']}",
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


@router.get("/viewer/{task_id}")
async def api_viewer(task_id: str):
    config = get_settings()
    project_dir = Path(config.projects_dir) / task_id
    output_dir = project_dir / "output"
    has_sog = (output_dir / "scene.sog").exists()
    if not has_sog:
        raise HTTPException(404, "No SOG file found")
    import time
    content_url = f"/api/gallery/{task_id}/sog/meta.json?t={int(time.time())}"
    return RedirectResponse(f"/viewer/index.html?content={content_url}")


@router.get("/{task_id}/ply")
async def api_ply_file(task_id: str):
    config = get_settings()
    project_dir = Path(config.projects_dir) / task_id
    # Look for PLY in common locations
    for ply_path in [
        project_dir / "output" / "ply" / "point_cloud_6999.ply",
        project_dir / "output" / "point_cloud.ply",
    ]:
        if ply_path.exists():
            return FileResponse(ply_path, media_type="application/octet-stream")
    # Fallback: any ply file
    ply_files = list((project_dir / "output").rglob("*.ply"))
    if ply_files:
        return FileResponse(ply_files[0], media_type="application/octet-stream")
    raise HTTPException(404, "PLY file not found")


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


@router.get("/editor/{task_id}")
async def api_editor(task_id: str):
    config = get_settings()
    project_dir = Path(config.projects_dir) / task_id
    output_dir = project_dir / "output"
    ply_path = None
    for candidate in [
        output_dir / "point_cloud.ply",
        output_dir / "ply" / "point_cloud_6999.ply",
    ]:
        if candidate.exists():
            ply_path = candidate
            break
    if not ply_path:
        ply_files = list(output_dir.rglob("*.ply"))
        if ply_files:
            ply_path = ply_files[0]
    if not ply_path:
        raise HTTPException(404, "No PLY file found for editing")

    ply_url = f"/api/gallery/{task_id}/ply"
    save_url = f"/api/gallery/{task_id}/save"
    html = _build_editor_html(task_id, ply_url, save_url)
    return HTMLResponse(html)


@router.post("/{task_id}/save")
async def api_save_ply(task_id: str, file: UploadFile = File(...)):
    config = get_settings()
    project_dir = Path(config.projects_dir) / task_id
    output_dir = project_dir / "output"
    if not output_dir.exists():
        raise HTTPException(404, "Project not found")

    # Find existing PLY to overwrite
    ply_path = None
    for candidate in [
        output_dir / "point_cloud.ply",
        output_dir / "ply" / "point_cloud_6999.ply",
    ]:
        if candidate.exists():
            ply_path = candidate
            break
    if not ply_path:
        ply_files = list(output_dir.rglob("*.ply"))
        if ply_files:
            ply_path = ply_files[0]
    if not ply_path:
        ply_path = output_dir / "point_cloud.ply"

    # Save uploaded file
    content = await file.read()
    ply_path.write_bytes(content)

    # Re-generate SOG from edited PLY
    import subprocess, sys, zipfile
    sog_path = output_dir / "scene.sog"
    try:
        result = subprocess.run(
            [config.splat_transform_path, "-w", str(ply_path), str(sog_path)],
            stdout=subprocess.DEVNULL, stderr=subprocess.PIPE, timeout=120,
            creationflags=subprocess.CREATE_NO_WINDOW if sys.platform == "win32" else 0,
        )
        if result.returncode != 0:
            err = result.stderr.decode("utf-8", errors="replace")
            logging.error("splat-transform failed: %s", err[:300])
        # Extract SOG (ZIP) for viewer
        if sog_path.exists():
            sog_dir = output_dir / "scene"
            sog_dir.mkdir(parents=True, exist_ok=True)
            with zipfile.ZipFile(sog_path, "r") as zf:
                zf.extractall(sog_dir)
    except Exception as e:
        logging.error("save error: %s", e)

    # Remove outlier marker so re-run doesn't double-filter
    marker = output_dir / ".outliers_removed"
    if marker.exists():
        marker.unlink()

    return {"ok": True, "path": str(ply_path)}


def _build_editor_html(task_id: str, ply_url: str, save_url: str) -> str:
    return """<!DOCTYPE html>
<html lang="zh">
<head>
<meta charset="utf-8">
<title>3DGS Editor - """ + task_id + """</title>
<style>
* { margin:0; padding:0; box-sizing:border-box; }
body { background:#1a1a2e; color:#eee; font-family:system-ui,sans-serif; overflow:hidden; }
canvas#gl { display:block; width:100vw; height:100vh; cursor:crosshair; }
#toolbar {
  position:fixed; top:12px; left:12px; z-index:10;
  display:flex; flex-direction:column; gap:6px;
  background:rgba(20,20,40,0.9); border:1px solid #333;
  border-radius:8px; padding:8px;
}
#toolbar button {
  background:#2a2a4a; color:#ccc; border:1px solid #444;
  border-radius:6px; padding:8px 14px; cursor:pointer;
  font-size:13px; transition:all 0.15s;
}
#toolbar button:hover { background:#3a3a6a; color:#fff; }
#toolbar button.active { background:#4f6ef7; color:#fff; border-color:#4f6ef7; }
#toolbar button.danger { background:#6a2a2a; }
#toolbar button.danger:hover { background:#8a3a3a; }
#info {
  position:fixed; bottom:12px; left:12px; z-index:10;
  background:rgba(20,20,40,0.85); border:1px solid #333;
  border-radius:8px; padding:8px 14px; font-size:12px; color:#aaa;
}
#selection-rect {
  position:fixed; border:1px dashed #4f6ef7;
  background:rgba(79,110,247,0.1); pointer-events:none;
  z-index:5; display:none;
}
#brush-cursor {
  position:fixed; border:1px solid rgba(79,110,247,0.5);
  border-radius:50%; pointer-events:none; z-index:5;
  display:none;
}
.toast {
  position:fixed; top:50%; left:50%; transform:translate(-50%,-50%);
  background:rgba(20,20,40,0.95); border:1px solid #4f6ef7;
  border-radius:8px; padding:16px 28px; font-size:14px;
  z-index:20; animation:fadeInOut 2s forwards;
}
@keyframes fadeInOut {
  0% { opacity:0; transform:translate(-50%,-50%) scale(0.9); }
  15% { opacity:1; transform:translate(-50%,-50%) scale(1); }
  85% { opacity:1; }
  100% { opacity:0; }
}
</style>
</head>
<body>
<canvas id="gl"></canvas>
<div id="toolbar">
  <button id="btn-orbit" class="active" title="拖拽旋转，滚轮缩放">旋转</button>
  <button id="btn-box" title="拖拽框选区域">框选</button>
  <button id="btn-click" title="点击选中单个点">点选</button>
  <button id="btn-brush" title="拖拽画笔选中经过的点">画笔</button>
  <hr style="border-color:#333">
  <button id="btn-delete" class="danger" title="删除选中的点 (Delete)">删除</button>
  <button id="btn-undo" title="撤销 (Ctrl+Z)">撤销</button>
  <button id="btn-save" title="保存修改到服务器">保存</button>
</div>
<div id="info">
  <span id="info-splats">加载中...</span> |
  <span id="info-selected">选中: 0</span> |
  <span id="info-deleted">已删: 0</span> |
  <label style="display:inline-flex;align-items:center;gap:6px">
    点大小
    <input type="range" id="point-size-slider" min="1" max="50" value="12" style="width:100px;vertical-align:middle">
    <span id="point-size-label">12</span>
  </label>
</div>
<div id="selection-rect"></div>
<div id="brush-cursor"></div>

<script>
(function(){
"use strict";

const PLY_URL = \"""" + ply_url + """\";
const SAVE_URL = \"""" + save_url + """\";

// State
let numSplats = 0;
let positions = null; // Float32Array [x,y,z,...]
let colors = null;    // Float32Array [r,g,b,...] normalized 0-1
let opacities = null; // Float32Array
let selected = new Set();
let deleted = new Set();
let undoStack = []; // array of {type, indices}

let mode = 'orbit'; // orbit | box | click | brush
const dpr = window.devicePixelRatio || 1;
let pointSizeMul = 0.12;

// Camera
let camRotX = 0.3, camRotY = 0, camDist = 5;
let camTarget = [0, 0, 0];
let projMatrix = new Float32Array(16);
let viewMatrix = new Float32Array(16);
let vpMatrix = new Float32Array(16);

// Mouse
let mouseDown = false;
let mouseBtn = 0;
let lastMX = 0, lastMY = 0;
let selStartX = 0, selStartY = 0;
let brushPoints = [];

// WebGL
const canvas = document.getElementById('gl');
const gl = canvas.getContext('webgl2', { antialias: true, alpha: false });
if (!gl) { alert('WebGL2 not supported'); return; }

// Shaders
const vsSource = `#version 300 es
uniform mat4 uMVP;
uniform float uPointSize;
in vec3 aPos;
in vec3 aColor;
in float aOpacity;
in float aSelected;
in float aDeleted;
out vec3 vColor;
out float vOpacity;
out float vSelected;
out float vDeleted;
void main() {
  gl_Position = uMVP * vec4(aPos, 1.0);
  gl_PointSize = uPointSize / gl_Position.w;
  vColor = aColor;
  vOpacity = aOpacity;
  vSelected = aSelected;
  vDeleted = aDeleted;
}`;

const fsSource = `#version 300 es
precision mediump float;
in vec3 vColor;
in float vOpacity;
in float vSelected;
in float vDeleted;
out vec4 fragColor;
void main() {
  if (vDeleted > 0.5) discard;
  vec2 c = gl_PointCoord - 0.5;
  float r = dot(c, c);
  if (r > 0.25) discard;
  float alpha = smoothstep(0.25, 0.15, r) * vOpacity;
  vec3 col = vSelected > 0.5 ? vec3(1.0, 0.9, 0.2) : vColor;
  if (vSelected > 0.5) alpha = max(alpha, 0.8);
  fragColor = vec4(col, alpha);
}`;

// Selection shaders
const vsPick = `#version 300 es
uniform mat4 uMVP;
in vec3 aPos;
void main() {
  gl_Position = uMVP * vec4(aPos, 1.0);
  gl_PointSize = 4.0;
}`;

const fsPick = `#version 300 es
precision mediump float;
uniform uint uPickOffset;
out uint fragId;
void main() {
  vec2 c = gl_PointCoord - 0.5;
  if (dot(c, c) > 0.25) discard;
  fragId = uPickOffset + uint(gl_InstanceID);
}`;

function compileShader(type, src) {
  const s = gl.createShader(type);
  gl.shaderSource(s, src);
  gl.compileShader(s);
  if (!gl.getShaderParameter(s, gl.COMPILE_STATUS)) {
    console.error(gl.getShaderInfoLog(s));
    return null;
  }
  return s;
}

function createProgram(vs, fs) {
  const p = gl.createProgram();
  gl.attachShader(p, compileShader(gl.VERTEX_SHADER, vs));
  gl.attachShader(p, compileShader(gl.FRAGMENT_SHADER, fs));
  gl.linkProgram(p);
  if (!gl.getProgramParameter(p, gl.LINK_STATUS)) {
    console.error(gl.getProgramInfoLog(p));
    return null;
  }
  return p;
}

const mainProg = createProgram(vsSource, fsSource);
const locs = {
  mvp: gl.getUniformLocation(mainProg, 'uMVP'),
  pointSize: gl.getUniformLocation(mainProg, 'uPointSize'),
  aPos: gl.getAttribLocation(mainProg, 'aPos'),
  aColor: gl.getAttribLocation(mainProg, 'aColor'),
  aOpacity: gl.getAttribLocation(mainProg, 'aOpacity'),
  aSelected: gl.getAttribLocation(mainProg, 'aSelected'),
  aDeleted: gl.getAttribLocation(mainProg, 'aDeleted'),
};

// Buffers
let posBuffer, colorBuffer, opacityBuffer, selectedBuffer, deletedBuffer;
let screenCoords = null; // Float32Array [x,y,...] NDC for each splat

function initBuffers() {
  posBuffer = gl.createBuffer();
  gl.bindBuffer(gl.ARRAY_BUFFER, posBuffer);
  gl.bufferData(gl.ARRAY_BUFFER, positions, gl.STATIC_DRAW);

  colorBuffer = gl.createBuffer();
  gl.bindBuffer(gl.ARRAY_BUFFER, colorBuffer);
  gl.bufferData(gl.ARRAY_BUFFER, colors, gl.STATIC_DRAW);

  opacityBuffer = gl.createBuffer();
  gl.bindBuffer(gl.ARRAY_BUFFER, opacityBuffer);
  gl.bufferData(gl.ARRAY_BUFFER, opacities, gl.STATIC_DRAW);

  const sel = new Float32Array(numSplats);
  selectedBuffer = gl.createBuffer();
  gl.bindBuffer(gl.ARRAY_BUFFER, selectedBuffer);
  gl.bufferData(gl.ARRAY_BUFFER, sel, gl.DYNAMIC_DRAW);

  const del = new Float32Array(numSplats);
  deletedBuffer = gl.createBuffer();
  gl.bindBuffer(gl.ARRAY_BUFFER, deletedBuffer);
  gl.bufferData(gl.ARRAY_BUFFER, del, gl.DYNAMIC_DRAW);
}

function updateSelectionBuffer() {
  const sel = new Float32Array(numSplats);
  for (const i of selected) sel[i] = 1.0;
  gl.bindBuffer(gl.ARRAY_BUFFER, selectedBuffer);
  gl.bufferData(gl.ARRAY_BUFFER, sel, gl.DYNAMIC_DRAW);
}

function updateDeletedBuffer() {
  const del = new Float32Array(numSplats);
  for (const i of deleted) del[i] = 1.0;
  gl.bindBuffer(gl.ARRAY_BUFFER, deletedBuffer);
  gl.bufferData(gl.ARRAY_BUFFER, del, gl.DYNAMIC_DRAW);
}

// Matrix math
function perspective(fov, aspect, near, far) {
  const f = 1 / Math.tan(fov / 2);
  const nf = 1 / (near - far);
  return new Float32Array([
    f/aspect, 0, 0, 0,
    0, f, 0, 0,
    0, 0, (far+near)*nf, -1,
    0, 0, 2*far*near*nf, 0
  ]);
}

function lookAt(eye, center, up) {
  const zx = eye[0]-center[0], zy = eye[1]-center[1], zz = eye[2]-center[2];
  let len = Math.sqrt(zx*zx+zy*zy+zz*zz);
  const z = [zx/len, zy/len, zz/len];
  const xx = up[1]*z[2]-up[2]*z[1], xy = up[2]*z[0]-up[0]*z[2], xz = up[0]*z[1]-up[1]*z[0];
  len = Math.sqrt(xx*xx+xy*xy+xz*xz);
  const x = [xx/len, xy/len, xz/len];
  const y = [z[1]*x[2]-z[2]*x[1], z[2]*x[0]-z[0]*x[2], z[0]*x[1]-z[1]*x[0]];
  return new Float32Array([
    x[0], y[0], z[0], 0,
    x[1], y[1], z[1], 0,
    x[2], y[2], z[2], 0,
    -(x[0]*eye[0]+x[1]*eye[1]+x[2]*eye[2]),
    -(y[0]*eye[0]+y[1]*eye[1]+y[2]*eye[2]),
    -(z[0]*eye[0]+z[1]*eye[1]+z[2]*eye[2]),
    1
  ]);
}

function multiply(a, b) {
  const r = new Float32Array(16);
  for (let i = 0; i < 4; i++)
    for (let j = 0; j < 4; j++) {
      r[j*4+i] = a[i]*b[j*4]+a[4+i]*b[j*4+1]+a[8+i]*b[j*4+2]+a[12+i]*b[j*4+3];
    }
  return r;
}

function updateCamera() {
  const aspect = canvas.width / canvas.height;
  projMatrix = perspective(Math.PI/4, aspect, 0.01, 100);
  const eye = [
    camTarget[0] + camDist * Math.sin(camRotY) * Math.cos(camRotX),
    camTarget[1] + camDist * Math.sin(camRotX),
    camTarget[2] + camDist * Math.cos(camRotY) * Math.cos(camRotX)
  ];
  viewMatrix = lookAt(eye, camTarget, [0, 1, 0]);
  vpMatrix = multiply(projMatrix, viewMatrix);
}

function computeScreenCoords() {
  if (!screenCoords) screenCoords = new Float32Array(numSplats * 2);
  for (let i = 0; i < numSplats; i++) {
    const x = positions[i*3], y = positions[i*3+1], z = positions[i*3+2];
    const w = vpMatrix[3]*x + vpMatrix[7]*y + vpMatrix[11]*z + vpMatrix[15];
    const nx = (vpMatrix[0]*x + vpMatrix[4]*y + vpMatrix[8]*z + vpMatrix[12]) / w;
    const ny = (vpMatrix[1]*x + vpMatrix[5]*y + vpMatrix[9]*z + vpMatrix[13]) / w;
    screenCoords[i*2] = nx;
    screenCoords[i*2+1] = ny;
  }
}

// Render
function render() {
  gl.viewport(0, 0, canvas.width, canvas.height);
  gl.clearColor(0.1, 0.1, 0.18, 1);
  gl.clear(gl.COLOR_BUFFER_BIT | gl.DEPTH_BUFFER_BIT);
  gl.enable(gl.BLEND);
  gl.blendFunc(gl.SRC_ALPHA, gl.ONE_MINUS_SRC_ALPHA);
  gl.enable(gl.DEPTH_TEST);
  gl.depthFunc(gl.LEQUAL);

  gl.useProgram(mainProg);
  gl.uniformMatrix4fv(locs.mvp, false, vpMatrix);
  gl.uniform1f(locs.pointSize, Math.max(canvas.width, canvas.height) * pointSizeMul);

  gl.bindBuffer(gl.ARRAY_BUFFER, posBuffer);
  gl.enableVertexAttribArray(locs.aPos);
  gl.vertexAttribPointer(locs.aPos, 3, gl.FLOAT, false, 0, 0);

  gl.bindBuffer(gl.ARRAY_BUFFER, colorBuffer);
  gl.enableVertexAttribArray(locs.aColor);
  gl.vertexAttribPointer(locs.aColor, 3, gl.FLOAT, false, 0, 0);

  gl.bindBuffer(gl.ARRAY_BUFFER, opacityBuffer);
  gl.enableVertexAttribArray(locs.aOpacity);
  gl.vertexAttribPointer(locs.aOpacity, 1, gl.FLOAT, false, 0, 0);

  gl.bindBuffer(gl.ARRAY_BUFFER, selectedBuffer);
  gl.enableVertexAttribArray(locs.aSelected);
  gl.vertexAttribPointer(locs.aSelected, 1, gl.FLOAT, false, 0, 0);

  gl.bindBuffer(gl.ARRAY_BUFFER, deletedBuffer);
  gl.enableVertexAttribArray(locs.aDeleted);
  gl.vertexAttribPointer(locs.aDeleted, 1, gl.FLOAT, false, 0, 0);

  gl.drawArrays(gl.POINTS, 0, numSplats);
}

// PLY Parser
function parsePLY(buffer) {
  const view = new DataView(buffer);
  let headerEnd = 0;
  const decoder = new TextDecoder();
  // Find end_header
  let headerStr = '';
  for (let i = 0; i < buffer.byteLength - 10; i++) {
    headerStr += String.fromCharCode(view.getUint8(i));
    if (headerStr.endsWith('end_header\\n')) {
      headerEnd = i + 1;
      break;
    }
  }
  const header = headerStr;
  const lines = header.split('\\n');

  let vertexCount = 0;
  let format = '';
  const props = [];

  for (const line of lines) {
    const parts = line.trim().split(/\\s+/);
    if (parts[0] === 'element' && parts[1] === 'vertex') {
      vertexCount = parseInt(parts[2]);
    } else if (parts[0] === 'format') {
      format = parts[1];
    } else if (parts[0] === 'property' && parts[1] === 'float') {
      props.push(parts[2]);
    }
  }

  const isBinary = format === 'binary_little_endian' || format === 'binary_big_endian';
  const littleEndian = format !== 'binary_big_endian';

  const xi = props.indexOf('x'), yi = props.indexOf('y'), zi = props.indexOf('z');
  const dc0 = props.indexOf('f_dc_0'), dc1 = props.indexOf('f_dc_1'), dc2 = props.indexOf('f_dc_2');
  const opi = props.indexOf('opacity');

  positions = new Float32Array(vertexCount * 3);
  colors = new Float32Array(vertexCount * 3);
  opacities = new Float32Array(vertexCount);
  numSplats = vertexCount;

  const SH_C0 = 0.28209479177387814;

  if (isBinary) {
    const bytesPerVertex = props.length * 4;
    for (let i = 0; i < vertexCount; i++) {
      const off = headerEnd + i * bytesPerVertex;
      positions[i*3] = view.getFloat32(off + xi*4, littleEndian);
      positions[i*3+1] = view.getFloat32(off + yi*4, littleEndian);
      positions[i*3+2] = view.getFloat32(off + zi*4, littleEndian);
      if (dc0 >= 0) {
        const r = view.getFloat32(off + dc0*4, littleEndian) * SH_C0 + 0.5;
        const g = view.getFloat32(off + dc1*4, littleEndian) * SH_C0 + 0.5;
        const b = view.getFloat32(off + dc2*4, littleEndian) * SH_C0 + 0.5;
        colors[i*3] = Math.max(0, Math.min(1, r));
        colors[i*3+1] = Math.max(0, Math.min(1, g));
        colors[i*3+2] = Math.max(0, Math.min(1, b));
      } else {
        colors[i*3] = 0.5; colors[i*3+1] = 0.5; colors[i*3+2] = 0.5;
      }
      if (opi >= 0) {
        const raw = view.getFloat32(off + opi*4, littleEndian);
        opacities[i] = 1 / (1 + Math.exp(-raw));
      } else {
        opacities[i] = 1.0;
      }
    }
  } else {
    // ASCII PLY
    const text = decoder.decode(buffer.slice(headerEnd));
    const lines = text.trim().split('\\n');
    for (let i = 0; i < vertexCount && i < lines.length; i++) {
      const vals = lines[i].trim().split(/\\s+/).map(Number);
      positions[i*3] = vals[xi]; positions[i*3+1] = vals[yi]; positions[i*3+2] = vals[zi];
      if (dc0 >= 0) {
        colors[i*3] = Math.max(0, Math.min(1, vals[dc0]*SH_C0+0.5));
        colors[i*3+1] = Math.max(0, Math.min(1, vals[dc1]*SH_C0+0.5));
        colors[i*3+2] = Math.max(0, Math.min(1, vals[dc2]*SH_C0+0.5));
      } else {
        colors[i*3] = 0.5; colors[i*3+1] = 0.5; colors[i*3+2] = 0.5;
      }
      if (opi >= 0) {
        opacities[i] = 1/(1+Math.exp(-vals[opi]));
      } else {
        opacities[i] = 1.0;
      }
    }
  }

  // Auto-frame camera
  let minx=Infinity,miny=Infinity,minz=Infinity,maxx=-Infinity,maxy=-Infinity,maxz=-Infinity;
  for (let i = 0; i < vertexCount; i++) {
    const x=positions[i*3], y=positions[i*3+1], z=positions[i*3+2];
    if(x<minx)minx=x; if(y<miny)miny=y; if(z<minz)minz=z;
    if(x>maxx)maxx=x; if(y>maxy)maxy=y; if(z>maxz)maxz=z;
  }
  camTarget = [(minx+maxx)/2, (miny+maxy)/2, (minz+maxz)/2];
  const dx=maxx-minx, dy=maxy-miny, dz=maxz-minz;
  camDist = Math.max(dx,dy,dz) * 1.5;
  if (camDist < 0.1) camDist = 5;

  // Store header for later PLY reconstruction
  window._plyHeader = header;
  window._plyProps = props;
  window._plyFormat = format;
}

// PLY Writer
function buildPLY() {
  const props = window._plyProps;
  const littleEndian = window._plyFormat !== 'binary_big_endian';
  const activeProps = props.filter((_, i) => {
    // Keep all original properties
    return true;
  });

  // Build new header
  let header = 'ply\\n';
  header += 'format binary_little_endian 1.0\\n';
  header += 'element vertex ' + (numSplats - deleted.size) + '\\n';
  for (const p of props) {
    header += 'property float ' + p + '\\n';
  }
  header += 'end_header\\n';

  const encoder = new TextEncoder();
  const headerBytes = encoder.encode(header);
  const bytesPerVertex = props.length * 4;
  const totalVerts = numSplats - deleted.size;
  const buffer = new ArrayBuffer(headerBytes.length + totalVerts * bytesPerVertex);
  const view = new DataView(buffer);

  // Write header
  for (let i = 0; i < headerBytes.length; i++) {
    view.setUint8(i, headerBytes[i]);
  }

  // Write vertex data - need original binary to preserve all properties
  // For now, we read from the original and skip deleted ones
  // This requires keeping the original buffer
  if (!window._origPlyBuffer) {
    // Fallback: reconstruct from parsed data (loses some properties)
    const xi = props.indexOf('x'), yi = props.indexOf('y'), zi = props.indexOf('z');
    const dc0 = props.indexOf('f_dc_0'), dc1 = props.indexOf('f_dc_1'), dc2 = props.indexOf('f_dc_2');
    const opi = props.indexOf('opacity');
    const SH_C0 = 0.28209479177387814;
    let idx = headerBytes.length;
    for (let i = 0; i < numSplats; i++) {
      if (deleted.has(i)) continue;
      for (let j = 0; j < props.length; j++) {
        let val = 0;
        if (j === xi) val = positions[i*3];
        else if (j === yi) val = positions[i*3+1];
        else if (j === zi) val = positions[i*3+2];
        else if (j === dc0) val = (colors[i*3] - 0.5) / SH_C0;
        else if (j === dc1) val = (colors[i*3+1] - 0.5) / SH_C0;
        else if (j === dc2) val = (colors[i*3+2] - 0.5) / SH_C0;
        else if (j === opi) {
          const a = opacities[i];
          val = a > 0.001 ? -Math.log(1/a - 1) : -10;
        }
        view.setFloat32(idx, val, littleEndian);
        idx += 4;
      }
    }
  } else {
    // Copy from original, skipping deleted
    const origView = new DataView(window._origPlyBuffer);
    const origHeaderEnd = window._plyHeaderEnd;
    const bytesPerVert = props.length * 4;
    let idx = headerBytes.length;
    for (let i = 0; i < numSplats; i++) {
      if (deleted.has(i)) continue;
      const srcOff = origHeaderEnd + i * bytesPerVert;
      for (let b = 0; b < bytesPerVert; b++) {
        view.setUint8(idx++, origView.getUint8(srcOff + b));
      }
    }
  }

  return buffer;
}

// Selection helpers
function selectInRect(x1, y1, x2, y2) {
  computeScreenCoords();
  const left = Math.min(x1,x2), right = Math.max(x1,x2);
  const top = Math.min(y1,y2), bottom = Math.max(y1,y2);
  const newlySelected = [];
  for (let i = 0; i < numSplats; i++) {
    if (deleted.has(i)) continue;
    const sx = (screenCoords[i*2] + 1) / 2 * canvas.width / dpr;
    const sy = (1 - screenCoords[i*2+1]) / 2 * canvas.height / dpr;
    if (sx >= left && sx <= right && sy >= top && sy <= bottom) {
      if (!selected.has(i)) {
        selected.add(i);
        newlySelected.push(i);
      }
    }
  }
  if (newlySelected.length > 0) {
    undoStack.push({ type: 'select', indices: newlySelected });
  }
  updateSelectionBuffer();
  updateInfo();
}

function selectAtPoint(mx, my) {
  computeScreenCoords();
  let bestDist = 20; // pixel threshold
  let bestIdx = -1;
  for (let i = 0; i < numSplats; i++) {
    if (deleted.has(i)) continue;
    const sx = (screenCoords[i*2] + 1) / 2 * canvas.width / dpr;
    const sy = (1 - screenCoords[i*2+1]) / 2 * canvas.height / dpr;
    const d = Math.sqrt((sx-mx)**2 + (sy-my)**2);
    if (d < bestDist) { bestDist = d; bestIdx = i; }
  }
  if (bestIdx >= 0) {
    selected.add(bestIdx);
    undoStack.push({ type: 'select', indices: [bestIdx] });
    updateSelectionBuffer();
    updateInfo();
  }
}

function selectAlongBrush(pts) {
  computeScreenCoords();
  const radius = 15;
  const newlySelected = [];
  for (let i = 0; i < numSplats; i++) {
    if (deleted.has(i) || selected.has(i)) continue;
    const sx = (screenCoords[i*2] + 1) / 2 * canvas.width / dpr;
    const sy = (1 - screenCoords[i*2+1]) / 2 * canvas.height / dpr;
    for (const p of pts) {
      if (Math.sqrt((sx-p.x)**2 + (sy-p.y)**2) < radius) {
        selected.add(i);
        newlySelected.push(i);
        break;
      }
    }
  }
  if (newlySelected.length > 0) {
    undoStack.push({ type: 'select', indices: newlySelected });
  }
  updateSelectionBuffer();
  updateInfo();
}

function deleteSelected() {
  if (selected.size === 0) return;
  const indices = Array.from(selected);
  undoStack.push({ type: 'delete', indices });
  for (const i of indices) {
    deleted.add(i);
    selected.delete(i);
  }
  updateDeletedBuffer();
  updateSelectionBuffer();
  updateInfo();
  render();
  showToast('已删除 ' + indices.length + ' 个点');
}

function undo() {
  if (undoStack.length === 0) return;
  const action = undoStack.pop();
  if (action.type === 'select') {
    for (const i of action.indices) selected.delete(i);
    updateSelectionBuffer();
  } else if (action.type === 'delete') {
    for (const i of action.indices) deleted.delete(i);
    updateDeletedBuffer();
  }
  updateInfo();
  render();
}

function updateInfo() {
  document.getElementById('info-splats').textContent = '总点数: ' + numSplats;
  document.getElementById('info-selected').textContent = '选中: ' + selected.size;
  document.getElementById('info-deleted').textContent = '已删: ' + deleted.size;
}

function showToast(msg) {
  const t = document.createElement('div');
  t.className = 'toast';
  t.textContent = msg;
  document.body.appendChild(t);
  setTimeout(() => t.remove(), 2000);
}

async function savePLY() {
  showToast('正在保存...');
  const buffer = buildPLY();
  const blob = new Blob([buffer], { type: 'application/octet-stream' });
  const formData = new FormData();
  formData.append('file', blob, 'point_cloud.ply');
  try {
    const resp = await fetch(SAVE_URL, { method: 'POST', body: formData });
    const data = await resp.json();
    if (data.ok) {
      showToast('保存成功! 已保存 ' + (numSplats - deleted.size) + ' 个点');
    } else {
      showToast('保存失败');
    }
  } catch (e) {
    showToast('保存失败: ' + e.message);
  }
}

// UI Event handlers
const selRect = document.getElementById('selection-rect');
const brushCursor = document.getElementById('brush-cursor');

function setMode(m) {
  mode = m;
  document.querySelectorAll('#toolbar button').forEach(b => b.classList.remove('active'));
  const btnMap = { orbit: 'btn-orbit', box: 'btn-box', click: 'btn-click', brush: 'btn-brush' };
  document.getElementById(btnMap[m])?.classList.add('active');
  canvas.style.cursor = m === 'orbit' ? 'grab' : m === 'brush' ? 'none' : 'crosshair';
  brushCursor.style.display = m === 'brush' ? 'block' : 'none';
}

document.getElementById('btn-orbit').onclick = () => setMode('orbit');
document.getElementById('btn-box').onclick = () => setMode('box');
document.getElementById('btn-click').onclick = () => setMode('click');
document.getElementById('btn-brush').onclick = () => setMode('brush');
document.getElementById('btn-delete').onclick = deleteSelected;
document.getElementById('btn-undo').onclick = undo;
document.getElementById('btn-save').onclick = savePLY;

const pointSizeSlider = document.getElementById('point-size-slider');
const pointSizeLabel = document.getElementById('point-size-label');
pointSizeSlider.addEventListener('input', () => {
  pointSizeLabel.textContent = pointSizeSlider.value;
  pointSizeMul = pointSizeSlider.value / 100;
  gl.uniform1f(locs.pointSize, Math.max(canvas.width, canvas.height) * pointSizeMul);
  render();
});

canvas.addEventListener('mousedown', (e) => {
  mouseDown = true;
  mouseBtn = e.button;
  lastMX = e.clientX;
  lastMY = e.clientY;
  if (mode === 'box') {
    selStartX = e.clientX;
    selStartY = e.clientY;
    selRect.style.display = 'block';
    selRect.style.left = e.clientX + 'px';
    selRect.style.top = e.clientY + 'px';
    selRect.style.width = '0';
    selRect.style.height = '0';
  }
  if (mode === 'brush') {
    brushPoints = [{ x: e.clientX, y: e.clientY }];
  }
  if (mode === 'click' && e.button === 0) {
    // Wait for mouseup to distinguish click from drag
  }
});

window.addEventListener('mousemove', (e) => {
  if (!mouseDown) {
    if (mode === 'brush') {
      brushCursor.style.left = (e.clientX - 15) + 'px';
      brushCursor.style.top = (e.clientY - 15) + 'px';
    }
    return;
  }
  const dx = e.clientX - lastMX, dy = e.clientY - lastMY;
  lastMX = e.clientX; lastMY = e.clientY;

  if (mode === 'orbit' || (mode !== 'orbit' && mouseBtn === 2)) {
    camRotY -= dx * 0.005;
    camRotX -= dy * 0.005;
    camRotX = Math.max(-Math.PI/2+0.01, Math.min(Math.PI/2-0.01, camRotX));
    updateCamera();
    render();
  }
  if (mode === 'box') {
    const w = e.clientX - selStartX, h = e.clientY - selStartY;
    selRect.style.left = (w < 0 ? e.clientX : selStartX) + 'px';
    selRect.style.top = (h < 0 ? e.clientY : selStartY) + 'px';
    selRect.style.width = Math.abs(w) + 'px';
    selRect.style.height = Math.abs(h) + 'px';
  }
  if (mode === 'brush') {
    brushPoints.push({ x: e.clientX, y: e.clientY });
    brushCursor.style.left = (e.clientX - 15) + 'px';
    brushCursor.style.top = (e.clientY - 15) + 'px';
  }
});

window.addEventListener('mouseup', (e) => {
  if (!mouseDown) return;
  mouseDown = false;

  if (mode === 'box' && e.button === 0) {
    selRect.style.display = 'none';
    const x1 = Math.min(selStartX, e.clientX), x2 = Math.max(selStartX, e.clientX);
    const y1 = Math.min(selStartY, e.clientY), y2 = Math.max(selStartY, e.clientY);
    if (x2 - x1 > 3 || y2 - y1 > 3) {
      selectInRect(x1, y1, x2, y2);
      render();
    }
  }
  if (mode === 'click' && e.button === 0) {
    const dx = Math.abs(e.clientX - lastMX), dy = Math.abs(e.clientY - lastMY);
    if (dx < 5 && dy < 5) {
      selectAtPoint(e.clientX, e.clientY);
      render();
    }
  }
  if (mode === 'brush' && e.button === 0) {
    if (brushPoints.length > 1) {
      selectAlongBrush(brushPoints);
      render();
    }
    brushPoints = [];
  }
});

canvas.addEventListener('wheel', (e) => {
  e.preventDefault();
  camDist *= 1 + e.deltaY * 0.001;
  camDist = Math.max(0.01, Math.min(200, camDist));
  updateCamera();
  render();
}, { passive: false });

canvas.addEventListener('contextmenu', e => e.preventDefault());

// Keyboard shortcuts
window.addEventListener('keydown', (e) => {
  if (e.key === 'Delete' || e.key === 'Backspace') { deleteSelected(); e.preventDefault(); }
  if (e.key === 'z' && (e.ctrlKey || e.metaKey)) { undo(); e.preventDefault(); }
  if (e.key === 's' && (e.ctrlKey || e.metaKey)) { savePLY(); e.preventDefault(); }
  if (e.key === '1') setMode('orbit');
  if (e.key === '2') setMode('box');
  if (e.key === '3') setMode('click');
  if (e.key === '4') setMode('brush');
  if (e.key === 'Escape') { selected.clear(); updateSelectionBuffer(); render(); updateInfo(); }
});

// Resize
function resize() {
  canvas.width = window.innerWidth * devicePixelRatio;
  canvas.height = window.innerHeight * devicePixelRatio;
  canvas.style.width = window.innerWidth + 'px';
  canvas.style.height = window.innerHeight + 'px';
  updateCamera();
  render();
}
window.addEventListener('resize', resize);

// Load PLY
async function loadPLY() {
  document.getElementById('info-splats').textContent = '加载中...';
  try {
    const resp = await fetch(PLY_URL);
    const buffer = await resp.arrayBuffer();
    window._origPlyBuffer = buffer;
    // Find header end for writer
    const view = new DataView(buffer);
    let headerStr = '';
    for (let i = 0; i < buffer.byteLength - 10; i++) {
      headerStr += String.fromCharCode(view.getUint8(i));
      if (headerStr.endsWith('end_header\\n')) {
        window._plyHeaderEnd = i + 1;
        break;
      }
    }
    parsePLY(buffer);
    initBuffers();
    updateSelectionBuffer();
    updateDeletedBuffer();
    updateCamera();
    resize();
    updateInfo();
    render();
    showToast('加载完成: ' + numSplats + ' 个点');
  } catch (e) {
    document.getElementById('info-splats').textContent = '加载失败: ' + e.message;
    console.error(e);
  }
}

loadPLY();

})();
</script>
</body>
</html>"""
