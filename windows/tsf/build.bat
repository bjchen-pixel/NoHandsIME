@echo off
rem Build the WhisperTyper TSF text service (x64) into build\WhisperTyperTip-<version>.dll
rem   build.bat 1.4.0
rem   set WT_EXTRA_CFLAGS=/DWT_DEBUG   (debug build: diagnostics in %TEMP%\WhisperTyperTip-debug.log)
rem The version is part of the file name: a DLL loaded in running apps is locked,
rem so every release ships under a new name and is registered in place of the old one.
setlocal
cd /d "%~dp0"
set VERSION=%~1
if "%VERSION%"=="" (echo usage: build.bat ^<version^> & exit /b 2)
set "VSWHERE=%ProgramFiles(x86)%\Microsoft Visual Studio\Installer\vswhere.exe"
if exist "%VSWHERE%" for /f "usebackq delims=" %%i in (`"%VSWHERE%" -products * -latest -property installationPath`) do set "VS=%%i"
if not defined VS (echo Visual Studio 2022 Build Tools not found ^(C++ workload^) & exit /b 1)
call "%VS%\VC\Auxiliary\Build\vcvars64.bat" >nul || exit /b 1
if not exist build mkdir build
set CFLAGS=/nologo /O2 /EHsc /W4 /DUNICODE /D_UNICODE /MT /utf-8 %WT_EXTRA_CFLAGS%
set LIBS=ole32.lib oleaut32.lib uuid.lib advapi32.lib user32.lib
cl %CFLAGS% /LD whispertyper_tip.cpp /Fobuild\whispertyper_tip.obj /Fe:build\WhisperTyperTip-%VERSION%.dll /link /DEF:whispertyper_tip.def %LIBS% || exit /b 1
echo built build\WhisperTyperTip-%VERSION%.dll
