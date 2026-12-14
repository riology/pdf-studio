"""Persistent document store, versioned undo/redo history, and LRU render cache."""

from __future__ import annotations

import json
import shutil
import sqlite3
import threading
import time
import uuid
from collections import OrderedDict
from pathlib import Path
from typing import Any

import pymupdf as fitz


class RenderCache:
    """Thread-safe LRU cache for rendered page PNGs with per-document invalidation."""

    def __init__(self, limit: int = 240):
        self.limit = limit
        self._data: OrderedDict[tuple, bytes] = OrderedDict()
        self._lock = threading.Lock()

    def get(self, key: tuple) -> bytes | None:
        with self._lock:
            val = self._data.get(key)
            if val is not None:
                self._data.move_to_end(key)
            return val

    def put(self, key: tuple, value: bytes) -> None:
        with self._lock:
            self._data[key] = value
            self._data.move_to_end(key)
            while len(self._data) > self.limit:
                self._data.popitem(last=False)

    def invalidate_doc(self, doc_id: str) -> None:
        with self._lock:
            keys = [k for k in self._data if k and k[0] == doc_id]
            for k in keys:
                del self._data[k]

    def clear(self) -> None:
        with self._lock:
            self._data.clear()


class Doc:
    """A versioned PDF document backed by disk files and SQLite metadata."""

    def __init__(
        self,
        name: str,
        pdf_bytes: bytes | None,
        data_dir: Path,
        *,
        doc_id: str | None = None,
        max_versions: int = 30,
        version_files: list[str] | None = None,
        redo_files: list[str] | None = None,
        created_at: float | None = None,
        updated_at: float | None = None,
        next_seq: int | None = None,
    ):
        self.id = doc_id or uuid.uuid4().hex[:12]
        self.name = name
        self.max_versions = max_versions
        self.dir = data_dir / self.id
        self.dir.mkdir(parents=True, exist_ok=True)
        now = time.time()
        self.created_at = created_at or now
        self.updated_at = updated_at or now

        if version_files is not None:
            self._version_files: list[str] = list(version_files)
            self._redo_files: list[str] = list(redo_files or [])
            self._seq = next_seq if next_seq is not None else (len(self._version_files) + len(self._redo_files))
        else:
            assert pdf_bytes is not None
            self._seq = 0
            first = self._write_version_file(pdf_bytes)
            self._version_files = [first]
            self._redo_files = []
            (self.dir / "current.pdf").write_bytes(pdf_bytes)

    def _write_version_file(self, payload: bytes) -> str:
        fname = f"v{self._seq}.pdf"
        self._seq += 1
        (self.dir / fname).write_bytes(payload)
        return fname

    def _remove_file(self, fname: str) -> None:
        try:
            (self.dir / fname).unlink(missing_ok=True)
        except OSError:
            pass

    @property
    def version(self) -> int:
        return len(self._version_files) - 1

    @property
    def can_undo(self) -> bool:
        return len(self._version_files) > 1

    @property
    def can_redo(self) -> bool:
        return len(self._redo_files) > 0

    @property
    def current(self) -> bytes:
        path = self.dir / self._version_files[-1]
        if path.exists():
            return path.read_bytes()
        return (self.dir / "current.pdf").read_bytes()

    @property
    def size_bytes(self) -> int:
        p = self.dir / "current.pdf"
        return p.stat().st_size if p.exists() else len(self.current)

    def push(self, payload: bytes) -> None:
        # Clear redo branch on new mutation
        for f in self._redo_files:
            self._remove_file(f)
        self._redo_files.clear()

        fname = self._write_version_file(payload)
        self._version_files.append(fname)
        while len(self._version_files) > self.max_versions:
            dropped = self._version_files.pop(0)
            self._remove_file(dropped)
        (self.dir / "current.pdf").write_bytes(payload)
        self.updated_at = time.time()

    def undo(self) -> bool:
        if len(self._version_files) <= 1:
            return False
        popped = self._version_files.pop()
        self._redo_files.append(popped)
        (self.dir / "current.pdf").write_bytes(self.current)
        self.updated_at = time.time()
        return True

    def redo(self) -> bool:
        if not self._redo_files:
            return False
        restored = self._redo_files.pop()
        self._version_files.append(restored)
        (self.dir / "current.pdf").write_bytes(self.current)
        self.updated_at = time.time()
        return True

    def open(self) -> fitz.Document:
        return fitz.open(stream=self.current, filetype="pdf")

    def to_record(self) -> dict[str, Any]:
        return {
            "id": self.id,
            "name": self.name,
            "version_files": self._version_files,
            "redo_files": self._redo_files,
            "next_seq": self._seq,
            "created_at": self.created_at,
            "updated_at": self.updated_at,
        }


