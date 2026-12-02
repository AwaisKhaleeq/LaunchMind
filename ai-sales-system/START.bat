@echo off
title ConvoSol AI Sales System
color 0a
cd /d "%~dp0"
set PYTHONUTF8=1
set "PY=.venv\Scripts\python.exe"

echo  [1/3] Checking environment...
if not exist "%PY%" python -m venv .venv
if not exist "%PY%" goto fail
"%PY%" -m pip install -q --disable-pip-version-check -r requirements.txt
if errorlevel 1 goto fail

echo  [2/3] Initializing database...
"%PY%" -c "from database import init_db; init_db()"
if errorlevel 1 goto fail

echo  [3/3] Starting Dashboard...
echo.
echo    OPEN YOUR BROWSER: http://localhost:5000
echo    Press Ctrl+C to stop
echo.
start "" "http://localhost:5000/launch"
"%PY%" dashboard\app.py
pause
exit /b 0

:fail
echo.
echo  Setup failed. Make sure Python 3.10+ is installed and on PATH.
pause
exit /b 1
