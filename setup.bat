@echo off
setlocal EnableExtensions
cd /d "%~dp0"

set "NO_PAUSE=0"
if /i "%~1"=="--no-pause" set "NO_PAUSE=1"

echo ==================================================
echo   AquaDoc - Portable Setup (Any Windows PC)
echo ==================================================
echo.

REM --- 0. Locate Python 3.10+ (even if not in PATH or under Conda) ---
set "SYS_PY_EXE="
set "SYS_PY_ARG="

call :try_cmd py -3.12
if not defined SYS_PY_EXE call :try_cmd py -3.11
if not defined SYS_PY_EXE call :try_cmd py -3.13
if not defined SYS_PY_EXE call :try_cmd py -3
if not defined SYS_PY_EXE call :try_cmd python
if not defined SYS_PY_EXE call :try_cmd python3

if not defined SYS_PY_EXE (
    for /d %%D in ("%LOCALAPPDATA%\Programs\Python\Python3*") do call :try_exe "%%~fD\python.exe"
)
if not defined SYS_PY_EXE (
    for /d %%D in ("C:\Program Files\Python3*") do call :try_exe "%%~fD\python.exe"
)
if not defined SYS_PY_EXE (
    for /d %%D in ("C:\Python3*") do call :try_exe "%%~fD\python.exe"
)
if not defined SYS_PY_EXE call :try_exe "%USERPROFILE%\miniconda3\python.exe"
if not defined SYS_PY_EXE call :try_exe "%USERPROFILE%\anaconda3\python.exe"
if not defined SYS_PY_EXE call :try_exe "C:\ProgramData\miniconda3\python.exe"
if not defined SYS_PY_EXE call :try_exe "C:\ProgramData\anaconda3\python.exe"

if not defined SYS_PY_EXE goto fail_python

echo Using Python: %SYS_PY_EXE% %SYS_PY_ARG%
"%SYS_PY_EXE%" %SYS_PY_ARG% --version
echo.

REM --- 1. Create or rebuild .venv (auto-fixes .venv moved/copied from another PC) ---
if not exist ".venv\Scripts\python.exe" goto check_corrupt_venv
".venv\Scripts\python.exe" -c "import os, sys; ok = sys.version_info >= (3, 10) and os.path.normcase(os.path.realpath(sys.prefix)) == os.path.normcase(os.path.realpath('.venv')); raise SystemExit(0 if ok else 1)" >nul 2>&1
if errorlevel 1 goto rebuild_venv
echo [1/4] Virtual environment .venv is valid for this PC.
goto install_deps

:check_corrupt_venv
if exist ".venv" goto rebuild_venv
goto create_venv

:rebuild_venv
echo [1/4] Existing .venv is broken or from another PC. Rebuilding...
rmdir /s /q ".venv" 2>nul

:create_venv
echo [1/4] Creating virtual environment in .venv...
"%SYS_PY_EXE%" %SYS_PY_ARG% -m venv ".venv"
if errorlevel 1 goto fail_venv

:install_deps
echo.
echo [2/4] Upgrading pip and installing Python libraries...
".venv\Scripts\python.exe" -m pip install --upgrade pip --retries 10 --timeout 60
".venv\Scripts\python.exe" -m pip install --prefer-binary --retries 10 --timeout 60 -r requirements.txt
if not errorlevel 1 goto verify_models

echo [WARN] First install attempt failed. Retrying once in 3 seconds...
ping -n 4 127.0.0.1 >nul
".venv\Scripts\python.exe" -m pip install --prefer-binary --retries 10 --timeout 60 -r requirements.txt
if errorlevel 1 goto fail_pip

:verify_models
echo.
echo [3/4] Verifying AquaDoc app and AI models...
".venv\Scripts\python.exe" -c "import src.app" >nul 2>&1
if not errorlevel 1 goto models_ok

echo [NOTE] Rebuilding AI models for this PC's Python/scikit-learn version...
if not exist "data_processed\usgs_15min.csv" (
    echo [ERROR] data_processed\usgs_15min.csv is missing; cannot rebuild models.
    echo         Make sure the data_processed folder is included when sharing the project.
    goto fail_models
)
".venv\Scripts\python.exe" -m src.train_models
if errorlevel 1 goto fail_models
".venv\Scripts\python.exe" -c "import src.app"
if errorlevel 1 goto fail_models

:models_ok
echo [OK] App and AI models verified.

echo.
echo [4/4] Checking configuration...
if exist ".env" goto env_ok
if not exist ".env.example" goto setup_done
copy /Y ".env.example" ".env" >nul
echo [NOTE] Created .env from .env.example.
echo        Open .env in Notepad and paste your FIREBASE_DB_URL and TELEGRAM_BOT_TOKEN.
goto setup_done

:env_ok
echo [OK] .env already configured.

:setup_done
echo.
echo ==================================================
echo   Setup Complete!
echo   Double-click run.bat to start AquaDoc Dashboard.
echo ==================================================
echo.
if "%NO_PAUSE%"=="0" pause
exit /b 0

:try_cmd
if defined SYS_PY_EXE exit /b 0
set "_EXE=%~1"
set "_ARG=%~2"
"%_EXE%" %_ARG% -c "import sys; raise SystemExit(0 if sys.version_info >= (3, 10) else 1)" >nul 2>&1
if errorlevel 1 exit /b 1
set "SYS_PY_EXE=%_EXE%"
set "SYS_PY_ARG=%_ARG%"
exit /b 0

:try_exe
if defined SYS_PY_EXE exit /b 0
if not exist "%~1" exit /b 1
"%~1" -c "import sys; raise SystemExit(0 if sys.version_info >= (3, 10) else 1)" >nul 2>&1
if errorlevel 1 exit /b 1
set "SYS_PY_EXE=%~1"
set "SYS_PY_ARG="
exit /b 0

:fail_python
echo [ERROR] Python 3.10+ was not found on this PC.
echo Please install Python 3.11 or 3.12 from https://www.python.org/downloads/
echo IMPORTANT: Check "Add python.exe to PATH" during installation.
echo.
if "%NO_PAUSE%"=="0" pause
exit /b 1

:fail_venv
echo [ERROR] Failed to create virtual environment in .venv.
echo Check folder permissions or antivirus settings and try again.
echo.
if "%NO_PAUSE%"=="0" pause
exit /b 1

:fail_pip
echo [ERROR] Library installation failed. Check internet connection and try again.
echo.
if "%NO_PAUSE%"=="0" pause
exit /b 1

:fail_models
echo [ERROR] Failed to verify or build AI models. See details above.
echo.
if "%NO_PAUSE%"=="0" pause
exit /b 1
