@echo off
rem Run Windows-version unit tests (no network, no microphone).
cd /d "%~dp0"
set PYTHONIOENCODING=utf-8
set WHISPERTYPER_NO_CLOUD=1
".venv\Scripts\python.exe" -m unittest discover -s tests -t . -v
