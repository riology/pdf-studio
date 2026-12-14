"""Native Windows Desktop Application entrypoint for PDF Studio (pywebview + FastAPI)."""

from __future__ import annotations

import argparse
import base64
import os
import socket
import sys
import threading
import time
import webbrowser
from pathlib import Path

# In PyInstaller --windowed builds, sys.stdout and sys.stderr are None,
# which crashes uvicorn's default stream/TTY logger unless redirected.
if sys.stdout is None:
    sys.stdout = open(os.devnull, "w", encoding="utf-8")
if sys.stderr is None:
    sys.stderr = open(os.devnull, "w", encoding="utf-8")

import uvicorn

from backend.main import DOCS, app
from backend.pdf_ops import bytes_to_pdf_bytes


def find_free_port(preferred: int = 8000) -> int:
    for port in (preferred, *range(8001, 8099)):
        with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as s:
            try:
                s.bind(("127.0.0.1", port))
                return port
            except OSError:
                continue
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as s:
        s.bind(("127.0.0.1", 0))
        return int(s.getsockname()[1])


def wait_for_server(host: str, port: int, timeout: float = 15.0) -> bool:
    deadline = time.time() + timeout
    while time.time() < deadline:
        with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as s:
            if s.connect_ex((host, port)) == 0:
                return True
        time.sleep(0.08)
    return False


def preload_cli_file(file_arg: str | None) -> str | None:
    """If launched with a file path (e.g., Open With from Explorer), load it into DOCS."""
    if not file_arg:
        return None
    p = Path(file_arg)
    if not p.is_file():
        return None
    try:
        raw = p.read_bytes()
        pdf_bytes = bytes_to_pdf_bytes(raw, filename=p.name)
        name = p.name if p.name.lower().endswith(".pdf") else f"{p.stem}.pdf"
        doc = DOCS.create(name, pdf_bytes)
        return doc.id
    except Exception:  # noqa: BLE001
        return None


class DesktopAPI:
    """Bridge exposed to frontend as `window.pywebview.api` for native Windows dialogs."""

    def __init__(self) -> None:
        self._window = None
        self._maximized = False

    def bind_window(self, win) -> None:
        self._window = win

    def minimize_window(self) -> dict:
        if self._window is not None:
            self._window.minimize()
        return {"ok": True}

    def toggle_maximize(self) -> dict:
        if self._window is not None:
            if self._maximized:
                self._window.restore()
                self._maximized = False
            else:
                self._window.maximize()
                self._maximized = True
        return {"maximized": self._maximized}

    def close_window(self) -> dict:
        if self._window is not None:
            self._window.destroy()
        return {"ok": True}

    def save_file(self, filename: str, b64_data: str) -> dict:
        import webview

        if self._window is None:
            return {"saved": False, "error": "Window not ready"}

        ext = Path(filename).suffix.lower()
        file_types = {
            ".pdf": ("PDF Documents (*.pdf)", "All Files (*.*)"),
            ".zip": ("ZIP Archives (*.zip)", "All Files (*.*)"),
            ".txt": ("Text Files (*.txt)", "All Files (*.*)"),
            ".md": ("Markdown Files (*.md)", "All Files (*.*)"),
        }.get(ext, ("All Files (*.*)",))

        dialog_type = getattr(webview, "FileDialog", None)
        save_mode = dialog_type.SAVE if dialog_type is not None else webview.SAVE_DIALOG

        dest = self._window.create_file_dialog(
            save_mode,
            save_filename=filename,
            file_types=file_types,
        )
        if not dest:
            return {"saved": False, "cancelled": True}

        target = Path(dest[0] if isinstance(dest, (list, tuple)) else dest)
        target.write_bytes(base64.b64decode(b64_data))
        return {"saved": True, "path": str(target)}


def main() -> None:
    parser = argparse.ArgumentParser(description="PDF Studio Desktop")
    parser.add_argument("file", nargs="?", default=None, help="Optional PDF or image to open on launch")
    parser.add_argument("--port", type=int, default=8000, help="Preferred local port")
    parser.add_argument("--server-only", action="store_true", help="Run embedded server without GUI window")
    args = parser.parse_args()

    open_doc_id = preload_cli_file(args.file)
    host = "127.0.0.1"
    port = find_free_port(args.port)
    url = f"http://{host}:{port}" + (f"/?open={open_doc_id}" if open_doc_id else "")

    config = uvicorn.Config(
        app,
        host=host,
        port=port,
        log_config=None,
        access_log=False,
    )
    server = uvicorn.Server(config)

    if args.server_only:
        server.run()
        return

    server_thread = threading.Thread(target=server.run, daemon=True)
    server_thread.start()
    wait_for_server(host, port)

    try:
        import webview

        webview.settings["DRAG_REGION_DIRECT_TARGET_ONLY"] = True
        api_bridge = DesktopAPI()
        win = webview.create_window(
            "PDF Studio",
            url,
            width=1360,
            height=860,
            min_size=(960, 620),
            resizable=True,
            frameless=True,
            easy_drag=False,
            text_select=True,
            js_api=api_bridge,
        )
        api_bridge.bind_window(win)
        webview.start(gui="edgechromium")
    except Exception:
        webbrowser.open(url)
        try:
            while server_thread.is_alive():
                time.sleep(0.5)
        except KeyboardInterrupt:
            pass
    finally:
        server.should_exit = True
        server_thread.join(timeout=2.0)


if __name__ == "__main__":
    main()
