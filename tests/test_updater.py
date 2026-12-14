"""Tests for OTA updater, changelog, notice dismissal, and SHA-256 verification."""

from __future__ import annotations

import hashlib
import json
import time
from pathlib import Path

from fastapi.testclient import TestClient

from backend.main import app
from backend.updater import UpdateManager, is_newer_version
from backend.version import APP_VERSION


def test_semver_comparison():
    assert is_newer_version("2.1.0", "2.0.0") is True
    assert is_newer_version("2.0.1", "2.0.0") is True
    assert is_newer_version("2.0.0", "2.0.0") is False
    assert is_newer_version("1.9.9", "2.0.0") is False


def test_updater_check_notice_and_sha256_download(tmp_path: Path):
    payload_bytes = b"fake-installer-binary-payload-v2.1.0"
    good_sha = hashlib.sha256(payload_bytes).hexdigest()
    fake_exe = tmp_path / "PDFStudio-Setup.exe"
    fake_exe.write_bytes(payload_bytes)

    manifest_file = tmp_path / "manifest.json"
    manifest_file.write_text(
        json.dumps(
            {
                "version": "2.1.0",
                "published_at": "2026-12-20",
                "download_url": fake_exe.as_uri(),
                "sha256": good_sha,
                "notice": {
                    "id": "notice-21",
                    "active": True,
                    "level": "warn",
                    "title": "Heads up",
                    "message": "Update 2.1.0 is live!",
                },
                "changelog": [
                    {"version": "2.1.0", "date": "2026-12-20", "highlights": ["Faster rendering"]}
                ],
            }
        ),
        encoding="utf-8",
    )

    mgr = UpdateManager(tmp_path / "data")
    mgr.set_manifest_url(manifest_file.as_uri())
    st = mgr.check()
    assert st["updateAvailable"] is True
    assert st["latest"]["version"] == "2.1.0"
    assert st["notice"]["id"] == "notice-21"
    assert st["changelog"][0]["version"] == "2.1.0"

    # Dismiss notice
    st2 = mgr.dismiss_notice("notice-21")
    assert st2["notice"] is None

    # Download & verify SHA-256
    mgr.start_download()
    for _ in range(40):
        cur = mgr.status()
        if not cur["downloading"]:
            break
        time.sleep(0.05)
    final = mgr.status()
    assert final["error"] is None
    assert final["readyToInstall"] is True
    assert final["sha256Verified"] is True


def test_updater_rejects_bad_sha256(tmp_path: Path):
    fake_exe = tmp_path / "bad.exe"
    fake_exe.write_bytes(b"corrupted")
    manifest_file = tmp_path / "manifest.json"
    manifest_file.write_text(
        json.dumps(
            {
                "version": "2.2.0",
                "download_url": fake_exe.as_uri(),
                "sha256": "0" * 64,
            }
        ),
        encoding="utf-8",
    )

    mgr = UpdateManager(tmp_path / "data")
    mgr.set_manifest_url(manifest_file.as_uri())
    mgr.check()
    mgr.start_download()
    for _ in range(40):
        if not mgr.status()["downloading"]:
            break
        time.sleep(0.05)
    final = mgr.status()
    assert final["readyToInstall"] is False
    assert "SHA-256" in (final["error"] or "")


def test_updater_api_endpoint():
    client = TestClient(app)
    r = client.get("/api/updater/status")
    assert r.status_code == 200
    body = r.json()
    assert body["appVersion"] == APP_VERSION
    assert isinstance(body["changelog"], list) and len(body["changelog"]) >= 1
