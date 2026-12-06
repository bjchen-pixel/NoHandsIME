@echo off
chcp 65001 >nul
rem Start WhisperTyper in the background (tray icon only, no console window).
rem Log: %APPDATA%\WhisperTyper\whispertyper.log
cd /d "%~dp0"
if not exist ".venv\pyvenv.cfg" (echo 請先執行 setup.bat & pause & exit /b 1)
rem Use the base interpreter's pythonw.exe: the venv launcher would open a console.
for /f "tokens=1,* delims==" %%a in ('findstr /b /c:"home" ".venv\pyvenv.cfg"') do set "PYHOME=%%b"
for /f "tokens=* delims= " %%a in ("%PYHOME%") do set "PYHOME=%%a"
if not exist "%PYHOME%\pythonw.exe" (echo 找不到 "%PYHOME%\pythonw.exe"，請重跑 setup.bat & pause & exit /b 1)
start "" "%PYHOME%\pythonw.exe" "%~dp0WhisperTyper.pyw"
