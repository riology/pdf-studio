"""PDF Studio — full-featured self-hosted PDF editor (FastAPI + PyMuPDF)."""

from __future__ import annotations

import io
import os
import re
import sys
from contextlib import asynccontextmanager
from pathlib import Path
from typing import Any

import pymupdf as fitz
from fastapi import FastAPI, File, Form, HTTPException, Request, UploadFile
from fastapi.responses import FileResponse, JSONResponse, Response
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel
from pypdf import PdfReader, PdfWriter

from backend.pdf_ops import (
    InvalidPasswordError,
    PasswordRequiredError,
    append_pdfs,
    apply_header_footer,
    apply_items,
    apply_watermark,
    bytes_to_pdf_bytes,
    compress_pdf,
    crop_pages,
    duplicate_page,
    encrypt_pdf,
    export_images_zip,
    export_markdown,
    export_text,
    extract_page_text_spans,
    find_text,
    get_metadata,
    insert_blank_page,
    merge_pdf_blobs,
    parse_page_ranges,
    resize_pages,
    run_ocr,
    set_metadata,
    split_pdf,
)
from backend.store import Doc, DocStore, RenderCache
from backend.text_edit import (
    edit_text_block,
    edit_word_in_place,
    extract_editable_blocks,
    extract_page_words,
    replace_matches_in_place,
)
from backend.translate import (
    ENGINES as TRANSLATE_ENGINES,
    SUPPORTED_LANGUAGES as TRANSLATE_LANGUAGES,
    TranslatorKeyStore,
    translate_pdf_in_place,
    translate_text,
)
from backend.updater import UpdateManager
from backend.version import APP_VERSION

if getattr(sys, "frozen", False):
    BUNDLE_DIR = Path(getattr(sys, "_MEIPASS", Path(sys.executable).resolve().parent))
    ROOT = BUNDLE_DIR
    FRONTEND_DIR = BUNDLE_DIR / "frontend"
    SAMPLES_DIR = BUNDLE_DIR / "samples"
    DATA_DIR = Path(os.environ.get("LOCALAPPDATA") or Path.home()) / "PDFStudio" / "data"
else:
    ROOT = Path(__file__).resolve().parent.parent
    DATA_DIR = ROOT / "data"
    FRONTEND_DIR = ROOT / "frontend"
    SAMPLES_DIR = ROOT / "samples"
DATA_DIR.mkdir(parents=True, exist_ok=True)

MAX_UPLOAD = 60 * 1024 * 1024
MAX_VERSIONS = 30
RENDER_CACHE_LIMIT = 240
DOC_TTL_HOURS = float(os.environ.get("PDF_STUDIO_TTL_HOURS", "168"))  # 7 days default

DOCS = DocStore(DATA_DIR, max_versions=MAX_VERSIONS)
RENDER_CACHE = RenderCache(limit=RENDER_CACHE_LIMIT)
UPDATER = UpdateManager(DATA_DIR)
TRANSLATE_KEYS = TranslatorKeyStore(DATA_DIR)


@asynccontextmanager
async def lifespan(_app: FastAPI):
    DOCS.cleanup_expired(DOC_TTL_HOURS)
    yield


app = FastAPI(title="PDF Studio", version=APP_VERSION, lifespan=lifespan)


@app.middleware("http")
async def optional_token_auth(request: Request, call_next):
    token = os.environ.get("PDF_STUDIO_TOKEN", "").strip()
    if token and request.url.path.startswith("/api/"):
        auth = request.headers.get("authorization", "")
        query_tok = request.query_params.get("token", "")
        if auth != f"Bearer {token}" and query_tok != token:
            return JSONResponse({"detail": "Unauthorized"}, status_code=401)
    return await call_next(request)


# --------------------------------------------------------------------------- #
# helpers
# --------------------------------------------------------------------------- #
def get_doc(doc_id: str) -> Doc:
    doc = DOCS.get(doc_id)
    if doc is None:
        raise HTTPException(404, "Document not found")
    return doc


def commit_doc(doc: Doc, payload: bytes) -> dict[str, Any]:
    doc.push(payload)
    DOCS.save(doc)
    RENDER_CACHE.invalidate_doc(doc.id)
    return describe(doc)


