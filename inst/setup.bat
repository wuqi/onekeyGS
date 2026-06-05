@echo off
chcp 65001 >nul 2>&1
setlocal enabledelayedexpansion

:: ============================================================
::  onekeyGS 一键部署脚本
::  将 Python、Node.js、FFmpeg 安装到本地 inst 目录
:: ============================================================

set "ROOT=%~dp0.."
set "INST=%~dp0"
set "TOOLS=%INST%tools"
set "PKG=%INST%packages"
set "LOG=%INST%setup.log"

echo.
echo  ╔══════════════════════════════════════╗
echo  ║     onekeyGS 一键部署                ║
echo  ╚══════════════════════════════════════╝
echo.
echo [日志] %LOG%
echo.

:: ── 创建目录 ──
if not exist "%TOOLS%" mkdir "%TOOLS%"
if not exist "%PKG%" mkdir "%PKG%"

:: ── 1. Python ──
set "PYDIR=%TOOLS%\python"
set "PYEXE=%PYDIR%\python.exe"

if exist "%PYEXE%" (
    echo [√] Python 已存在，跳过
) else (
    echo [↓] 正在下载 Python 3.12.10 ...
    set "PY_URL=https://www.python.org/ftp/python/3.12.10/python-3.12.10-amd64.exe"
    set "PY_EXE=%TOOLS%\python-installer.exe"
    powershell -Command "[Net.ServicePointManager]::SecurityProtocol = [Net.SecurityProtocolType]::Tls12; Invoke-WebRequest -Uri '%PY_URL%' -OutFile '%PY_EXE%'" >> "%LOG%" 2>&1
    if errorlevel 1 (
        echo [×] Python 下载失败，请检查网络
        echo     手动下载: %PY_URL%
        echo     安装到: %PYDIR%
        pause & exit /b 1
    )
    echo [→] 正在安装 Python ...
    "%PY_EXE%" /quiet InstallAllUsers=0 TargetDir="%PYDIR%" PrependPath=0 Include_launcher=0 Include_test=0 Include_pip=1 >> "%LOG%" 2>&1
    del "%PY_EXE%" 2>nul
    if not exist "%PYEXE%" (
        echo [×] Python 安装失败，请查看 %LOG%
        pause & exit /b 1
    )
    echo [√] Python 安装完成
)

:: ── 2. pip 依赖 ──
echo.
echo [↓] 正在安装 Python 依赖 ...
"%PYEXE%" -m pip install --upgrade pip --no-warn-script-location -q >> "%LOG%" 2>&1

:: 基础依赖
"%PYEXE%" -m pip install ^
    fastapi>=0.110 ^
    "uvicorn[standard]>=0.29" ^
    aiosqlite>=0.20 ^
    pydantic-settings>=2.0 ^
    python-multipart>=0.0.9 ^
    --no-warn-script-location -q >> "%LOG%" 2>&1
if errorlevel 1 (
    echo [!] 基础依赖安装失败，尝试继续...
) else (
    echo [√] 基础依赖
)

:: 数据处理依赖 (numpy, scipy, opencv)
echo [→] 安装数据处理依赖 (numpy/scipy/opencv，可能需要几分钟) ...
"%PYEXE%" -m pip install numpy scipy opencv-python-headless --no-warn-script-location -q >> "%LOG%" 2>&1
if errorlevel 1 (
    echo [!] 数据处理依赖安装失败，请手动执行:
    echo     "%PYEXE%" -m pip install numpy scipy opencv-python-headless
) else (
    echo [√] 数据处理依赖
)

:: ── 3. Node.js ──
set "NODEDIR=%TOOLS%\node"
set "NPMEXE=%NODEDIR%\npm.cmd"

if exist "%NPMEXE%" (
    echo [√] Node.js 已存在，跳过
) else (
    echo [↓] 正在下载 Node.js v20 ...
    set "NODE_URL=https://nodejs.org/dist/v20.18.1/node-v20.18.1-win-x64.zip"
    set "NODE_ZIP=%TOOLS%\node.zip"
    powershell -Command "[Net.ServicePointManager]::SecurityProtocol = [Net.SecurityProtocolType]::Tls12; Invoke-WebRequest -Uri '%NODE_URL%' -OutFile '%NODE_ZIP%'" >> "%LOG%" 2>&1
    if errorlevel 1 (
        echo [×] Node.js 下载失败，请检查网络
        pause & exit /b 1
    )
    echo [→] 正在解压 Node.js ...
    powershell -Command "Expand-Archive -Path '%NODE_ZIP%' -DestinationPath '%TOOLS%' -Force; Move-Item '%TOOLS%\node-v20.18.1-win-x64' '%NODEDIR%' -Force" >> "%LOG%" 2>&1
    del "%NODE_ZIP%" 2>nul
    echo [√] Node.js 安装完成
)

