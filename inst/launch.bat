@echo off
chcp 65001 >nul 2>&1
setlocal

set "ROOT=%~dp0.."
set "TOOLS=%~dp0tools"
set "PYEXE=%TOOLS%\python\python.exe"
set "NODEDIR=%TOOLS%\node"
set "FFDIR=%TOOLS%\ffmpeg"

:: 检查 Python
if not exist "%PYEXE%" (
    echo [×] 未找到 Python，请先运行 setup.bat
    pause & exit /b 1
)

:: 设置 PATH
set "PATH=%TOOLS%\python;%TOOLS%\python\Scripts;%NODEDIR%;%FFDIR%\bin;%TOOLS%\colmap;%TOOLS%\colmap\bin;%PATH%"

:: 进入项目目录
cd /d "%ROOT%"

echo.
echo  ╔══════════════════════════════════════╗
echo  ║     onekeyGS 启动中...               ║
echo  ╚══════════════════════════════════════╝
echo.
echo  访问地址: http://127.0.0.1:8000
echo  按 Ctrl+C 停止
echo.

"%PYEXE%" -m uvicorn app.main:app --host 127.0.0.1 --port 8000 --reload