def safe_stem(name: str) -> str:
    return re.sub(r"[^\w\-. ]+", "_", Path(name).stem) or "document"


def describe(doc: Doc) -> dict[str, Any]:
    pdf = doc.open()
    try:
        pages = [
            {
                "width": round(p.rect.width, 2),
                "height": round(p.rect.height, 2),
                "rotation": p.rotation,
            }
            for p in pdf
        ]
        fields = []
        for i, page in enumerate(pdf):
            for w in page.widgets() or []:
                raw_opts = getattr(w, "choice_values", None) or []
                opts = [o[0] if isinstance(o, (list, tuple)) else str(o) for o in raw_opts]
                fields.append(
                    {
                        "page": i,
                        "name": w.field_name,
                        "type": w.field_type_string,
                        "value": w.field_value if w.field_value is not None else "",
                        "rect": [round(v, 2) for v in w.rect],
                        "options": opts,
                    }
                )
        toc = [
            {"level": int(lvl), "title": str(title), "page": max(0, int(pno) - 1)}
            for lvl, title, pno in (pdf.get_toc() or [])
        ]
        meta_raw = pdf.metadata or {}
        metadata = {
            "title": meta_raw.get("title") or "",
            "author": meta_raw.get("author") or "",
            "subject": meta_raw.get("subject") or "",
            "keywords": meta_raw.get("keywords") or "",
            "creator": meta_raw.get("creator") or "",
        }
    finally:
        pdf.close()

    return {
        "id": doc.id,
        "name": doc.name,
        "version": doc.version,
        "pages": pages,
        "fields": fields,
        "toc": toc,
        "metadata": metadata,
        "sizeBytes": doc.size_bytes,
        "canUndo": doc.can_undo,
        "canRedo": doc.can_redo,
    }


# --------------------------------------------------------------------------- #
# API request models
# --------------------------------------------------------------------------- #
class OrganizeReq(BaseModel):
    order: list[int]
    rotations: list[int] = []


class ApplyReq(BaseModel):
    items: list[dict[str, Any]] = []


class FieldsReq(BaseModel):
    values: dict[str, Any] = {}
    flatten: bool = False


class FindReq(BaseModel):
    query: str
    page: int | None = None
    regex: bool = False
    ignoreAccents: bool = True


class ReplaceTextReq(BaseModel):
    matches: list[dict[str, Any]]
    replacement: str
    font: str | None = None
    bold: bool | None = None
    italic: bool | None = None
    size: float | None = None
    color: str | None = None


class BlankPageReq(BaseModel):
    index: int | None = None
    width: float = 595.28
    height: float = 841.89


class DuplicatePageReq(BaseModel):
    index: int


class SplitReq(BaseModel):
    pages: str | list[int]
    mode: str = "single"  # "single" | "zip"


class CropReq(BaseModel):
    rect: list[float]
    pages: str | list[int] | None = None


class ResizeReq(BaseModel):
    preset: str = "a4"
    pages: str | list[int] | None = None


class WatermarkReq(BaseModel):
    text: str
    opacity: float = 0.22
    angle: float = 45.0
    size: float = 48.0
    color: str = "#6b7280"
    pages: str | list[int] | None = None


class HeadersReq(BaseModel):
    headerLeft: str = ""
    headerCenter: str = ""
    headerRight: str = ""
    footerLeft: str = ""
    footerCenter: str = ""
    footerRight: str = ""
    size: float = 9.5
    color: str = "#4b5563"
    margin: float = 28.0
    batesPrefix: str = "DOC-"
    batesStart: int = 1
    pages: str | list[int] | None = None


class CompressReq(BaseModel):
    preset: str = "ebook"


class ProtectReq(BaseModel):
    userPassword: str = ""
    ownerPassword: str = ""
    allowPrint: bool = True
    allowCopy: bool = True
    allowModify: bool = True


class MetadataReq(BaseModel):
    title: str = ""
    author: str = ""
    subject: str = ""
    keywords: str = ""
    creator: str = ""
    strip: bool = False


class OcrReq(BaseModel):
    pages: str | list[int] | None = None
    language: str = "eng"


