@echo off
rem Build the TSF spike (x64): keyboard TIP, speech-category TIP, and tipctl.exe.
setlocal
cd /d "%~dp0"
for /f "usebackq delims=" %%i in (`"%ProgramFiles(x86)%\Microsoft Visual Studio\Installer\vswhere.exe" -products * -latest -property installationPath`) do set "VS=%%i"
if not defined VS (echo Visual Studio Build Tools not found & exit /b 1)
call "%VS%\VC\Auxiliary\Build\vcvars64.bat" >nul || exit /b 1
if not exist build mkdir build
set CFLAGS=/nologo /O2 /EHsc /W3 /DUNICODE /D_UNICODE /MT /utf-8
set LIBS=ole32.lib oleaut32.lib uuid.lib advapi32.lib user32.lib
rem A DLL that is loaded in running apps cannot be overwritten: build under a new name if %1 is given.
set SUFFIX=%~1
cl %CFLAGS% /LD whispertyper_tip.cpp /Fobuild\kbd.obj /Fe:build\whispertyper_tip%SUFFIX%.dll /link /DEF:whispertyper_tip.def %LIBS% || exit /b 1
cl %CFLAGS% /DWT_SPEECH /LD whispertyper_tip.cpp /Fobuild\speech.obj /Fe:build\whispertyper_tip_speech%SUFFIX%.dll /link /DEF:whispertyper_tip.def %LIBS% || exit /b 1
cl %CFLAGS% tipctl.cpp /Fobuild\tipctl.obj /Fe:build\tipctl.exe /link %LIBS% || exit /b 1
echo built OK
