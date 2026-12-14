@echo off
setlocal EnableExtensions
cd /d "%~dp0"

REM --- 1. Ensure a working .venv exists and matches THIS PC + folder ---
if not exist ".venv\Scripts\python.exe" goto auto_setup
".venv\Scripts\python.exe" -c "import os, sys, uvicorn, fastapi, joblib, sklearn, pandas, matplotlib, requests, dotenv, src.app; ok = os.path.normcase(os.path.realpath(sys.prefix)) == os.path.normcase(os.path.realpath('.venv')); raise SystemExit(0 if ok else 1)" >nul 2>&1
if errorlevel 1 goto auto_setup
goto venv_ready

:auto_setup
echo [INFO] First run on this PC (or folder moved/updated).
echo        Running portable setup automatically...
echo.
call "%~dp0setup.bat" --no-pause
if errorlevel 1 goto fail_start
if not exist ".venv\Scripts\python.exe" goto fail_start

:venv_ready
set "PY_EXE=.venv\Scripts\python.exe"

REM --- 2. Pick port 8000 if free, otherwise first free port in 8001-8010 ---
set "PORT="
for %%P in (8000 8001 8002 8003 8004 8005 8006 8007 8008 8009 8010) do call :check_port %%P
if not defined PORT set "PORT=8000"

echo ==================================================
echo   Starting AquaDoc Dashboard + Firebase + Telegram
echo   URL: http://127.0.0.1:%PORT%
echo   Press Ctrl+C in this window to stop the server.
echo ==================================================
echo.

REM Open browser after a short delay (ping works in all shells)
start "" cmd /c "ping -n 3 127.0.0.1 >nul && start http://127.0.0.1:%PORT%"

"%PY_EXE%" -m uvicorn src.app:app --host 127.0.0.1 --port %PORT%
if errorlevel 1 goto fail_start
exit /b 0

:check_port
if defined PORT exit /b 0
"%PY_EXE%" -c "import socket, sys; s=socket.socket(); s.bind(('127.0.0.1', int(sys.argv[1]))); s.close()" %1 >nul 2>&1
if not errorlevel 1 set "PORT=%1"
exit /b 0

:fail_start
echo.
echo [ERROR] AquaDoc failed to start. Double-click setup.bat directly to see details.
pause
exit /b 1