class EditTextReq(BaseModel):
    page: int
    origRect: list[float]
    rect: list[float] | None = None
    text: str
    rawFont: str = ""
    font: str = "helv"
    bold: bool = False
    italic: bool = False
    size: float = 11.0
    color: str = "#111318"
    bg: str = "#ffffff"
    lineHeight: float = 1.28
    wordSpacing: float = 0.0
    align: str = "left"
    layoutMode: str = "reflow"  # "reflow" | "autofit" | "free"


class EditWordReq(BaseModel):
    page: int
    blockNo: int
    lineNo: int
    wordNo: int
    text: str
    rawFont: str | None = None
    font: str | None = None
    bold: bool | None = None
    italic: bool | None = None
    size: float | None = None
    color: str | None = None
    wordSpacing: float = 0.0


# --------------------------------------------------------------------------- #
# document lifecycle routes
# --------------------------------------------------------------------------- #
@app.get("/api/docs")
def list_docs():
    return {"docs": DOCS.list_docs()}


@app.post("/api/docs")
async def upload(
    files: list[UploadFile] = File(...),
    password: str | None = Form(default=None),
):
    """Create a document from one or more PDFs and/or images (merged in order)."""
    blobs: list[tuple[str, bytes]] = []
    total = 0
    for f in files:
        raw = await f.read()
        total += len(raw)
        if total > MAX_UPLOAD:
            raise HTTPException(413, "Upload too large (limit 60 MB)")
        fname = f.filename or "document.pdf"
        try:
            pdf_bytes = bytes_to_pdf_bytes(raw, filename=fname, content_type=f.content_type, password=password)
        except PasswordRequiredError as exc:
            return JSONResponse({"detail": str(exc), "code": "PASSWORD_REQUIRED"}, status_code=422)
        except InvalidPasswordError as exc:
            return JSONResponse({"detail": str(exc), "code": "INVALID_PASSWORD"}, status_code=422)
        except ValueError as exc:
            raise HTTPException(400, str(exc)) from exc
        except Exception as exc:  # noqa: BLE001
            raise HTTPException(400, f"Could not read {fname}: {exc}") from exc
        blobs.append((fname, pdf_bytes))

    if not blobs:
        raise HTTPException(400, "No file received")

    if len(blobs) == 1:
        payload = blobs[0][1]
        base_name = blobs[0][0]
        name = base_name if base_name.lower().endswith(".pdf") else f"{Path(base_name).stem}.pdf"
    else:
        payload = merge_pdf_blobs([b for _, b in blobs])
        name = f"{Path(blobs[0][0]).stem} +{len(blobs) - 1}.pdf"

    try:
        doc = DOCS.create(name, payload)
        doc.open().close()
    except Exception as exc:  # noqa: BLE001
        raise HTTPException(400, f"Could not read PDF: {exc}") from exc

    return describe(doc)


@app.get("/api/docs/{doc_id}")
def info(doc_id: str):
    return describe(get_doc(doc_id))


@app.delete("/api/docs/{doc_id}")
def delete_doc(doc_id: str):
    if not DOCS.delete(doc_id):
        raise HTTPException(404, "Document not found")
    RENDER_CACHE.invalidate_doc(doc_id)
    return {"deleted": doc_id}


# --------------------------------------------------------------------------- #
# rendering, text layer & outline
# --------------------------------------------------------------------------- #
@app.get("/api/docs/{doc_id}/pages/{index}.png")
def page_png(doc_id: str, index: int, s: float = 2.0, v: int | None = None):
    doc = get_doc(doc_id)
    if v is not None and v != doc.version:
        raise HTTPException(409, "Stale render request")
    s = max(0.2, min(4.0, s))
    key = (doc.id, doc.version, index, round(s, 2))
    cached = RENDER_CACHE.get(key)
    if cached is None:
        pdf = doc.open()
        try:
            if index < 0 or index >= pdf.page_count:
                raise HTTPException(404, "Page out of range")
            pix = pdf[index].get_pixmap(matrix=fitz.Matrix(s, s), alpha=False, colorspace=fitz.csRGB)
            cached = pix.tobytes("png")
        finally:
            pdf.close()
        RENDER_CACHE.put(key, cached)
    return Response(cached, media_type="image/png", headers={"Cache-Control": "no-store"})