:: ── 4. npm 依赖 ──
echo.
echo [↓] 正在安装 npm 依赖 ...
set "PATH=%NODEDIR%;%PATH%"
cd /d "%ROOT%"
"%NPMEXE%" install --no-fund --no-audit --loglevel=error >> "%LOG%" 2>&1
if errorlevel 1 (
    echo [!] npm install 失败，请查看 %LOG%
) else (
    echo [√] npm 依赖
)

:: ── 5. FFmpeg ──
set "FFDIR=%TOOLS%\ffmpeg"
set "FFEXE=%FFDIR%\bin\ffmpeg.exe"

if exist "%FFEXE%" (
    echo [√] FFmpeg 已存在，跳过
) else (
    echo [↓] 正在下载 FFmpeg ...
    set "FF_URL=https://www.gyan.dev/ffmpeg/builds/ffmpeg-release-essentials.zip"
    set "FF_ZIP=%TOOLS%\ffmpeg.zip"
    powershell -Command "[Net.ServicePointManager]::SecurityProtocol = [Net.SecurityProtocolType]::Tls12; Invoke-WebRequest -Uri '%FF_URL%' -OutFile '%FF_ZIP%'" >> "%LOG%" 2>&1
    if errorlevel 1 (
        echo [×] FFmpeg 下载失败，请手动下载:
        echo     %FF_URL%
        echo     解压到: %FFDIR%
    ) else (
        echo [→] 正在解压 FFmpeg ...
        powershell -Command "Expand-Archive -Path '%FF_ZIP%' -DestinationPath '%TOOLS%' -Force; $d = Get-ChildItem '%TOOLS%' -Directory | Where-Object { $_.Name -like 'ffmpeg-*' }; if ($d) { Rename-Item $d.FullName '%FFDIR%' }" >> "%LOG%" 2>&1
        del "%FF_ZIP%" 2>nul
        echo [√] FFmpeg 安装完成
    )
)

:: ── 6. COLMAP ──
set "COLMAPDIR=%TOOLS%\colmap"
set "COLMAPEXE=%COLMAPDIR%\bin\colmap.exe"

if exist "%COLMAPEXE%" (
    echo [√] COLMAP 已存在，跳过
) else (
    echo [↓] 正在下载 COLMAP 3.9.1 (CUDA版，约 300MB) ...
    set "COLMAP_URL=https://github.com/colmap/colmap/releases/download/3.9.1/COLMAP-3.9.1-windows-cuda.zip"
    set "COLMAP_ZIP=%TOOLS%\colmap.zip"
    powershell -Command "[Net.ServicePointManager]::SecurityProtocol = [Net.SecurityProtocolType]::Tls12; Invoke-WebRequest -Uri '%COLMAP_URL%' -OutFile '%COLMAP_ZIP%'" >> "%LOG%" 2>&1
    if errorlevel 1 (
        echo [!] COLMAP 下载失败 (需要翻墙或手动下载)
        echo     下载地址: %COLMAP_URL%
        echo     解压到: %COLMAPDIR%
    ) else (
        echo [→] 正在解压 COLMAP ...
        powershell -Command "Expand-Archive -Path '%COLMAP_ZIP%' -DestinationPath '%TOOLS%' -Force; $d = Get-ChildItem '%TOOLS%' -Directory | Where-Object { $_.Name -like 'COLMAP-*' }; if ($d) { Rename-Item $d.FullName '%COLMAPDIR%' }" >> "%LOG%" 2>&1
        del "%COLMAP_ZIP%" 2>nul
        if exist "%COLMAPEXE%" (
            echo [√] COLMAP 安装完成
        ) else (
            echo [!] COLMAP 解压异常，请手动检查 %TOOLS%
        )
    )
)

:: ── 7. gsplat ──
echo.
echo [→] 检测 GPU 环境 ...
nvidia-smi >nul 2>&1
if errorlevel 1 (
    echo [!] 未检测到 NVIDIA GPU，跳过 gsplat 安装
    echo     gsplat 需要 NVIDIA GPU + CUDA
    set "SKIP_GSPLAT=1"
) else (
    echo [√] 检测到 NVIDIA GPU
    set "SKIP_GSPLAT=0"
)

