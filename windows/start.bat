@echo off
rem Original code page, for the language lookup on errors (PowerShell reports English under 65001).
for /f "tokens=*" %%c in ('chcp') do for %%n in (%%c) do set "WT_CP=%%n"
set "WT_CP=%WT_CP:.=%"
chcp 65001 >nul
rem Start WhisperTyper in the background (tray icon only, no console window).
rem Log: %APPDATA%\WhisperTyper\whispertyper.log
cd /d "%~dp0"
if not exist ".venv\pyvenv.cfg" goto :nosetup
rem Use the base interpreter's pythonw.exe: the venv launcher would open a console.
for /f "tokens=1,* delims==" %%a in ('findstr /b /c:"home" ".venv\pyvenv.cfg"') do set "PYHOME=%%b"
for /f "tokens=* delims= " %%a in ("%PYHOME%") do set "PYHOME=%%a"
if not exist "%PYHOME%\pythonw.exe" goto :nopython
start "" "%PYHOME%\pythonw.exe" "%~dp0WhisperTyper.pyw"
exit /b 0

rem Errors only: the language is looked up here, so a normal start stays fast.
rem Same rule as the app (text_en.py): Chinese for a zh display language, English otherwise.
:language
set "WT_LANG=%WHISPERTYPER_UI_LANG%"
if not defined WT_LANG (
    chcp %WT_CP% >nul
    for /f "delims=" %%l in ('powershell -NoProfile -Command "(Get-UICulture).TwoLetterISOLanguageName" 2^>nul') do set "WT_LANG=%%l"
    chcp 65001 >nul
)
if /i "%WT_LANG:~0,2%"=="zh" (set "WT_LANG=zh") else (set "WT_LANG=en")
exit /b 0

:nosetup
call :language
if "%WT_LANG%"=="zh" (echo 請先執行 setup.bat) else (echo Run setup.bat first.)
pause
exit /b 1

:nopython
call :language
if "%WT_LANG%"=="zh" (echo 找不到 "%PYHOME%\pythonw.exe"，請重跑 setup.bat) else (echo "%PYHOME%\pythonw.exe" not found; run setup.bat again.)
pause
exit /b 1
