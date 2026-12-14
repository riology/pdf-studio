@echo off
setlocal
cd /d "%~dp0"

echo [1/2] Building fast --onedir desktop bundle...
".venv\Scripts\python.exe" -m pip install -q pyinstaller pywebview
if errorlevel 1 (
  echo [!] Failed to install build dependencies.
  pause
  exit /b 1
)

".venv\Scripts\pyinstaller.exe" ^
  --noconfirm ^
  --clean ^
  --onedir ^
  --windowed ^
  --name PDFStudio ^
  --icon assets\app.ico ^
  --add-data "frontend;frontend" ^
  --add-data "samples;samples" ^
  --hidden-import uvicorn.logging ^
  --hidden-import uvicorn.loops ^
  --hidden-import uvicorn.loops.auto ^
  --hidden-import uvicorn.protocols ^
  --hidden-import uvicorn.protocols.http ^
  --hidden-import uvicorn.protocols.http.auto ^
  --hidden-import uvicorn.protocols.websockets ^
  --hidden-import uvicorn.protocols.websockets.auto ^
  --hidden-import uvicorn.lifespan ^
  --hidden-import uvicorn.lifespan.on ^
  --hidden-import multipart ^
  --hidden-import python_multipart ^
  --collect-all webview ^
  --collect-all clr_loader ^
  --collect-all pythonnet ^
  --collect-submodules pymupdf ^
  --collect-binaries pymupdf ^
  --exclude-module onnxruntime ^
  --exclude-module numpy ^
  --exclude-module pytest ^
  --exclude-module httpx ^
  --exclude-module pymupdf4llm ^
  --exclude-module pymupdf_layout ^
  launcher.py

if errorlevel 1 (
  echo [!] PyInstaller build failed.
  pause
  exit /b 1
)

echo [2/2] Compiling Windows Setup installer (dist\PDFStudio-Setup.exe)...
set "ISCC="
if exist "%LOCALAPPDATA%\Programs\Inno Setup 6\ISCC.exe" set "ISCC=%LOCALAPPDATA%\Programs\Inno Setup 6\ISCC.exe"
if exist "C:\Program Files (x86)\Inno Setup 6\ISCC.exe" set "ISCC=C:\Program Files (x86)\Inno Setup 6\ISCC.exe"
if exist "C:\Program Files\Inno Setup 6\ISCC.exe" set "ISCC=C:\Program Files\Inno Setup 6\ISCC.exe"

if "%ISCC%"=="" (
  echo [!] Inno Setup 6 not found. Bundle built at dist\PDFStudio\PDFStudio.exe
  pause
  exit /b 0
)

"%ISCC%" installer.iss
if errorlevel 1 (
  echo [!] Installer compilation failed.
  pause
  exit /b 1
)

echo.
echo Build complete: dist\PDFStudio-Setup.exe
pause
