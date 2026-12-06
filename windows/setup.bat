@echo off
chcp 65001 >nul
rem One-time setup: create .venv and install dependencies (needs uv: https://docs.astral.sh/uv/).
cd /d "%~dp0"
where uv >nul 2>nul || (echo 找不到 uv，請先安裝：winget install astral-sh.uv & exit /b 1)
uv venv --python 3.12 .venv || exit /b 1
uv pip install --python .venv\Scripts\python.exe -r requirements.txt || exit /b 1
where nvidia-smi >nul 2>nul
if errorlevel 1 (
    echo 沒有偵測到 NVIDIA 顯示卡：使用 CPU 辨識（small 模型）。
) else (
    echo 偵測到 NVIDIA 顯示卡：安裝 CUDA 函式庫（約 2 GB）……
    uv pip install --python .venv\Scripts\python.exe -r requirements-gpu.txt || echo 顯示卡函式庫安裝失敗，將改用 CPU 辨識。
)
echo.
echo 安裝完成。執行 start.bat 啟動（第一次會下載辨識模型：顯示卡 1.6 GB／CPU 480 MB）。