@app.get("/api/docs/{doc_id}/pages/{index}/text")
def page_text(doc_id: str, index: int):
    doc = get_doc(doc_id)
    pdf = doc.open()
    try:
        if index < 0 or index >= pdf.page_count:
            raise HTTPException(404, "Page out of range")
        return {"page": index, "spans": extract_page_text_spans(pdf, index)}
    finally:
        pdf.close()


@app.get("/api/docs/{doc_id}/pages/{index}/blocks")
def page_blocks(doc_id: str, index: int):
    doc = get_doc(doc_id)
    pdf = doc.open()
    try:
        if index < 0 or index >= pdf.page_count:
            raise HTTPException(404, "Page out of range")
        return {"page": index, "blocks": extract_editable_blocks(pdf, index)}
    finally:
        pdf.close()


@app.get("/api/docs/{doc_id}/pages/{index}/words")
def page_words(doc_id: str, index: int):
    doc = get_doc(doc_id)
    pdf = doc.open()
    try:
        if index < 0 or index >= pdf.page_count:
            raise HTTPException(404, "Page out of range")
        return {"page": index, "words": extract_page_words(pdf, index)}
    finally:
        pdf.close()


@app.post("/api/docs/{doc_id}/edit-word")
def edit_word_route(doc_id: str, req: EditWordReq):
    doc = get_doc(doc_id)
    try:
        payload, meta = edit_word_in_place(
            doc.current,
            page_index=req.page,
            block_no=req.blockNo,
            line_no=req.lineNo,
            word_no=req.wordNo,
            new_text=req.text,
            raw_font=req.rawFont,
            font_family=req.font,
            bold=req.bold,
            italic=req.italic,
            size=req.size,
            color_hex=req.color,
            word_spacing=req.wordSpacing,
        )
    except IndexError as exc:
        raise HTTPException(404, str(exc)) from exc
    except ValueError as exc:
        raise HTTPException(400, str(exc)) from exc
    info_dict = commit_doc(doc, payload)
    return {"info": info_dict, "layout": meta}


@app.post("/api/docs/{doc_id}/edit-text")
def edit_text_route(doc_id: str, req: EditTextReq):
    doc = get_doc(doc_id)
    if len(req.origRect) != 4:
        raise HTTPException(400, "origRect must have 4 coordinates")
    try:
        payload, meta = edit_text_block(
            doc.current,
            page_index=req.page,
            orig_rect_raw=req.origRect,
            target_rect_raw=req.rect,
            text=req.text,
            raw_font=req.rawFont,
            font_family=req.font,
            bold=req.bold,
            italic=req.italic,
            size=req.size,
            color_hex=req.color,
            bg_hex=req.bg,
            line_height=req.lineHeight,
            word_spacing=req.wordSpacing,
            align=req.align,
            layout_mode=req.layoutMode,
        )
    except IndexError as exc:
        raise HTTPException(404, str(exc)) from exc
    info_dict = commit_doc(doc, payload)
    return {"info": info_dict, "layout": meta}


@app.get("/api/docs/{doc_id}/toc")
def toc_route(doc_id: str):
    doc = get_doc(doc_id)
    pdf = doc.open()
    try:
        toc = [
            {"level": int(lvl), "title": str(title), "page": max(0, int(pno) - 1)}
            for lvl, title, pno in (pdf.get_toc() or [])
        ]
        return {"toc": toc}
    finally:
        pdf.close()


# --------------------------------------------------------------------------- #
# page management routes
# --------------------------------------------------------------------------- #
@app.post("/api/docs/{doc_id}/organize")
def organize(doc_id: str, req: OrganizeReq):
    doc = get_doc(doc_id)
    reader = PdfReader(io.BytesIO(doc.current))
    count = len(reader.pages)
    if not req.order or len(set(req.order)) != len(req.order):
        raise HTTPException(400, "Page order must be a list of unique page indexes")
    if any(i < 0 or i >= count for i in req.order):
        raise HTTPException(400, "Page index out of range")

    writer = PdfWriter()
    for pos, src in enumerate(req.order):
        page = writer.add_page(reader.pages[src])
        target = req.rotations[pos] if pos < len(req.rotations) else 0
        current = (page.get("/Rotate", 0) or 0) % 360
        delta = (int(target) - current) % 360
        if delta:
            page.rotate(delta)
    buf = io.BytesIO()
    writer.write(buf)
    return commit_doc(doc, buf.getvalue())