class DocStore:
    """SQLite-backed document store that survives server restarts and supports TTL cleanup."""

    def __init__(self, data_dir: Path, max_versions: int = 30):
        self.data_dir = data_dir
        self.data_dir.mkdir(parents=True, exist_ok=True)
        self.db_path = self.data_dir / "studio.db"
        self.max_versions = max_versions
        self._lock = threading.Lock()
        self._docs: dict[str, Doc] = {}
        self._init_db()
        self._load_all()

    def _connect(self) -> sqlite3.Connection:
        conn = sqlite3.connect(self.db_path)
        conn.row_factory = sqlite3.Row
        return conn

    def _init_db(self) -> None:
        with self._connect() as conn:
            conn.execute(
                """
                CREATE TABLE IF NOT EXISTS documents (
                    id TEXT PRIMARY KEY,
                    name TEXT NOT NULL,
                    version_files TEXT NOT NULL,
                    redo_files TEXT NOT NULL,
                    next_seq INTEGER NOT NULL,
                    created_at REAL NOT NULL,
                    updated_at REAL NOT NULL
                )
                """
            )
            conn.commit()

    def _load_all(self) -> None:
        with self._connect() as conn:
            rows = conn.execute("SELECT * FROM documents ORDER BY updated_at DESC").fetchall()
        for r in rows:
            doc_dir = self.data_dir / r["id"]
            vfiles = json.loads(r["version_files"])
            rfiles = json.loads(r["redo_files"])
            if not doc_dir.exists() or not vfiles or not (doc_dir / vfiles[-1]).exists():
                continue
            self._docs[r["id"]] = Doc(
                r["name"],
                None,
                self.data_dir,
                doc_id=r["id"],
                max_versions=self.max_versions,
                version_files=vfiles,
                redo_files=rfiles,
                created_at=r["created_at"],
                updated_at=r["updated_at"],
                next_seq=r["next_seq"],
            )

    def save(self, doc: Doc) -> None:
        rec = doc.to_record()
        with self._lock:
            self._docs[doc.id] = doc
            with self._connect() as conn:
                conn.execute(
                    """
                    INSERT INTO documents (id, name, version_files, redo_files, next_seq, created_at, updated_at)
                    VALUES (?, ?, ?, ?, ?, ?, ?)
                    ON CONFLICT(id) DO UPDATE SET
                        name=excluded.name,
                        version_files=excluded.version_files,
                        redo_files=excluded.redo_files,
                        next_seq=excluded.next_seq,
                        updated_at=excluded.updated_at
                    """,
                    (
                        rec["id"],
                        rec["name"],
                        json.dumps(rec["version_files"]),
                        json.dumps(rec["redo_files"]),
                        rec["next_seq"],
                        rec["created_at"],
                        rec["updated_at"],
                    ),
                )
                conn.commit()

    def create(self, name: str, pdf_bytes: bytes) -> Doc:
        doc = Doc(name, pdf_bytes, self.data_dir, max_versions=self.max_versions)
        self.save(doc)
        return doc

    def get(self, doc_id: str) -> Doc | None:
        with self._lock:
            return self._docs.get(doc_id)

    def __getitem__(self, doc_id: str) -> Doc:
        return self._docs[doc_id]

    def __setitem__(self, doc_id: str, doc: Doc) -> None:
        self.save(doc)

    def list_docs(self) -> list[dict[str, Any]]:
        with self._lock:
            docs = sorted(self._docs.values(), key=lambda d: d.updated_at, reverse=True)
        out = []
        for d in docs:
            try:
                pdf = d.open()
                pages = pdf.page_count
                pdf.close()
            except Exception:  # noqa: BLE001
                pages = 0
            out.append(
                {
                    "id": d.id,
                    "name": d.name,
                    "pages": pages,
                    "version": d.version,
                    "sizeBytes": d.size_bytes,
                    "updatedAt": d.updated_at,
                }
            )
        return out

    def delete(self, doc_id: str) -> bool:
        with self._lock:
            doc = self._docs.pop(doc_id, None)
            with self._connect() as conn:
                conn.execute("DELETE FROM documents WHERE id = ?", (doc_id,))
                conn.commit()
        if doc is not None:
            shutil.rmtree(doc.dir, ignore_errors=True)
            return True
        return False

    def cleanup_expired(self, ttl_hours: float = 24.0) -> int:
        if ttl_hours <= 0:
            return 0
        cutoff = time.time() - ttl_hours * 3600.0
        with self._lock:
            expired = [d.id for d in self._docs.values() if d.updated_at < cutoff]
        removed = 0
        for doc_id in expired:
            if self.delete(doc_id):
                removed += 1
        return removed
