# Running PDF Studio on Windows

Tested command sequence for Windows 10/11 with **Windows Terminal** (PowerShell profile).
Total time: about two minutes, most of it waiting on `pip`.

---

## 0. What you need

| Requirement | How to check |
| --- | --- |
| Windows 10 or 11 | — |
| Python **3.10 or newer** | `python --version` |
| The unzipped folder | see step 1 |

If Python is missing, install it from <https://www.python.org/downloads/> and **tick
“Add python.exe to PATH”** on the first installer screen. That checkbox is the single
most common cause of “python is not recognized”.

---

## 1. Extract the zip properly

Right-click `pdf-studio.zip` → **Extract All…** → pick a short path, e.g. `C:\dev`.

> Don't run the commands from inside the zip preview window — Windows shows the folder
> as if it were real, but there are no actual files on disk yet.

You should end up with `C:\dev\pdf-studio\` containing `backend`, `frontend`,
`requirements.txt`, `run.bat`, and so on.

---

## 2. Open Windows Terminal in that folder

**Easiest:** open the `pdf-studio` folder in File Explorer, right-click empty space →
**Open in Terminal** (Windows 11) or **Shift + right-click → Open PowerShell window here**.

**Or type it:**

```powershell
cd C:\dev\pdf-studio
```

If the path has spaces, quote it: `cd "C:\Users\Ayesha\Desktop\pdf studio"`.

Confirm you're in the right place — this should list `backend`, `frontend`, `run.bat`:

```powershell
dir
```

---

## 3. Create the virtual environment

```powershell
python -m venv .venv
```

This makes a `.venv` folder holding a private copy of Python. It takes a few seconds
and prints nothing on success.

---

## 4. Activate it

```powershell
.\.venv\Scripts\Activate.ps1
```

Your prompt gains a `(.venv)` prefix. That prefix is the proof it worked — if it isn't
there, the next commands will install into the wrong Python.

### If you see “running scripts is disabled on this system”

PowerShell blocks activation scripts by default. Allow them **for this window only**
(no admin rights, nothing permanent):

```powershell
Set-ExecutionPolicy -Scope Process -ExecutionPolicy Bypass
.\.venv\Scripts\Activate.ps1
```

### Using Command Prompt instead of PowerShell

```bat
.venv\Scripts\activate.bat
```

---

## 5. Install the dependencies

```powershell
python -m pip install --upgrade pip
python -m pip install -r requirements.txt
```

Five packages: FastAPI, Uvicorn, python-multipart, PyMuPDF, pypdf. Expect 30–60 seconds
and a lot of scrolling text; `Successfully installed …` at the end is what matters.

---

## 6. Start the app

```powershell
python -m uvicorn backend.main:app --host 127.0.0.1 --port 8000
```

Leave this window open. When you see:

```
INFO:     Uvicorn running on http://127.0.0.1:8000 (Press CTRL+C to quit)
```

open **<http://127.0.0.1:8000>** in your browser.

You don't need Python on the PATH for this step — but you **do** need `(.venv)` in the
prompt, otherwise you'll get `No module named uvicorn`.

---

## 7. Try it

On the landing page click **“open the sample invoice”**. Then:

1. **Highlight** → drag across a line of text.
2. **Text** → click the page, type, press Enter.
3. **Sign** → scribble on the pad, **Use signature**, click the page.
4. **Redact** → drag a black box over something sensitive (this is permanent).
5. Press **Save**, then **Download** and open the file in any PDF viewer to confirm.

Stop the server with **Ctrl + C** in the terminal.

---

## Shortcut for next time

Once installed, you can skip steps 3–5. Either:

**PowerShell:**

```powershell
cd C:\dev\pdf-studio
.\.venv\Scripts\Activate.ps1
python -m uvicorn backend.main:app --port 8000
```

**Or double-click `run.bat`** in the project folder — it creates/activates the venv,
installs anything missing, opens the browser and starts the server. You can also run it
from the terminal:

```powershell
.\run.bat
```

---

## Troubleshooting

| Message | Cause & fix |
| --- | --- |
| `python : The term 'python' is not recognized` | Python isn't on PATH. Reinstall with the “Add python.exe to PATH” checkbox, **or** try `py -3 --version` and use `py -3` instead of `python` everywhere. |
| `python` opens the Microsoft Store | Windows' app-alias stub. Settings → Apps → Advanced app settings → App execution aliases → turn **off** `python.exe` / `python3.exe`, then reopen the terminal. |
| `running scripts is disabled on this system` | Step 4: `Set-ExecutionPolicy -Scope Process -ExecutionPolicy Bypass`. |
| `No module named uvicorn` | The venv isn't active — the prompt has no `(.venv)`. Re-run step 4. |
| `error: [Errno 10048] only one usage of each socket address` | Port 8000 is busy. Use another port: `--port 8001`, or find and kill the owner: `netstat -ano \| findstr :8000` then `taskkill /PID <pid> /F`. |
| `No module named backend` | You're in the wrong directory. `cd` into the folder that contains `backend\` (check with `dir`). |
| PyMuPDF fails to build / needs a compiler | You're on an old Python. Install Python 3.12 or 3.13 — prebuilt wheels exist for those. |
| Browser shows “can't reach this page” | The server window was closed, or it's on a different port. Check the terminal for the URL it printed. |
| Page renders, but the sample link 404s | `samples\demo-invoice.pdf` is missing — re-extract the zip. |
| Antivirus flags the venv | Common false positive on `python.exe` copies; allow the folder or use the Docker route below. |

---

## Alternative: Docker Desktop

If you'd rather not touch Python at all:

```powershell
docker build -t pdf-studio .
docker run --rm -p 8000:8000 pdf-studio
```

Then <http://127.0.0.1:8000>. (Docker Desktop must be running.)

---

## Let other devices on your network open it

Only do this on a network you trust:

```powershell
python -m uvicorn backend.main:app --host 0.0.0.0 --port 8000
```

Windows Firewall will ask for permission — allow it on **private** networks only. Then
visit `http://<your-ip>:8000` from the other device (`ipconfig` shows your IPv4 address).

Note the app keeps documents in memory and has no login: anyone on that network can
upload and edit. That's fine for a demo, not for public hosting.

---

## Where things are

```
pdf-studio\
├── run.bat                 ← double-click launcher for Windows
├── requirements.txt        ← dependencies
├── backend\main.py         ← server + PDF operations
├── frontend\               ← the UI (no build step)
├── samples\demo-invoice.pdf← the file behind the sample link
├── tests\test_api.py       ← 18 API tests
└── docs\WINDOWS-SETUP.md   ← this guide
```

Run the tests once things work (optional):

```powershell
python -m pip install -r requirements-dev.txt
python -m pytest -q
```