@app.post("/api/docs/{doc_id}/pages/blank")
def add_blank_page(doc_id: str, req: BlankPageReq):
    doc = get_doc(doc_id)
    payload = insert_blank_page(doc.current, index=req.index, width=req.width, height=req.height)
    return commit_doc(doc, payload)


@app.post("/api/docs/{doc_id}/pages/duplicate")
def dup_page(doc_id: str, req: DuplicatePageReq):
    doc = get_doc(doc_id)
    try:
        payload = duplicate_page(doc.current, req.index)
    except IndexError as exc:
        raise HTTPException(400, str(exc)) from exc
    return commit_doc(doc, payload)


@app.post("/api/docs/{doc_id}/append")
async def append_files(
    doc_id: str,
    files: list[UploadFile] = File(...),
    at_index: int | None = Form(default=None),
    password: str | None = Form(default=None),
):
    doc = get_doc(doc_id)
    blobs: list[bytes] = []
    total = 0
    for f in files:
        raw = await f.read()
        total += len(raw)
        if total > MAX_UPLOAD:
            raise HTTPException(413, "Upload too large (limit 60 MB)")
        fname = f.filename or "extra.pdf"
        try:
            blobs.append(bytes_to_pdf_bytes(raw, filename=fname, content_type=f.content_type, password=password))
        except PasswordRequiredError as exc:
            return JSONResponse({"detail": str(exc), "code": "PASSWORD_REQUIRED"}, status_code=422)
        except InvalidPasswordError as exc:
            return JSONResponse({"detail": str(exc), "code": "INVALID_PASSWORD"}, status_code=422)
        except ValueError as exc:
            raise HTTPException(400, str(exc)) from exc
    if not blobs:
        raise HTTPException(400, "No file received")
    payload = append_pdfs(doc.current, blobs, at_index=at_index)
    return commit_doc(doc, payload)


@app.post("/api/docs/{doc_id}/split")
def split_route(doc_id: str, req: SplitReq):
    doc = get_doc(doc_id)
    pdf = doc.open()
    total = pdf.page_count
    pdf.close()
    try:
        pages = parse_page_ranges(req.pages, total)
        data, media_type, ext = split_pdf(doc.current, pages, mode=req.mode)
    except ValueError as exc:
        raise HTTPException(400, str(exc)) from exc
    stem = safe_stem(doc.name)
    return Response(
        data,
        media_type=media_type,
        headers={"Content-Disposition": f'attachment; filename="{stem}-extracted.{ext}"'},
    )


@app.post("/api/docs/{doc_id}/crop")
def crop_route(doc_id: str, req: CropReq):
    doc = get_doc(doc_id)
    if len(req.rect) != 4:
        raise HTTPException(400, "Crop rect must have 4 coordinates")
    pdf = doc.open()
    total = pdf.page_count
    pdf.close()
    pages = parse_page_ranges(req.pages, total)
    if not pages:
        raise HTTPException(400, "No valid pages selected")
    payload = crop_pages(doc.current, req.rect, pages)
    return commit_doc(doc, payload)


@app.post("/api/docs/{doc_id}/resize")
def resize_route(doc_id: str, req: ResizeReq):
    doc = get_doc(doc_id)
    pdf = doc.open()
    total = pdf.page_count
    pdf.close()
    pages = parse_page_ranges(req.pages, total)
    try:
        payload = resize_pages(doc.current, req.preset, pages)
    except ValueError as exc:
        raise HTTPException(400, str(exc)) from exc
    return commit_doc(doc, payload)


