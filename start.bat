@echo off
setlocal
title LaunchMind
cd /d "%~dp0"
set PYTHONUTF8=1
chcp 65001 >nul
set "PY=ai-sales-system\.venv\Scripts\python.exe"

if exist "%PY%" goto deps
echo  First run: creating the Python environment...
python -m venv ai-sales-system\.venv
if not exist "%PY%" goto fail
:deps
"%PY%" -c "import flask, rich, dotenv, requests, bs4, lxml, selenium" 2>nul
if not errorlevel 1 goto menu
echo  Installing packages, please wait...
"%PY%" -m pip install -q --disable-pip-version-check -r ai-sales-system\requirements.txt
if errorlevel 1 goto fail

:menu
if /i "%~1"=="demo" goto demo
if /i "%~1"=="live" goto live
echo.
echo  ================ LaunchMind ================
echo   [1] Run agents - DEMO (safe, nothing sent)
echo   [2] Open web UI (launch room + sales)
echo   [3] Run agents - LIVE (real GitHub PR + Slack)
echo   [0] Exit
echo  ============================================
set "CHOICE=0"
set /p "CHOICE= Choose: "
if "%CHOICE%"=="1" goto demo
if "%CHOICE%"=="2" goto dashboard
if "%CHOICE%"=="3" goto live
if "%CHOICE%"=="0" exit /b 0
goto menu

:demo
"%PY%" main.py --demo
goto next

:live
if not exist "ai-sales-system\.env" echo  No ai-sales-system\.env file found. Copy .env.example to .env first.
if not exist "ai-sales-system\.env" goto next
set "SURE="
set /p "SURE= This posts to real accounts. Type YES to continue: "
if /i not "%SURE%"=="YES" goto next
"%PY%" main.py
goto next

:dashboard
netstat -ano | findstr /r /c:"127.0.0.1:5000 .*LISTENING" >nul
if not errorlevel 1 goto openonly
"%PY%" -c "import sys; sys.path.insert(0, 'ai-sales-system'); from database import init_db; init_db()"
if errorlevel 1 goto fail
echo  Dashboard starting in a new window. Close that window to stop it.
start "LaunchMind Dashboard" "%PY%" ai-sales-system\dashboard\app.py
timeout /t 3 /nobreak >nul 2>&1
:openonly
start "" "http://localhost:5000/launch"
goto menu

:next
if "%~1"=="" goto menu
echo.
pause
exit /b 0

:fail
echo.
echo  Setup failed. Install Python 3.10+ (tick "Add to PATH") and try again.
pause
exit /b 1