if "%SKIP_GSPLAT%"=="0" (
    echo [↓] 安装 PyTorch + gsplat (需要 CUDA，约 2GB) ...
    :: 先装 PyTorch (CUDA 12.4)
    "%PYEXE%" -m pip install torch torchvision --index-url https://download.pytorch.org/whl/cu124 --no-warn-script-location -q >> "%LOG%" 2>&1
    if errorlevel 1 (
        echo [!] PyTorch 安装失败，请手动执行:
        echo     "%PYEXE%" -m pip install torch torchvision --index-url https://download.pytorch.org/whl/cu124
    ) else (
        echo [√] PyTorch
        :: 装 gsplat
        "%PYEXE%" -m pip install gsplat --no-warn-script-location -q >> "%LOG%" 2>&1
        if errorlevel 1 (
            echo [!] gsplat 安装失败，请手动执行:
            echo     "%PYEXE%" -m pip install gsplat
        ) else (
            echo [√] gsplat
        )
    )
)

:: ── 8. splat-transform ──
echo.
echo [↓] 安装 splat-transform (PLY转SOG工具) ...
set "PATH=%NODEDIR%;%PATH%"
"%NPMEXE%" install -g @antimatter15/splat-transform --no-fund --no-audit --loglevel=error >> "%LOG%" 2>&1
if errorlevel 1 (
    echo [!] splat-transform 安装失败，请手动执行:
    echo     npm install -g @antimatter15/splat-transform
) else (
    echo [√] splat-transform
)

:: ── 9. 生成 .env ──
set "ENVFILE=%ROOT%\.env"
echo.

:: 检测 splat-transform 路径
set "STPATH=splat-transform"
for /f "delims=" %%i in ('npm root -g 2^>nul') do set "NPM_GLOBAL=%%i"
if exist "%NPM_GLOBAL%\@antimatter15\splat-transform\splat-transform.cmd" (
    set "STPATH=%NPM_GLOBAL%\@antimatter15\splat-transform\splat-transform.cmd"
) else if exist "%APPDATA%\npm\splat-transform.cmd" (
    set "STPATH=%APPDATA%\npm\splat-transform.cmd"
)

:: 检测 gsplat 路径
set "GSPATH="
for /f "delims=" %%i in ('"%PYEXE%" -c "import gsplat,os;print(os.path.dirname(gsplat.__file__))" 2^>nul') do set "GS_DIR=%%i"
if defined GS_DIR (
    if exist "%GS_DIR%\examples\simple_trainer.py" set "GSPATH=%GS_DIR%\examples\simple_trainer.py"
)

if not exist "%ENVFILE%" (
    echo [→] 生成默认配置 ...
    (
        echo # onekeyGS config
        echo # Server
        echo ONEKEYGS_HOST=127.0.0.1
        echo ONEKEYGS_PORT=8000
        echo.
        echo # Tool paths
        echo ONEKEYGS_FFMPEG_PATH=%FFEXE%
        echo ONEKEYGS_FFPROBE_PATH=%FFDIR%\bin\ffprobe.exe
        echo ONEKEYGS_COLMAP_PATH=%COLMAPEXE%
        echo ONEKEYGS_COLMAP_LIB_PATH=%COLMAPDIR%\lib
        echo ONEKEYGS_SPLAT_TRANSFORM_PATH=%STPATH%
        echo ONEKEYGS_GSPLAT_SCRIPT=%GSPATH%
        echo.
        echo # Pipeline
        echo ONEKEYGS_FRAME_FPS=2
        echo ONEKEYGS_GPU_INDEX=0
        echo ONEKEYGS_GSPLAT_MAX_STEPS=7000
        echo ONEKEYGS_CLEANUP_INTERMEDIATE=true
        echo ONEKEYGS_OUTLIER_REMOVAL=true
        echo ONEKEYGS_OUTLIER_SIGMA=2.0
        echo.
        echo # Mock mode
        echo ONEKEYGS_MOCK_PIPELINE=false
        echo ONEKEYGS_BLUR_FILTER=True
        echo ONEKEYGS_BLUR_REMOVE_PCT=10
    ) > "%ENVFILE%"
    echo [√] 已生成 .env (请按需修改)
) else (
    echo [√] .env 已存在，跳过
)

:: ── 完成 ──
echo.
echo  ╔══════════════════════════════════════╗
echo  ║     部署完成！                        ║
echo  ╠══════════════════════════════════════╣
echo  ║  运行 launch.bat 启动服务             ║
echo  ║                                      ║
echo  ║  已安装:                               ║
echo  ║  - Python 3.12                        ║
echo  ║  - Node.js 20                         ║
echo  ║  - FFmpeg                             ║
if exist "%COLMAPEXE%" (
echo  ║  - COLMAP 3.9.1                       ║
) else (
echo  ║  - COLMAP (未安装，需手动安装)         ║
)
echo  ║  - PyTorch + gsplat                   ║
echo  ║  - splat-transform                    ║
echo  ║                                      ║
echo  ║  配置文件: .env                        ║
echo  ╚══════════════════════════════════════╝
echo.
pause
