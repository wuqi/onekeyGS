# onekeyGS — 本地一键 3DGS 转换管理平台

## Context

本地 Web 管理套件，将视频/图片一键转换为 3D Gaussian Splatting 的 .sog 格式，提供相册式浏览。

## 技术栈

- **后端**: Python FastAPI + SQLite + threading worker
- **前端**: 原生 HTML/CSS/JS，无框架
- **查看器**: PlayCanvas Engine (CDN 加载)
- **外部工具**: ffmpeg, COLMAP, gsplat, splat-transform
- **部署**: Docker Compose (NVIDIA Container Toolkit)

## 整体架构

```
┌─────────────────────────────────────────────┐
│  浏览器 (前端 SPA)                           │
│  #upload  #tasks  #gallery                   │
└──────────┬──────────────────────────────────┘
           │ REST API + SSE
┌──────────▼──────────────────────────────────┐
│  FastAPI 服务 (main.py)                      │
│  ├── routers/upload.py   (分块上传)          │
│  ├── routers/tasks.py    (任务CRUD + SSE)    │
│  └── routers/gallery.py  (相册 + SOG服务)    │
├─────────────────────────────────────────────┤
│  Worker Thread (worker.py)                   │
│  └── PipelineRunner (pipeline.py)            │
│      FFmpeg → COLMAP → gsplat → splat-transform │
├─────────────────────────────────────────────┤
│  SQLite (WAL模式) + projects/ 文件存储        │
└─────────────────────────────────────────────┘
```

## 流水线步骤