# --------------------------------------------------------------------------- #
# watermark, headers, compress, protect, metadata, export, ocr
# --------------------------------------------------------------------------- #
@app.post("/api/docs/{doc_id}/watermark")
def watermark_route(doc_id: str, req: WatermarkReq):
    doc = get_doc(doc_id)
    if not req.text.strip():
        raise HTTPException(400, "Watermark text is required")
    pdf = doc.open()
    total = pdf.page_count
    pdf.close()
    pages = parse_page_ranges(req.pages, total)
    payload = apply_watermark(
        doc.current, req.text.strip(),
        opacity=req.opacity, angle=req.angle, size=req.size, color_hex=req.color, pages=pages,
    )
    return commit_doc(doc, payload)


@app.post("/api/docs/{doc_id}/headers")
def headers_route(doc_id: str, req: HeadersReq):
    doc = get_doc(doc_id)
    pdf = doc.open()
    total = pdf.page_count
    pdf.close()
    pages = parse_page_ranges(req.pages, total)
    payload = apply_header_footer(
        doc.current,
        header_left=req.headerLeft,
        header_center=req.headerCenter,
        header_right=req.headerRight,
        footer_left=req.footerLeft,
        footer_center=req.footerCenter,
        footer_right=req.footerRight,
        size=req.size,
        color_hex=req.color,
        margin=req.margin,
        bates_prefix=req.batesPrefix,
        bates_start=req.batesStart,
        pages=pages,
    )
    return commit_doc(doc, payload)


@app.post("/api/docs/{doc_id}/compress")
def compress_route(doc_id: str, req: CompressReq):
    doc = get_doc(doc_id)
    out, before, after = compress_pdf(doc.current, preset=req.preset)
    info_dict = commit_doc(doc, out)
    return {"info": info_dict, "beforeBytes": before, "afterBytes": after}


@app.post("/api/docs/{doc_id}/protect")
def protect_route(doc_id: str, req: ProtectReq):
    doc = get_doc(doc_id)
    try:
        encrypted = encrypt_pdf(
            doc.current,
            user_password=req.userPassword,
            owner_password=req.ownerPassword,
            allow_print=req.allowPrint,
            allow_copy=req.allowCopy,
            allow_modify=req.allowModify,
        )
    except ValueError as exc:
        raise HTTPException(400, str(exc)) from exc
    stem = safe_stem(doc.name)
    return Response(
        encrypted,
        media_type="application/pdf",
        headers={"Content-Disposition": f'attachment; filename="{stem}-protected.pdf"'},
    )


@app.get("/api/docs/{doc_id}/metadata")
def get_meta_route(doc_id: str):
    doc = get_doc(doc_id)
    return {"metadata": get_metadata(doc.current)}


@app.post("/api/docs/{doc_id}/metadata")
def set_meta_route(doc_id: str, req: MetadataReq):
    doc = get_doc(doc_id)
    payload = set_metadata(
        doc.current,
        {
            "title": req.title,
            "author": req.author,
            "subject": req.subject,
            "keywords": req.keywords,
            "creator": req.creator,
        },
        strip=req.strip,
    )
    return commit_doc(doc, payload)


@app.get("/api/docs/{doc_id}/export")
def export_route(doc_id: str, fmt: str = "png", dpi: int = 150, pages: str | None = None):
    doc = get_doc(doc_id)
    stem = safe_stem(doc.name)
    fmt_l = fmt.lower()
    if fmt_l in ("png", "jpg", "jpeg"):
        pdf = doc.open()
        total = pdf.page_count
        pdf.close()
        page_list = parse_page_ranges(pages, total)
        data = export_images_zip(doc.current, fmt=fmt_l, dpi=dpi, pages=page_list)
        return Response(
            data,
            media_type="application/zip",
            headers={"Content-Disposition": f'attachment; filename="{stem}-pages-{fmt_l}.zip"'},
        )
    if fmt_l == "txt":
        txt = export_text(doc.current)
        return Response(
            txt.encode("utf-8"),
            media_type="text/plain; charset=utf-8",
            headers={"Content-Disposition": f'attachment; filename="{stem}.txt"'},
        )
    if fmt_l == "md":
        md = export_markdown(doc.current)
        return Response(
            md.encode("utf-8"),
            media_type="text/markdown; charset=utf-8",
            headers={"Content-Disposition": f'attachment; filename="{stem}.md"'},
        )
    raise HTTPException(400, f"Unsupported export format: {fmt}")


