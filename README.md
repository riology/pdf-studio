# PDF Studio

**A fast, local-first desktop PDF editor for Windows — edit PDFs word-by-word like a word processor, annotate, fill forms, organize pages, and export, with zero cloud uploads.**

[![Release](https://img.shields.io/badge/version-2.2.0-0077b6)](https://github.com/riology/pdf-studio/releases/latest)
[![Platform](https://img.shields.io/badge/platform-Windows%2010%20%2F%2011-023e8a)](https://github.com/riology/pdf-studio/releases/latest)
[![Python](https://img.shields.io/badge/python-3.11%2B-00b4d8)](https://www.python.org/)

> **100% Private & Offline:** Every PDF is processed locally on your machine. No files ever leave your computer.

---

## Download for Windows

Download the latest standalone Windows installer (no Python or extra dependencies required):

- **[Download PDFStudio-Setup.exe](https://github.com/riology/pdf-studio/releases/latest/download/PDFStudio-Setup.exe)**

*Note: Because the installer is not yet code-signed, Windows SmartScreen may show a prompt on first launch — click **More info → Run anyway**.*

---

## Key Features

### In-Place Text Editing
- **Word-by-Word & Paragraph Editing:** Detects font family, size, color, and exact position so you can edit existing PDF text directly on the page like MS Word.
- **Table-Safe & Column-Safe Reflow:** Bordered tables and multi-column layouts stay intact while editing individual cells or words.
- **12 TrueType Fonts:** Helvetica/Arial, Calibri, Segoe UI, Verdana, Tahoma, Trebuchet MS, Times New Roman, Georgia, Cambria, Garamond, Courier New, and Consolas.

### Add Text & Transforms
- **Text Transform Controls:** Case transform (`Aa` Original, `AA` UPPERCASE, `aa` lowercase, `Ab` Title Case), `-180°` to `180°` rotation, and live `X`, `Y`, `Width` adjustment.
- **Direct Page Drag:** Drag text boxes and paragraph editors directly across the page with live coordinate sync.

### Annotate, Sign & Markup
- **5-Color Translucent Highlighter:** Red, Green, Blue, Yellow, and Purple overlay highlighters with adjustable opacity.
- **Drawing & Shapes:** Freehand pen, rectangles, ellipses, arrows, lines, sticky notes, redaction boxes, and custom stamps.
- **Signatures & Images:** Draw or upload signatures and images, resize and position freely.
- **Select & Pan Mode:** Move/resize items, drag-to-pan zoomed pages (25%–600% zoom + `Ctrl+Wheel`), or copy text.

### Pages, Forms, Security & Export
- **Page Organizer:** Full-height scrollable thumbnails, drag-to-reorder, rotate, duplicate, insert blank pages, append/merge PDFs or images, split, crop, and resize.
- **AcroForm Fill & Builder:** Fill existing interactive PDF forms, flatten them, or create new form fields.
- **Security & Cleanup:** Unlock encrypted PDFs, protect with AES-256 passwords, compress, edit/strip metadata, add watermarks, headers/footers, and Bates numbering.
- **Exports:** Export pages as PNG/JPG ZIP, plain text (`.txt`), or Markdown (`.md`).

### Desktop Experience & OTA Updates
- **Frameless Native Desktop Window:** Powered by `pywebview` (Edge WebView2) with integrated topbar window controls, native Windows Save As dialogs, and right-click *"Open with PDF Studio"* support.
- **Bilingual UI & Themes:** Full **English & French** interface, Ocean-Blue light & dark themes, `Ctrl+K` Command Palette, and versioned Undo/Redo.
- **Built-In OTA Updates & Live Notices:** Automatic update checks via GitHub Releases with SHA-256 verification, in-app What's New changelog, and live announcement banners.

---

## Tech Stack

- **Backend:** Python 3.13, FastAPI, Uvicorn, PyMuPDF (`pymupdf`), `pypdf`, SQLite
- **Frontend:** Zero-build HTML5, CSS3, Vanilla JavaScript
- **Desktop Packaging:** `pywebview` (Edge WebView2), PyInstaller (`--onedir --windowed`), Inno Setup 6

---

## Run from Source (Development)

```powershell
# 1. Create and activate virtual environment
python -m venv .venv
.\.venv\Scripts\Activate.ps1

# 2. Install dependencies
pip install -r requirements.txt

# 3. Start the local dev server (with auto-reload)
.\run.bat
```

Open `http://127.0.0.1:8000` in your browser, or run the native desktop window with:

```powershell
python launcher.py
```

### Run Tests

```powershell
python -m pytest -q
```

---

## Build the Windows Installer

Requires Python dependencies (`requirements.txt` + `requirements-desktop.txt`) and [Inno Setup 6](https://jrsoftware.org/isinfo.php):

```powershell
.\.venv\Scripts\pyinstaller.exe --noconfirm PDFStudio.spec
& "$env:LOCALAPPDATA\Programs\Inno Setup 6\ISCC.exe" installer.iss
```

The installer is output to `dist\PDFStudio-Setup.exe`.

---

## Publishing OTA Updates

1. Update `APP_VERSION` in `backend/version.py` and `AppVersion` in `installer.iss`, then rebuild `dist\PDFStudio-Setup.exe`.
2. Stamp `release/manifest.json` with the new SHA-256 checksum and changelog:
   ```powershell
   .\release\make_release.ps1 -Version "2.1.0" -Repo "riology/pdf-studio" -Highlight "Your release notes here"
   ```
3. Commit and push `release/manifest.json` to `main`, then create a GitHub Release tagged `v2.1.0` and attach `dist\PDFStudio-Setup.exe`.
