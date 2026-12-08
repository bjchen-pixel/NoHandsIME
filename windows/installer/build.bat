@echo off
chcp 65001 >nul
rem Build dist\WhisperTyper-Setup-<version>.exe (needs Inno Setup 6, uv, and windows\.venv).
rem The installer ships source + uv.exe only; Python, packages and models download on the
rem target machine. No API key is ever included.
cd /d "%~dp0"
if not exist "..\..\LICENSE" (echo 請在公開版（NoHandsIME）打包：私人版沒有 LICENSE、ADDITIONAL-TERMS.md、CREDITS.md。 & exit /b 1)
set "ISCC=%LOCALAPPDATA%\Programs\Inno Setup 6\ISCC.exe"
if not exist "%ISCC%" set "ISCC=%ProgramFiles(x86)%\Inno Setup 6\ISCC.exe"
if not exist "%ISCC%" (echo 找不到 Inno Setup 6：winget install JRSoftware.InnoSetup & exit /b 1)
set "UVEXE="
for /f "delims=" %%u in ('where uv.exe 2^>nul') do if not defined UVEXE set "UVEXE=%%u"
if not defined UVEXE (echo 找不到 uv.exe：winget install astral-sh.uv & exit /b 1)
if not exist build mkdir build
"..\.venv\Scripts\python.exe" make_icon.py build\WhisperTyper.ico || exit /b 1
"%ISCC%" /Q "/DUvExe=%UVEXE%" WhisperTyper.iss || exit /b 1
echo 完成：%~dp0dist
