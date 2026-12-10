@echo off
chcp 65001 >nul
rem One-time setup: create .venv and install dependencies.
rem  - Dev checkout: needs uv on PATH (https://docs.astral.sh/uv/).
rem  - Installed copy: the installer ships uv.exe next to this file; Python and the
rem    download cache then live inside the install folder, so uninstall removes them.
rem Pass /installer to pause on failure (the installer window would otherwise vanish).
cd /d "%~dp0"
set "UV=uv"
if exist "%~dp0uv.exe" (
    set "UV=%~dp0uv.exe"
    set "UV_PYTHON_INSTALL_DIR=%~dp0python"
    set "UV_CACHE_DIR=%~dp0.uv-cache"
    set "UV_MANAGED_PYTHON=1"
) else (
    where uv >nul 2>nul || (echo 找不到 uv，請先安裝：winget install astral-sh.uv & exit /b 1)
)
echo [1/3] 準備 Python 3.12 ……
"%UV%" venv --python 3.12 --allow-existing .venv || goto :fail
echo [2/3] 安裝語音辨識元件 ……
"%UV%" pip install --python .venv\Scripts\python.exe -r requirements.txt || goto :fail
echo [3/3] 檢查顯示卡 ……
rem setup.log records only steps and exit codes (no user data), for troubleshooting.
set "LOG=%~dp0setup.log"
set "NVSMI="
if exist "%SystemRoot%\System32\nvidia-smi.exe" set "NVSMI=%SystemRoot%\System32\nvidia-smi.exe"
if not defined NVSMI for /f "delims=" %%n in ('where nvidia-smi 2^>nul') do if not defined NVSMI set "NVSMI=%%n"
echo %DATE% %TIME% nvidia-smi=[%NVSMI%] > "%LOG%"
if not defined NVSMI (
    echo 沒有偵測到 NVIDIA 顯示卡：使用 CPU 辨識（small 模型）。
) else (
    echo 偵測到 NVIDIA 顯示卡：安裝 CUDA 函式庫（約 2 GB）……
    "%UV%" pip install --python .venv\Scripts\python.exe -r requirements-gpu.txt
    if errorlevel 1 (
        echo gpu install failed >> "%LOG%"
        echo 顯示卡函式庫安裝失敗，將改用 CPU 辨識。
    ) else (
        echo gpu install ok >> "%LOG%"
    )
)
rem Dev checkout only (the installer registers the TSF text service itself): remind when it is missing.
if not exist "%~dp0uv.exe" (
    reg query "HKCR\CLSID\{F457ED4C-3091-41C9-8A4F-F04C15C38EF5}\InprocServer32" >nul 2>nul
    if errorlevel 1 (
        echo.
        echo 提醒：WhisperTyper 輸入法還沒註冊，講完的文字會改放剪貼簿並跳出視窗。
        echo 要自動打進輸入框，請照 README〈開發〉用 tsf\build.bat 編譯、tsf\register.ps1 註冊。
    )
)
echo.
echo 安裝完成。執行 start.bat 啟動（第一次會下載辨識模型：顯示卡 1.6 GB／CPU 480 MB）。
exit /b 0

:fail
echo.
echo 安裝失敗：請確認網路連線後再試一次。
if /i "%~1"=="/installer" pause
exit /b 1