@app.post("/api/docs/{doc_id}/ocr")
def ocr_route(doc_id: str, req: OcrReq):
    doc = get_doc(doc_id)
    pdf = doc.open()
    total = pdf.page_count
    pdf.close()
    pages = parse_page_ranges(req.pages, total)
    try:
        payload, processed = run_ocr(doc.current, pages=pages, language=req.language)
    except RuntimeError as exc:
        raise HTTPException(501, str(exc)) from exc
    info_dict = commit_doc(doc, payload)
    return {"info": info_dict, "processed": processed}


# --------------------------------------------------------------------------- #
# annotations, forms, search, undo/redo, download
# --------------------------------------------------------------------------- #
@app.post("/api/docs/{doc_id}/apply")
def apply(doc_id: str, req: ApplyReq):
    doc = get_doc(doc_id)
    if not req.items:
        return {"info": describe(doc), "stats": {}}
    pdf = doc.open()
    try:
        stats = apply_items(pdf, req.items)
        if stats["texts"]:
            try:
                pdf.subset_fonts()
            except Exception:  # noqa: BLE001
                pass
        payload = pdf.tobytes(garbage=4, deflate=True)
    finally:
        pdf.close()
    info_dict = commit_doc(doc, payload)
    return {"info": info_dict, "stats": stats}


@app.post("/api/docs/{doc_id}/fields")
def fill_fields(doc_id: str, req: FieldsReq):
    doc = get_doc(doc_id)
    pdf = doc.open()
    filled = 0
    try:
        for page in pdf:
            for w in page.widgets() or []:
                if w.field_name in req.values:
                    value = req.values[w.field_name]
                    try:
                        if w.field_type == fitz.PDF_WIDGET_TYPE_CHECKBOX:
                            w.field_value = bool(value)
                        elif w.field_type == fitz.PDF_WIDGET_TYPE_RADIOBUTTON:
                            w.field_value = str(value) if value else False
                        else:
                            w.field_value = "" if value is None else str(value)
                        w.update()
                        filled += 1
                    except Exception:  # noqa: BLE001
                        continue
        if req.flatten:
            for page in pdf:
                for w in page.widgets() or []:
                    try:
                        w.field_flags = (w.field_flags or 0) | fitz.PDF_FIELD_IS_READ_ONLY
                        w.update()
                    except Exception:  # noqa: BLE001
                        pass
            try:
                pdf.bake()
            except Exception:  # noqa: BLE001
                pass
        payload = pdf.tobytes(garbage=3, deflate=True)
    finally:
        pdf.close()
    info_dict = commit_doc(doc, payload)
    return {"info": info_dict, "filled": filled}


@app.post("/api/docs/{doc_id}/find")
def find(doc_id: str, req: FindReq):
    doc = get_doc(doc_id)
    if not req.query.strip():
        raise HTTPException(400, "Empty query")
    pdf = doc.open()
    try:
        hits = find_text(
            pdf,
            req.query,
            page_index=req.page,
            use_regex=req.regex,
            ignore_accents=req.ignoreAccents,
        )
    except re.error as exc:
        raise HTTPException(400, f"Invalid regex: {exc}") from exc
    finally:
        pdf.close()
    return {"hits": hits}


@app.post("/api/docs/{doc_id}/replace-text")
def replace_text(doc_id: str, req: ReplaceTextReq):
    doc = get_doc(doc_id)
    if not req.matches:
        raise HTTPException(400, "No matches provided")
    try:
        payload, meta = replace_matches_in_place(
            doc.current,
            req.matches,
            req.replacement,
            font_family=req.font,
            bold=req.bold,
            italic=req.italic,
            size=req.size,
            color_hex=req.color,
        )
    except Exception as exc:
        raise HTTPException(400, f"Replace failed: {exc}") from exc
    info_dict = commit_doc(doc, payload)
    return {"info": info_dict, "result": meta}


@app.post("/api/docs/{doc_id}/undo")
def undo(doc_id: str):
    doc = get_doc(doc_id)
    if not doc.undo():
        raise HTTPException(400, "Nothing to undo")
    DOCS.save(doc)
    RENDER_CACHE.invalidate_doc(doc.id)
    return describe(doc)


