@echo off
rem UI language: the installer passes its own (en/cht); otherwise the Windows display language,
rem same rule as the app (text_en.py): Chinese for zh, English for anything else.
rem Looked up before chcp 65001: under the UTF-8 code page PowerShell reports English.
set "WT_LANG=%WHISPERTYPER_UI_LANG%"
if /i "%~2"=="cht" set "WT_LANG=zh"
if /i "%~2"=="en" set "WT_LANG=en"
if not defined WT_LANG for /f "delims=" %%l in ('powershell -NoProfile -Command "(Get-UICulture).TwoLetterISOLanguageName" 2^>nul') do set "WT_LANG=%%l"
if /i "%WT_LANG:~0,2%"=="zh" (set "WT_LANG=zh") else (set "WT_LANG=en")
chcp 65001 >nul
rem One-time setup: create .venv and install dependencies.
rem  - Dev checkout: needs uv on PATH (https://docs.astral.sh/uv/).
rem  - Installed copy: the installer ships uv.exe next to this file; Python and the
rem    download cache then live inside the install folder, so uninstall removes them.
rem Pass /installer to pause on failure (the installer window would otherwise vanish).
cd /d "%~dp0"
rem Messages avoid ASCII parentheses: they are echoed inside ( ) blocks.
if "%WT_LANG%"=="zh" (
    set "M_NOUV=找不到 uv，請先安裝：winget install astral-sh.uv"
    set "M_PY=[1/3] 準備 Python 3.12 ……"
    set "M_PKG=[2/3] 安裝語音辨識元件 ……"
    set "M_GPU=[3/3] 檢查顯示卡 ……"
    set "M_CPU=沒有偵測到 NVIDIA 顯示卡：使用 CPU 辨識（small 模型）。"
    set "M_CUDA=偵測到 NVIDIA 顯示卡：安裝 CUDA 函式庫（約 2 GB）……"
    set "M_CUDAFAIL=顯示卡函式庫安裝失敗，將改用 CPU 辨識。"
    set "M_TIP1=提醒：WhisperTyper 輸入法還沒註冊，講完的文字會改放剪貼簿並跳出視窗。"
    set "M_TIP2=要自動打進輸入框，請照 README〈開發〉用 tsf\build.bat 編譯、tsf\register.ps1 註冊。"
    set "M_DONE=安裝完成。執行 start.bat 啟動（第一次會下載辨識模型：顯示卡 1.6 GB／CPU 480 MB）。"
    set "M_FAIL=安裝失敗：請確認網路連線後再試一次。"
) else (
    set "M_NOUV=uv not found. Install it first: winget install astral-sh.uv"
    set "M_PY=[1/3] Preparing Python 3.12 ..."
    set "M_PKG=[2/3] Installing speech recognition components ..."
    set "M_GPU=[3/3] Checking the graphics card ..."
    set "M_CPU=No NVIDIA graphics card found: using CPU recognition, small model."
    set "M_CUDA=NVIDIA graphics card found: installing CUDA libraries, about 2 GB ..."
    set "M_CUDAFAIL=Graphics card libraries failed to install; using CPU recognition instead."
    set "M_TIP1=Note: the WhisperTyper input method is not registered yet, so text goes to the clipboard and a window opens."
    set "M_TIP2=To type into input boxes, build it with tsf\build.bat and register it with tsf\register.ps1, see README, Development."
    set "M_DONE=Installed. Run start.bat to start; the first start downloads the recognition model: 1.6 GB with a graphics card, 480 MB on CPU."
    set "M_FAIL=Installation failed: check your internet connection and try again."
)
set "UV=uv"
if exist "%~dp0uv.exe" (
    set "UV=%~dp0uv.exe"
    set "UV_PYTHON_INSTALL_DIR=%~dp0python"
    set "UV_CACHE_DIR=%~dp0.uv-cache"
    set "UV_MANAGED_PYTHON=1"
) else (
    where uv >nul 2>nul || (echo %M_NOUV% & exit /b 1)
)
echo %M_PY%
"%UV%" venv --python 3.12 --allow-existing .venv || goto :fail
echo %M_PKG%
"%UV%" pip install --python .venv\Scripts\python.exe -r requirements.txt || goto :fail
echo %M_GPU%
rem setup.log records only steps and exit codes (no user data), for troubleshooting.
set "LOG=%~dp0setup.log"
set "NVSMI="
if exist "%SystemRoot%\System32\nvidia-smi.exe" set "NVSMI=%SystemRoot%\System32\nvidia-smi.exe"
if not defined NVSMI for /f "delims=" %%n in ('where nvidia-smi 2^>nul') do if not defined NVSMI set "NVSMI=%%n"
echo %DATE% %TIME% nvidia-smi=[%NVSMI%] > "%LOG%"
if not defined NVSMI (
    echo %M_CPU%
) else (
    echo %M_CUDA%
    "%UV%" pip install --python .venv\Scripts\python.exe -r requirements-gpu.txt
    if errorlevel 1 (
        echo gpu install failed >> "%LOG%"
        echo %M_CUDAFAIL%
    ) else (
        echo gpu install ok >> "%LOG%"
    )
)
rem Dev checkout only (the installer registers the TSF text service itself): remind when it is missing.
if not exist "%~dp0uv.exe" (
    reg query "HKCR\CLSID\{F457ED4C-3091-41C9-8A4F-F04C15C38EF5}\InprocServer32" >nul 2>nul
    if errorlevel 1 (
        echo.
        echo %M_TIP1%
        echo %M_TIP2%
    )
)
echo.
echo %M_DONE%
exit /b 0

:fail
echo.
echo %M_FAIL%
if /i "%~1"=="/installer" pause
exit /b 1
