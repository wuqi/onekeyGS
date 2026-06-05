╔══════════════════════════════════════╗
║     onekeyGS 一键部署说明             ║
╚══════════════════════════════════════╝

【快速开始】

1. 双击运行 setup.bat
   自动下载安装以下组件 (首次约 3GB):
   - Python 3.12
   - Node.js 20
   - FFmpeg
   - COLMAP 3.9.1 (CUDA版，需要翻墙下载)
   - PyTorch + gsplat (需要 NVIDIA GPU)
   - splat-transform
   - 所有 Python/npm 依赖

2. 双击运行 launch.bat
   启动服务后访问 http://127.0.0.1:8000
   按 Ctrl+C 停止服务

3. 编辑 .env 文件确认工具路径

【系统要求】

- Windows 10/11 64位
- NVIDIA GPU + CUDA (COLMAP 和 gsplat 需要)
- 约 5GB 磁盘空间
- 网络连接 (首次下载)

【目录结构】

inst/
  setup.bat    - 部署脚本 (运行一次)
  launch.bat   - 启动脚本 (每次使用)
  README.txt   - 本文件
  tools/       - 自动下载的工具
  packages/    - Python 依赖包

【手动安装】

如果自动下载失败，可手动安装:

- COLMAP:
  https://github.com/colmap/colmap/releases
  解压到 inst/tools/colmap/

- gsplat:
  pip install torch torchvision --index-url https://download.pytorch.org/whl/cu124
  pip install gsplat

- splat-transform:
  npm install -g @antimatter15/splat-transform

【常见问题】

Q: COLMAP 下载失败?
A: 需要翻墙访问 GitHub，或手动下载后解压到 tools/colmap/

Q: 没有 NVIDIA GPU?
A: COLMAP 和 gsplat 无法使用，但可用 ONEKEYGS_MOCK_PIPELINE=true
   测试界面功能

Q: 端口被占用?
A: 修改 .env 中的 ONEKEYGS_PORT