@app.post("/api/docs/{doc_id}/redo")
def redo(doc_id: str):
    doc = get_doc(doc_id)
    if not doc.redo():
        raise HTTPException(400, "Nothing to redo")
    DOCS.save(doc)
    RENDER_CACHE.invalidate_doc(doc.id)
    return describe(doc)


@app.get("/api/docs/{doc_id}/download")
def download(doc_id: str):
    doc = get_doc(doc_id)
    stem = safe_stem(doc.name)
    return FileResponse(
        doc.dir / "current.pdf",
        media_type="application/pdf",
        filename=f"{stem}-edited.pdf",
    )


class UpdaterConfigReq(BaseModel):
    manifestUrl: str = ""


class DismissNoticeReq(BaseModel):
    noticeId: str = ""


@app.get("/api/updater/status")
def updater_status():
    return UPDATER.status()


@app.post("/api/updater/check")
def updater_check(req: UpdaterConfigReq | None = None):
    override = (req.manifestUrl if req else "").strip() or None
    return UPDATER.check(url_override=override)


@app.post("/api/updater/config")
def updater_config(req: UpdaterConfigReq):
    return UPDATER.set_manifest_url(req.manifestUrl)


@app.post("/api/updater/dismiss-notice")
def updater_dismiss_notice(req: DismissNoticeReq):
    return UPDATER.dismiss_notice(req.noticeId)


@app.post("/api/updater/download")
def updater_download():
    try:
        return UPDATER.start_download()
    except ValueError as exc:
        raise HTTPException(400, str(exc)) from exc


@app.post("/api/updater/install")
def updater_install():
    try:
        return UPDATER.launch_installer()
    except ValueError as exc:
        raise HTTPException(400, str(exc)) from exc


class TranslateKeyReq(BaseModel):
    engine: str
    apiKey: str = ""


class TranslatePreviewReq(BaseModel):
    text: str
    source: str = "auto"
    target: str = "fr"
    engine: str = "free"
    apiKey: str = ""


class TranslateDocReq(BaseModel):
    scope: str = "page"  # "block" | "page" | "document"
    page: int = 0
    blockRect: list[float] | None = None
    translatedText: str | None = None
    source: str = "auto"
    target: str = "fr"
    engine: str = "free"
    apiKey: str = ""


@app.get("/api/translate/config")
def translate_config():
    return {
        "languages": TRANSLATE_LANGUAGES,
        "engines": TRANSLATE_ENGINES,
        "keys": TRANSLATE_KEYS.configured_map(),
    }


@app.post("/api/translate/config")
def translate_save_key(req: TranslateKeyReq):
    if req.engine not in ("deepl", "gemini", "openai"):
        raise HTTPException(400, "Unsupported engine for API key")
    TRANSLATE_KEYS.set(req.engine, req.apiKey)
    return {"keys": TRANSLATE_KEYS.configured_map()}


@app.post("/api/translate/preview")
def translate_preview(req: TranslatePreviewReq):
    key = (req.apiKey or "").strip() or TRANSLATE_KEYS.get(req.engine)
    try:
        out = translate_text(req.text, source=req.source, target=req.target, engine=req.engine, api_key=key)
    except Exception as exc:
        raise HTTPException(400, str(exc)) from exc
    return {"translated": out}


@app.post("/api/docs/{doc_id}/translate")
def translate_doc(doc_id: str, req: TranslateDocReq):
    doc = get_doc(doc_id)
    key = (req.apiKey or "").strip() or TRANSLATE_KEYS.get(req.engine)
    try:
        payload, meta = translate_pdf_in_place(
            doc.current,
            scope=req.scope,
            page_index=req.page,
            block_rect=req.blockRect,
            translated_override=req.translatedText,
            source=req.source,
            target=req.target,
            engine=req.engine,
            api_key=key,
        )
    except Exception as exc:
        raise HTTPException(400, f"Translation failed: {exc}") from exc
    info_dict = commit_doc(doc, payload)
    return {"info": info_dict, "result": meta}


if SAMPLES_DIR.exists():
    app.mount("/samples", StaticFiles(directory=SAMPLES_DIR), name="samples")

app.mount("/", StaticFiles(directory=FRONTEND_DIR, html=True), name="static")
