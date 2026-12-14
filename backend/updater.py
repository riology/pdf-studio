"""OTA updater, changelog loader, and live notice manager (GitHub Releases + manifest.json)."""

from __future__ import annotations

import hashlib
import json
import os
import re
import subprocess
import sys
import threading
import time
import urllib.error
import urllib.request
from pathlib import Path
from typing import Any

from backend.version import APP_VERSION, DEFAULT_MANIFEST_URL, LOCAL_CHANGELOG


def parse_semver(ver: str) -> tuple[int, ...]:
    nums = [int(x) for x in re.findall(r"\d+", str(ver or "0"))]
    while len(nums) < 3:
        nums.append(0)
    return tuple(nums[:4])


def is_newer_version(remote: str, current: str = APP_VERSION) -> bool:
    return parse_semver(remote) > parse_semver(current)


def is_placeholder_url(url: str) -> bool:
    u = (url or "").strip()
    return (not u) or ("/OWNER/" in u)


class UpdateManager:
    def __init__(self, data_dir: Path) -> None:
        self.data_dir = Path(data_dir)
        self.state_file = self.data_dir / "updater_state.json"
        self.updates_dir = self.data_dir / "updates"
        self.updates_dir.mkdir(parents=True, exist_ok=True)
        self._lock = threading.Lock()

        state = self._load_state()
        self.manifest_url: str = state.get("manifest_url") or DEFAULT_MANIFEST_URL
        self.dismissed_notice_id: str = state.get("dismissed_notice_id") or ""

        self.checking: bool = False
        self.last_checked_at: float | None = None
        self.error: str | None = None
        self.manifest: dict[str, Any] | None = None

        self.downloading: bool = False
        self.download_progress: int = 0
        self.downloaded_bytes: int = 0
        self.total_bytes: int = 0
        self.downloaded_path: str | None = None
        self.downloaded_version: str | None = None
        self.sha256_verified: bool = False

    def _load_state(self) -> dict[str, Any]:
        if not self.state_file.exists():
            return {}
        try:
            return json.loads(self.state_file.read_text(encoding="utf-8"))
        except Exception:  # noqa: BLE001
            return {}

    def _save_state(self) -> None:
        payload = {
            "manifest_url": self.manifest_url,
            "dismissed_notice_id": self.dismissed_notice_id,
        }
        try:
            self.state_file.write_text(json.dumps(payload, indent=2), encoding="utf-8")
        except Exception:  # noqa: BLE001
            pass

    def set_manifest_url(self, url: str) -> dict[str, Any]:
        cleaned = (url or "").strip() or DEFAULT_MANIFEST_URL
        with self._lock:
            self.manifest_url = cleaned
            self.error = None
            self._save_state()
        return self.status()

    def dismiss_notice(self, notice_id: str) -> dict[str, Any]:
        with self._lock:
            self.dismissed_notice_id = str(notice_id or "").strip()
            self._save_state()
        return self.status()

    def _active_notice(self) -> dict[str, Any] | None:
        if not self.manifest:
            return None
        n = self.manifest.get("notice")
        if not isinstance(n, dict):
            return None
        if n.get("active") is False:
            return None
        nid = str(n.get("id") or "").strip()
        msg = str(n.get("message") or "").strip()
        if not msg:
            return None
        if nid and nid == self.dismissed_notice_id:
            return None
        min_ver = n.get("min_version")
        max_ver = n.get("max_version")
        if min_ver and parse_semver(APP_VERSION) < parse_semver(str(min_ver)):
            return None
        if max_ver and parse_semver(APP_VERSION) > parse_semver(str(max_ver)):
            return None
        return {
            "id": nid or hashlib.sha1(msg.encode("utf-8")).hexdigest()[:10],
            "level": str(n.get("level") or "info").lower(),
            "title": str(n.get("title") or "").strip(),
            "message": msg,
            "linkLabel": str(n.get("link_label") or "").strip(),
            "linkUrl": str(n.get("link_url") or "").strip(),
        }

    def status(self) -> dict[str, Any]:
        with self._lock:
            latest_ver = str((self.manifest or {}).get("version") or "")
            update_avail = bool(latest_ver and is_newer_version(latest_ver, APP_VERSION))
            changelog = (self.manifest or {}).get("changelog")
            if not isinstance(changelog, list) or not changelog:
                changelog = LOCAL_CHANGELOG
            return {
                "appVersion": APP_VERSION,
                "manifestUrl": self.manifest_url,
                "configured": not is_placeholder_url(self.manifest_url),
                "frozen": bool(getattr(sys, "frozen", False)),
                "checking": self.checking,
                "lastCheckedAt": self.last_checked_at,
                "error": self.error,
                "updateAvailable": update_avail,
                "latest": {
                    "version": latest_ver,
                    "publishedAt": str((self.manifest or {}).get("published_at") or ""),
                    "downloadUrl": str((self.manifest or {}).get("download_url") or ""),
                    "sha256": str((self.manifest or {}).get("sha256") or ""),
                    "notesUrl": str((self.manifest or {}).get("notes_url") or ""),
                } if self.manifest else None,
                "changelog": changelog,
                "notice": self._active_notice(),
                "downloading": self.downloading,
                "downloadProgress": self.download_progress,
                "downloadedBytes": self.downloaded_bytes,
                "totalBytes": self.total_bytes,
                "readyToInstall": bool(
                    self.downloaded_path
                    and Path(self.downloaded_path).exists()
                    and self.downloaded_version == latest_ver
                    and not self.downloading
                ),
                "sha256Verified": self.sha256_verified,
            }

    def check(self, url_override: str | None = None) -> dict[str, Any]:
        with self._lock:
            target_url = (url_override or self.manifest_url).strip()
            if is_placeholder_url(target_url):
                self.error = None
                self.checking = False
                return self.status()
            self.checking = True
            self.error = None

        try:
            req = urllib.request.Request(
                target_url,
                headers={"User-Agent": f"PDFStudio/{APP_VERSION}", "Cache-Control": "no-cache"},
            )
            with urllib.request.urlopen(req, timeout=8) as resp:
                raw = resp.read(2 * 1024 * 1024)
            data = json.loads(raw.decode("utf-8"))
            if not isinstance(data, dict) or not data.get("version"):
                raise ValueError("Invalid manifest.json: missing 'version' field")
            with self._lock:
                self.manifest = data
                self.last_checked_at = time.time()
                self.error = None
        except Exception as exc:  # noqa: BLE001
            with self._lock:
                self.error = str(exc)
        finally:
            with self._lock:
                self.checking = False
        return self.status()

    def start_download(self) -> dict[str, Any]:
        with self._lock:
            if self.downloading:
                return self.status()
            if not self.manifest:
                raise ValueError("Check for updates first")
            dl_url = str(self.manifest.get("download_url") or "").strip()
            ver = str(self.manifest.get("version") or "").strip()
            expected_sha = str(self.manifest.get("sha256") or "").strip().lower()
            if not dl_url:
                raise ValueError("Manifest has no download_url")
            self.downloading = True
            self.download_progress = 0
            self.downloaded_bytes = 0
            self.total_bytes = 0
            self.downloaded_path = None
            self.downloaded_version = None
            self.sha256_verified = False
            self.error = None

        t = threading.Thread(
            target=self._download_worker,
            args=(dl_url, ver, expected_sha),
            daemon=True,
        )
        t.start()
        return self.status()

    def _download_worker(self, url: str, version: str, expected_sha: str) -> None:
        safe_ver = re.sub(r"[^0-9A-Za-z._-]", "_", version or "latest")
        dest = self.updates_dir / f"PDFStudio-Setup-{safe_ver}.exe"
        tmp = dest.with_suffix(".exe.part")
        try:
            req = urllib.request.Request(url, headers={"User-Agent": f"PDFStudio/{APP_VERSION}"})
            hasher = hashlib.sha256()
            with urllib.request.urlopen(req, timeout=60) as resp:
                total = int(resp.headers.get("Content-Length") or 0)
                with self._lock:
                    self.total_bytes = total
                written = 0
                with tmp.open("wb") as fh:
                    while True:
                        chunk = resp.read(65536)
                        if not chunk:
                            break
                        fh.write(chunk)
                        hasher.update(chunk)
                        written += len(chunk)
                        pct = int(min(99, (written * 100) // total)) if total > 0 else 50
                        with self._lock:
                            self.downloaded_bytes = written
                            self.download_progress = pct

            digest = hasher.hexdigest().lower()
            if expected_sha and digest != expected_sha:
                try:
                    tmp.unlink(missing_ok=True)
                except OSError:
                    pass
                raise ValueError("SHA-256 checksum mismatch — download rejected for safety")

            if dest.exists():
                dest.unlink(missing_ok=True)
            tmp.rename(dest)
            with self._lock:
                self.downloaded_path = str(dest)
                self.downloaded_version = version
                self.download_progress = 100
                self.sha256_verified = bool(expected_sha)
                self.error = None
        except Exception as exc:  # noqa: BLE001
            try:
                tmp.unlink(missing_ok=True)
            except OSError:
                pass
            with self._lock:
                self.error = f"Download failed: {exc}"
        finally:
            with self._lock:
                self.downloading = False

    def launch_installer(self) -> dict[str, Any]:
        with self._lock:
            path = self.downloaded_path
            if not path or not Path(path).exists():
                raise ValueError("No downloaded installer found")

        flags = 0
        if os.name == "nt":
            flags = getattr(subprocess, "DETACHED_PROCESS", 0) | getattr(subprocess, "CREATE_NEW_PROCESS_GROUP", 0)

        subprocess.Popen(
            [path, "/SILENT", "/CLOSEAPPLICATIONS", "/RESTARTAPPLICATIONS", "/relaunch=1"],
            creationflags=flags,
            close_fds=True,
        )

        # Exit the current desktop instance shortly after sending HTTP 200 so Inno Setup can replace files cleanly
        if getattr(sys, "frozen", False):
            threading.Timer(0.6, lambda: os._exit(0)).start()

        return {"launching": True, "path": path}
