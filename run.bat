@echo off
setlocal
cd /d "%~dp0"

echo ==========================================
echo   PDF Studio
echo ==========================================
echo.

where python >nul 2>nul
if errorlevel 1 (
  echo [!] Python was not found on your PATH.
  echo     Install Python 3.10+ from https://www.python.org/downloads/
  echo     and tick "Add python.exe to PATH" on the first screen.
  echo.
  pause
  exit /b 1
)

if not exist ".venv\Scripts\python.exe" (
  echo [1/3] Creating virtual environment ^(.venv^)...
  python -m venv .venv
  if errorlevel 1 (
    echo [!] Could not create the virtual environment.
    pause
    exit /b 1
  )
) else (
  echo [1/3] Virtual environment found.
)

echo [2/3] Checking dependencies ^(first run downloads ~40 MB^)...
".venv\Scripts\python.exe" -m pip install -q --upgrade pip
".venv\Scripts\python.exe" -m pip install -q -r requirements.txt
if errorlevel 1 (
  echo.
  echo [!] Dependency install failed. Scroll up for the reason.
  pause
  exit /b 1
)

echo [3/3] Starting server...
echo.
echo   Open http://127.0.0.1:8000 in your browser.
echo   Press Ctrl+C in this window to stop the server.
echo.

rem open the browser a moment after the server comes up
start "" /b cmd /c "ping -n 5 127.0.0.1 >nul & start http://127.0.0.1:8000"

".venv\Scripts\python.exe" -m uvicorn backend.main:app --host 127.0.0.1 --port 8000 --reload --reload-dir backend

echo.
echo Server stopped.
pause
