@echo off
rem Opens the Lit Review Explorer via a small local web server (only reachable from this PC).
rem Served this way, PDFs open inside the app instead of being downloaded.
rem The server takes port 8765, or the next free port if another project's app is running, and opens the browser there.
cd /d "%~dp0"
set "PY=python"
if exist ".venv\Scripts\python.exe" set "PY=.venv\Scripts\python.exe"
start "Lit review server (close to stop)" /min "%PY%" scripts\serve.py 8765 --open
