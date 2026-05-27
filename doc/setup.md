# onekeyGS 安装与启动说明

## 环境要求

### 硬件
- **GPU**: NVIDIA GPU，显存 >= 8GB (推荐 12GB+)
- **内存**: >= 16GB
- **磁盘**: >= 50GB 可用空间 (单个3DGS项目约占 2-5GB)

### 软件
- **Docker** + **Docker Compose** (推荐方式)
- 或 **Python 3.10+** + **CUDA 12.x** + 手动安装各工具 (本地方式)

---

## 方式一: Docker 一键部署 (推荐)

### 前置条件
1. 安装 [Docker Desktop](https://www.docker.com/products/docker-desktop/) (Windows/Mac) 或 Docker Engine (Linux)
2. 安装 [NVIDIA Container Toolkit](https://docs.nvidia.com/datacenter/cloud-native/container-toolkit/install-guide.html)

```bash
# 验证 Docker
docker --version

# 验证 NVIDIA Container Toolkit
docker run --rm --gpus all nvidia/cuda:12.4.1-base-ubuntu22.04 nvidia-smi
```

### 启动

```bash
# 克隆项目
git clone <repo-url> onekeyGS
cd onekeyGS

# 一键启动 (首次会构建镜像, 耗时较长)
docker compose up --build
```

构建完成后浏览器打开: **http://localhost:8000**

### 后台运行

```bash
docker compose up -d --build
```

### 停止

```bash
docker compose down
```

### 查看日志

```bash
docker compose logs -f onekeygs
```

---

## 方式二: 本地安装

### 1. 安装系统工具

#### FFmpeg
```bash
# Windows (winget)
winget install FFmpeg

# Windows (choco)
choco install ffmpeg

# Ubuntu
sudo apt install ffmpeg

# macOS
brew install ffmpeg
```

#### COLMAP
```bash
# Windows: 下载安装包
# https://github.com/colmap/colmap/releases

# Ubuntu (apt, 可能版本较旧)
sudo apt install colmap

# Ubuntu (推荐: 从源码编译以支持CUDA)
# 参考 https://colmap.github.io/install.html

# macOS
brew install colmap
```

#### Node.js (splat-transform 需要)
```bash
# Windows: https://nodejs.org/ 下载 LTS 版本
# 或使用 nvm:
winget install CoreyButler.NVMforWindows
nvm install 20
nvm use 20

# Ubuntu
curl -fsSL https://deb.nodesource.com/setup_20.x | sudo bash -
sudo apt install nodejs

# macOS
brew install node
```

#### splat-transform
```bash
npm install -g @playcanvas/splat-transform
# 验证
splat-transform --help
```

#### gsplat

```bash
# 安装 PyTorch (CUDA 12.4)
pip install torch torchvision --index-url https://download.pytorch.org/whl/cu124

# 方式A: pip 安装 (简单, 但可能不含CUDA加速)
pip install gsplat

# 方式B: 源码安装 (推荐, 确保CUDA支持)
git clone https://github.com/nerfstudio-project/gsplat.git
cd gsplat
pip install -e .
```

### 2. 安装 Python 依赖

```bash
cd onekeyGS
pip install -r requirements.txt
```

### 3. 配置

复制并编辑配置文件:
```bash
cp .env.example .env
```

编辑 `.env`, 重点配置:

```env
# gsplat脚本路径 (必须指向实际路径)
ONEKEYGS_GSPLAT_SCRIPT=/path/to/gsplat/examples/simple_trainer.py

# 如果工具不在PATH中, 指定完整路径
ONEKEYGS_FFMPEG_PATH=/usr/bin/ffmpeg
ONEKEYGS_COLMAP_PATH=/usr/local/bin/colmap
ONEKEYGS_SPLAT_TRANSFORM_PATH=/usr/local/bin/splat-transform
```

**查找 gsplat 脚本路径:**
```bash
# 如果pip安装
python -c "import gsplat; print(gsplat.__file__)"
# 脚本在同级目录的 examples/simple_trainer.py

# 如果源码安装
ls gsplat/examples/simple_trainer.py
```

### 4. 启动

```bash
python -m app.main
```

浏览器打开: **http://localhost:8000**

---

## 无 GPU 测试模式

如果没有 GPU, 可以用 mock 模式测试 Web 层功能:

```bash
# Docker
ONEKEYGS_MOCK_PIPELINE=true docker compose up

# 本地
set ONEKEYGS_MOCK_PIPELINE=true   # Windows CMD
$env:ONEKEYGS_MOCK_PIPELINE="true"  # PowerShell
python -m app.main
```

Mock 模式会模拟完整的流水线进度, 但不实际调用任何工具。

---

## 使用说明

### 上传视频
1. 打开浏览器 http://localhost:8000
2. 在"上传"页面拖入视频文件 (mp4/mov/avi/mkv)
3. 或点击"选择视频"按钮

### 上传图片文件夹
1. 拖入包含图片的文件夹
2. 或点击"选择图片文件夹"按钮

### 查看任务进度
- 切换到"任务"页面
- 每个阶段显示实时进度: 抽帧 → 特征提取 → 特征匹配 → 稀疏重建 → 去畸变 → 3DGS训练 → 压缩
- 一次只运行一个任务, 其他自动排队

### 查看 3D 结果
- 任务完成后切换到"相册"页面
- 点击项目卡片打开 PlayCanvas 3D 查看器
- 鼠标拖拽旋转, 滚轮缩放

### 删除任务
- 任务卡片右下角"删除"按钮
- 会同时删除所有关联文件

---

## 配置参数说明

| 参数 | 默认值 | 说明 |
|------|--------|------|
| `ONEKEYGS_HOST` | `127.0.0.1` | 监听地址, Docker中设为 `0.0.0.0` |
| `ONEKEYGS_PORT` | `8000` | 监听端口 |
| `ONEKEYGS_FRAME_FPS` | `2` | 视频抽帧帧率, 越高帧数越多, 处理越慢 |
| `ONEKEYGS_GPU_INDEX` | `0` | GPU 索引, 多卡时指定 |
| `ONEKEYGS_GSPLAT_MAX_STEPS` | `7000` | 训练步数, 越多质量越好但越慢 |
| `ONEKEYGS_CLEANUP_INTERMEDIATE` | `true` | 完成后清理中间文件 |
| `ONEKEYGS_MOCK_PIPELINE` | `false` | Mock模式, 不调用实际工具 |

---

## 常见问题

### COLMAP 报错 "No GPU device available"
- 确认安装的 COLMAP 编译时启用了 CUDA
- 或设置 `ONEKEYGS_COLMAP_PATH` 指向带 CUDA 的版本

### gsplat 报错 "CUDA out of memory"
- 减少 `ONEKEYGS_GSPLAT_MAX_STEPS` (如 3000)
- 减少输入图片/视频分辨率
- 降低 `ONEKEYGS_FRAME_FPS` (如 1)

### 上传大文件很慢
- 分块上传每块 4MB, 本地网络正常
- 如果是 Docker, 确认 volume 挂载路径在 SSD 上

### splat-transform 找不到
```bash
# 确认安装
which splat-transform  # Linux/Mac
where splat-transform  # Windows

# 如果npm全局安装路径不在PATH中
npm config get prefix
# 将输出路径下的 bin/ 加入 PATH
```