| 阶段 | 工具 | 输入 | 输出 | 进度解析 |
|------|------|------|------|---------|
| 抽帧 | ffmpeg | 视频文件 | frames/*.jpg | `frame=\s*(\d+)` |
| 特征提取 | colmap feature_extractor | 图片目录 | database.db | `Processed file [N/M]` |
| 特征匹配 | colmap sequential/exhaustive_matcher | database.db | database.db | `Matching image [N/M]` |
| 稀疏重建 | colmap mapper | database.db + 图片 | sparse/0/*.bin | `Registering image [N/M]` |
| 3DGS训练 | gsplat | COLMAP输出 | point_cloud.ply | `Step N/M, loss=X` |
| 压缩 | splat-transform | .ply | .sog | 输出解析 |
| 后处理 | Python | .sog | 解压sog + 缩略图 | — |

## 目录结构

```
onekeyGS/
├── app/
│   ├── main.py              # FastAPI入口 + lifespan
│   ├── config.py            # Settings (路径/端口/工具路径)
│   ├── database.py          # SQLite schema + CRUD
│   ├── models.py            # Pydantic模型
│   ├── pipeline.py          # PipelineRunner 流水线编排
│   ├── worker.py            # 后台worker线程
│   ├── parsers.py           # 4个工具的stdout进度解析
│   ├── event_bus.py         # SSE pub/sub (线程安全)
│   └── routers/
│       ├── upload.py        # POST /api/upload/init|chunk|complete
│       ├── tasks.py         # GET/DELETE /api/tasks + SSE
│       └── gallery.py       # GET /api/gallery + SOG文件服务
├── static/
│   ├── index.html           # SPA主页
│   ├── css/style.css
│   └── js/
│       ├── app.js           # 路由 + SSE + 任务渲染
│       ├── upload.js        # 拖拽+文件夹分块上传
│       └── gallery.js       # 相册网格
├── templates/
│   └── viewer.html          # PlayCanvas SOG查看器
├── Dockerfile               # CUDA + COLMAP + ffmpeg + gsplat + splat-transform
├── docker-compose.yml       # 一键启动，GPU透传，卷挂载
├── requirements.txt
├── .env.example             # 配置说明模板
└── .gitignore
```

## API 设计

### 上传
- `POST /api/upload/init` — 创建任务，返回 task_id
- `POST /api/upload/{task_id}/chunk` — 分块上传 (4MB/块)
- `POST /api/upload/{task_id}/complete` — 合并文件，状态→queued
- `POST /api/upload/{task_id}/folder` — 文件夹批量上传 (webkitdirectory)

### 任务
- `GET /api/tasks` — 任务列表 (可选 status 过滤)
- `GET /api/tasks/{task_id}` — 任务详情
- `DELETE /api/tasks/{task_id}` — 删除任务+文件
- `GET /api/tasks/{task_id}/events` — SSE 实时进度

### 相册
- `GET /api/gallery` — 已完成项目列表
- `GET /api/gallery/{task_id}/thumbnail` — 缩略图
- `GET /api/gallery/{task_id}/sog/{filename}` — SOG文件服务
- `GET /api/viewer/{task_id}` — PlayCanvas查看器页面

## 数据库 (SQLite, 单表)

```sql
CREATE TABLE tasks (
    id TEXT PRIMARY KEY,
    name TEXT NOT NULL,
    status TEXT NOT NULL DEFAULT 'queued',
    stage TEXT,
    progress REAL DEFAULT 0.0,
    progress_detail TEXT,       -- JSON: {"epoch":5,"total":30,"loss":0.02}
    input_type TEXT,             -- 'video' | 'images'
    input_filename TEXT,
    error_message TEXT,
    created_at TEXT NOT NULL,
    updated_at TEXT NOT NULL,
    completed_at TEXT,
    cleanup_done INTEGER DEFAULT 0
);
```

## 关键设计决策

1. **单worker线程** — 单GPU约束，无需Celery，threading.Thread轮询即可
2. **SSE > WebSocket** — 单向推送，更简单，FastAPI StreamingResponse
3. **SQLite WAL模式** — worker写 + FastAPI读，并发安全
4. **分块上传** — 4MB/块，支持大视频/文件夹
5. **SOG解压服务** — .sog是ZIP，解压后提供meta.json+webp，支持渐进加载
6. **subprocess.Popen** — 合并stdout/stderr，统一解析进度
7. **CREATE_NO_WINDOW** — Windows下不弹控制台窗口
8. **Docker部署** — 所有工具(CUDA/COLMAP/ffmpeg/gsplat/splat-transform)打包，一键启动
9. **默认清理** — 完成后自动删除 frames/ 和 colmap/，只保留 raw/ 和 output/

## 前端设计

单页三视图 (hash路由):
- **#upload** — 拖拽区，支持视频(mp4/mov/avi/mkv)、图片文件夹(webkitdirectory)、zip
- **#tasks** — 任务卡片列表，进度条+SSE实时更新，排队提示
- **#gallery** — 网格相册，点击打开PlayCanvas 3D查看器

### 文件夹拖拽上传实现

使用 `webkitdirectory` API + 拖拽事件:
- 拖拽文件夹时读取 `DataTransferItem.webkitGetAsEntry()` 获取目录树
- 递归遍历所有文件，按相对路径打包上传
- 前端将文件夹内容作为 multipart 批量上传，后端保持目录结构
- 同时支持传统文件拖拽(单个视频/zip)

## Docker 部署

### Dockerfile

基于 `nvidia/cuda:12.x-devel-ubuntu22.04`，安装:
- ffmpeg (apt)
- COLMAP (apt 或编译)
- gsplat (pip, 从源码安装带CUDA)
- splat-transform (npm)
- Python依赖 (requirements.txt)

### docker-compose.yml

```yaml
services:
  onekeygs:
    build: .
    ports:
      - "8000:8000"
    volumes:
      - ./projects:/app/projects
      - ./onekeygs.db:/app/onekeygs.db
    deploy:
      resources:
        reservations:
          devices:
            - driver: nvidia
              count: 1
              capabilities: [gpu]
    environment:
      - ONEKEYGS_HOST=0.0.0.0
```

### 配置说明 (.env.example)

```env
# 服务配置
ONEKEYGS_HOST=0.0.0.0
ONEKEYGS_PORT=8000

# 工具路径 (Docker内已配置，本地运行需修改)
ONEKEYGS_FFMPEG_PATH=ffmpeg
ONEKEYGS_COLMAP_PATH=colmap
ONEKEYGS_SPLAT_TRANSFORM_PATH=splat-transform
ONEKEYGS_GSPLAT_SCRIPT=/opt/gsplat/examples/simple_trainer.py

# 流水线参数
ONEKEYGS_FRAME_FPS=2
ONEKEYGS_GPU_INDEX=0
ONEKEYGS_GSPLAT_MAX_STEPS=7000
ONEKEYGS_CLEANUP_INTERMEDIATE=true
```

## 实现顺序

| Phase | 文件 | 说明 |
|-------|------|------|
| 1 | app/config.py, app/database.py, app/models.py | 基础设施 |
| 2 | app/parsers.py, app/pipeline.py | 流水线核心 |
| 3 | app/event_bus.py, app/worker.py | 后台任务 |
| 4 | app/routers/upload.py, tasks.py, gallery.py | API层 |
| 5 | app/main.py | 组装启动 |
| 6 | static/* , templates/viewer.html | 前端 (含文件夹拖拽) |
| 7 | Dockerfile, docker-compose.yml, .env.example | Docker部署 |
| 8 | requirements.txt, .gitignore | 配置 |

## 依赖

```
fastapi>=0.110
uvicorn[standard]>=0.29
aiosqlite>=0.20
pydantic-settings>=2.0
python-multipart>=0.0.9
```

## 启动方式

### Docker 一键启动
```bash
docker compose up --build
```
浏览器打开 http://localhost:8000

### 本地启动
```bash
pip install -r requirements.txt
python -m app.main
```

### 无GPU Mock模式
```bash
set ONEKEYGS_MOCK_PIPELINE=true
python -m app.main
```

## 验证流程

1. 拖入短视频或图片文件夹 → 任务开始，进度条实时更新
2. 完成后自动清理中间文件 → 相册出现新项目
3. 点击项目 → PlayCanvas 3D查看器打开 .sog
4. 上传第二个任务 → 显示"排队中"等待当前完成
5. 删除任务 → 文件和记录全部清理
