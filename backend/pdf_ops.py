"""PDF processing operations for PDF Studio (PyMuPDF + pypdf)."""

from __future__ import annotations

import base64
import datetime
import io
import math
import re
import unicodedata
import zipfile
from typing import Any

import pymupdf as fitz


class PasswordRequiredError(Exception):
    """Raised when an uploaded PDF is encrypted and requires a password."""


class InvalidPasswordError(Exception):
    """Raised when the supplied password failed to unlock an encrypted PDF."""


IMAGE_EXTS = {".png", ".jpg", ".jpeg", ".webp", ".bmp", ".tif", ".tiff", ".gif"}

PAGE_SIZES: dict[str, tuple[float, float]] = {
    "a4": (595.28, 841.89),
    "letter": (612.0, 792.0),
    "legal": (612.0, 1008.0),
    "a3": (841.89, 1190.55),
    "a5": (419.53, 595.28),
}

SCRIPT_FONTS = [
    ((0x0980, 0x09FF), [
        "/usr/share/fonts/truetype/lohit-bengali/Lohit-Bengali.ttf",
        "/usr/share/fonts/truetype/noto/NotoSansBengali-Regular.ttf",
    ]),
    ((0x0600, 0x06FF), [
        "/usr/share/fonts/truetype/noto/NotoNaskhArabic-Regular.ttf",
        "/usr/share/fonts/truetype/noto/NotoSansArabic-Regular.ttf",
    ]),
    ((0x0900, 0x097F), [
        "/usr/share/fonts/truetype/lohit-devanagari/Lohit-Devanagari.ttf",
    ]),
]

BASE14_MAP = {
    ("helv", False, False): "helv",
    ("helv", True, False): "hebo",
    ("helv", False, True): "heit",
    ("helv", True, True): "hebi",
    ("times", False, False): "tiro",
    ("times", True, False): "tibo",
    ("times", False, True): "tiit",
    ("times", True, True): "tibi",
    ("cour", False, False): "cour",
    ("cour", True, False): "cobo",
    ("cour", False, True): "coit",
    ("cour", True, True): "cobi",
}


# --------------------------------------------------------------------------- #
# geometry & color helpers
# --------------------------------------------------------------------------- #
def rect_of(raw: Any) -> fitz.Rect:
    r = fitz.Rect([float(v) for v in raw])
    r.normalize()
    return r


def rgb(hex_color: str | None, fallback=(0.0, 0.0, 0.0)) -> tuple[float, float, float]:
    if not hex_color:
        return fallback
    h = str(hex_color).strip().lstrip("#")
    if len(h) == 3:
        h = "".join(c * 2 for c in h)
    if len(h) != 6:
        return fallback
    try:
        return tuple(int(h[i : i + 2], 16) / 255.0 for i in (0, 2, 4))  # type: ignore[return-value]
    except ValueError:
        return fallback


def int_color_to_hex(color_int: int | None) -> str:
    if color_int is None:
        return "#111318"
    r = (color_int >> 16) & 0xFF
    g = (color_int >> 8) & 0xFF
    b = color_int & 0xFF
    return f"#{r:02x}{g:02x}{b:02x}"


def parse_page_ranges(spec: str | list[int] | None, total: int) -> list[int]:
    """Parse 1-based range string like '1-3, 5' or 0-based list of ints into 0-based indices."""
    if spec is None:
        return list(range(total))
    if isinstance(spec, list):
        out = []
        for idx in spec:
            i = int(idx)
            if 0 <= i < total:
                out.append(i)
        return out
    text = str(spec).strip()
    if not text or text.lower() == "all":
        return list(range(total))
    result: list[int] = []
    for part in text.split(","):
        part = part.strip()
        if not part:
            continue
        if "-" in part:
            a_s, b_s = part.split("-", 1)
            a, b = int(a_s.strip()), int(b_s.strip())
            step = 1 if a <= b else -1
            for p in range(a, b + step, step):
                if 1 <= p <= total:
                    result.append(p - 1)
        else:
            p = int(part)
            if 1 <= p <= total:
                result.append(p - 1)
    return result


# --------------------------------------------------------------------------- #
# upload & conversion helpers
# --------------------------------------------------------------------------- #
def is_image_filename(filename: str | None, content_type: str | None = None) -> bool:
    if content_type and content_type.startswith("image/"):
        return True
    if not filename:
        return False
    lower = filename.lower()
    return any(lower.endswith(ext) for ext in IMAGE_EXTS)


def bytes_to_pdf_bytes(raw: bytes, filename: str = "document.pdf", content_type: str | None = None,
                       password: str | None = None) -> bytes:
    """Validate and normalize a PDF (unlocking if encrypted) or convert an image to PDF."""
    if raw.startswith(b"%PDF"):
        doc = fitz.open(stream=raw, filetype="pdf")
        try:
            if doc.needs_pass:
                if not password:
                    raise PasswordRequiredError("This PDF is password-protected")
                if not doc.authenticate(password):
                    raise InvalidPasswordError("Incorrect PDF password")
                return doc.tobytes(garbage=2, deflate=True)
            return raw
        finally:
            doc.close()

    if is_image_filename(filename, content_type):
        ext = filename.rsplit(".", 1)[-1].lower() if "." in filename else "png"
        if ext == "jpg":
            ext = "jpeg"
        img_doc = fitz.open(stream=raw, filetype=ext)
        try:
            return img_doc.convert_to_pdf()
        finally:
            img_doc.close()

    raise ValueError(f"{filename} is not a supported PDF or image file")


def merge_pdf_blobs(blobs: list[bytes]) -> bytes:
    if len(blobs) == 1:
        return blobs[0]
    out = fitz.open()
    try:
        for raw in blobs:
            src = fitz.open(stream=raw, filetype="pdf")
            try:
                out.insert_pdf(src)
            finally:
                src.close()
        return out.tobytes(garbage=3, deflate=True)
    finally:
        out.close()


# --------------------------------------------------------------------------- #
# typography & drawing
# --------------------------------------------------------------------------- #
def font_for(text: str, family: str = "helv", bold: bool = False, italic: bool = False) -> str:
    if all(0x20 <= ord(c) <= 0x7E or c in "\n\t" for c in text):
        fam = family if family in ("helv", "times", "cour") else "helv"
        return BASE14_MAP.get((fam, bool(bold), bool(italic)), "helv")
    return "china-ss"


def pick_font(text: str) -> fitz.Font:
    for (lo, hi), paths in SCRIPT_FONTS:
        if any(lo <= ord(c) <= hi for c in text):
            for path in paths:
                try:
                    return fitz.Font(fontfile=path)
                except Exception:  # noqa: BLE001
                    continue
    return fitz.Font("china-ss")


def wrap_lines(font: fitz.Font, text: str, fs: float, max_w: float) -> list[str]:
    lines: list[str] = []
    for para in text.split("\n"):
        line = ""
        for word in para.split(" "):
            trial = f"{line} {word}".strip()
            if not line or font.text_length(trial, fs) <= max_w:
                line = trial
            else:
                lines.append(line)
                line = word
        lines.append(line)
    return lines


def apply_text_transform(text: str, transform: str | None) -> str:
    if not transform or transform == "none":
        return text
    if transform == "uppercase":
        return text.upper()
    if transform == "lowercase":
        return text.lower()
    if transform == "capitalize":
        return re.sub(r"\b\w", lambda m: m.group(0).upper(), text.lower())
    return text


def draw_text(
    page: fitz.Page,
    rect: fitz.Rect,
    text: str,
    size: float | None,
    color: tuple[float, float, float],
    *,
    family: str = "helv",
    bold: bool = False,
    italic: bool = False,
    angle: float = 0.0,
    transform: str | None = None,
) -> None:
    text = apply_text_transform(text, transform)
    if not text.strip():
        return

    rot = float(angle or 0.0)
    has_non_ascii = any(ord(c) > 0x7E for c in text)
    # Use TextWriter with real TrueType/Base-14 font whenever French/Unicode, rich font, or rotation is used
    if has_non_ascii or family not in ("helv", "times", "cour") or abs(rot) > 0.1:
        from backend.text_edit import resolve_fitz_font
        font = resolve_fitz_font(text, family=family, bold=bold, italic=italic)
        fs = size or max(6.0, min(28.0, rect.height * 0.72))
        width = max(24.0, rect.x1 - rect.x0)
        tw = fitz.TextWriter(page.rect, color=color)
        y = rect.y0 + (getattr(font, "ascender", 0.8) or 0.8) * fs
        for line in wrap_lines(font, text, fs, width):
            tw.append((rect.x0, y), line, font=font, fontsize=fs)
            y += fs * 1.32
        if abs(rot) > 0.1:
            pivot = fitz.Point((rect.x0 + rect.x1) / 2.0, (rect.y0 + rect.y1) / 2.0)
            tw.write_text(page, morph=(pivot, fitz.Matrix(-rot)), overlay=True)
        else:
            tw.write_text(page, overlay=True)
        return

    fname = font_for(text, family=family, bold=bold, italic=italic)
    if fname != "china-ss":
        fs = size or max(6.0, min(28.0, rect.height * 0.7))
        box = fitz.Rect(rect.x0, rect.y0, max(rect.x1, rect.x0 + 12),
                        max(rect.y1, rect.y0 + fs * 1.35))
        for _ in range(6):
            try:
                if page.insert_textbox(box, text, fontsize=fs, fontname=fname,
                                       color=color, overlay=True, align=0) >= 0:
                    return
            except Exception:  # noqa: BLE001
                pass
            fs *= 0.85
        page.insert_text((box.x0, box.y0 + max(4.5, fs)), text, fontsize=max(4.5, fs),
                         fontname=fname, color=color, overlay=True)
        return

    font = pick_font(text)
    fs = size or max(6.0, min(28.0, rect.height * 0.72))
    width = max(24.0, rect.x1 - rect.x0)
    tw = fitz.TextWriter(page.rect, color=color)
    y = rect.y0 + font.ascender * fs
    for line in wrap_lines(font, text, fs, width):
        tw.append((rect.x0, y), line, font=font, fontsize=fs)
        y += fs * 1.32
    tw.write_text(page, overlay=True)


def draw_arrow(page: fitz.Page, a: fitz.Point, b: fitz.Point, color, width: float,
               opacity: float = 1.0) -> None:
    page.draw_line(a, b, color=color, width=width, stroke_opacity=opacity, overlay=True)
    ang = math.atan2(b.y - a.y, b.x - a.x)
    head = max(6.0, width * 3.2)
    for delta in (2.6, -2.6):
        page.draw_line(
            b,
            fitz.Point(b.x + head * math.cos(ang + delta), b.y + head * math.sin(ang + delta)),
            color=color, width=width, stroke_opacity=opacity, overlay=True,
        )


def draw_stamp(page: fitz.Page, rect: fitz.Rect, text: str, color: tuple[float, float, float]) -> None:
    """Draw a clean bordered rubber-stamp graphic."""
    page.draw_rect(rect, color=color, fill=color, fill_opacity=0.08, width=2.2, overlay=True)
    inner = fitz.Rect(rect.x0 + 3, rect.y0 + 3, rect.x1 - 3, rect.y1 - 3)
    if inner.width > 10 and inner.height > 10:
        page.draw_rect(inner, color=color, width=0.8, overlay=True)
    fs = max(8.0, min(28.0, rect.height * 0.45))
    for _ in range(5):
        if page.insert_textbox(inner, text.upper(), fontsize=fs, fontname="hebo",
                               color=color, align=1, overlay=True) >= 0:
            return
        fs *= 0.85


# --------------------------------------------------------------------------- #
# apply annotations, redactions, stamps, form fields
# --------------------------------------------------------------------------- #
def _apply_redactions(pdf: fitz.Document, items: list[dict]) -> int:
    by_page: dict[int, list[fitz.Rect]] = {}
    for it in items:
        by_page.setdefault(int(it["page"]), []).extend(rect_of(r) for r in it["rects"])
    touched = 0
    for page_no, rects in by_page.items():
        if page_no < 0 or page_no >= pdf.page_count:
            continue
        page = pdf[page_no]
        for r in rects:
            page.add_redact_annot(r, fill=(0, 0, 0))
            touched += 1
        page.apply_redactions(images=fitz.PDF_REDACT_IMAGE_REMOVE)
    return touched


def apply_items(pdf: fitz.Document, items: list[dict]) -> dict[str, int]:
    stats = {"redactions": 0, "annotations": 0, "texts": 0, "images": 0, "fields": 0, "skipped": 0}

    redactions = [it for it in items if it.get("type") == "redact"]
    if redactions:
        stats["redactions"] = _apply_redactions(pdf, redactions)

    for it in items:
        kind = it.get("type")
        if kind == "redact":
            continue
        page_no = int(it.get("page", -1))
        if page_no < 0 or page_no >= pdf.page_count:
            stats["skipped"] += 1
            continue
        page = pdf[page_no]
        color = rgb(it.get("color"), (0.95, 0.78, 0.1))
        fill_hex = it.get("fill")
        fill_rgb = rgb(fill_hex) if fill_hex else None
        width = float(it.get("width", 1.6))
        opacity = max(0.05, min(1.0, float(it.get("opacity", 1.0))))
        native = bool(it.get("native", False))

        try:
            if kind == "highlight":
                r = rect_of(it["rect"])
                if native:
                    annot = page.add_highlight_annot(r)
                    annot.set_colors(stroke=color)
                    annot.set_opacity(min(opacity, 0.5) if opacity == 1.0 else opacity)
                    annot.update()
                else:
                    hl_op = 0.32 if it.get("opacity") is None else opacity
                    page.draw_rect(r, color=None, fill=color, fill_opacity=hl_op, width=0, overlay=True)
                stats["annotations"] += 1
            elif kind == "rect":
                r = rect_of(it["rect"])
                if native:
                    annot = page.add_rect_annot(r)
                    annot.set_colors(stroke=color, fill=fill_rgb)
                    annot.set_border(width=width)
                    annot.set_opacity(opacity)
                    annot.update()
                else:
                    page.draw_rect(
                        r, color=color, fill=fill_rgb,
                        stroke_opacity=opacity, fill_opacity=opacity * 0.35 if fill_rgb else 1.0,
                        width=width, overlay=True,
                    )
                stats["annotations"] += 1
            elif kind == "ellipse":
                r = rect_of(it["rect"])
                if native:
                    annot = page.add_circle_annot(r)
                    annot.set_colors(stroke=color, fill=fill_rgb)
                    annot.set_border(width=width)
                    annot.set_opacity(opacity)
                    annot.update()
                else:
                    page.draw_oval(
                        r, color=color, fill=fill_rgb,
                        stroke_opacity=opacity, fill_opacity=opacity * 0.35 if fill_rgb else 1.0,
                        width=width, overlay=True,
                    )
                stats["annotations"] += 1
            elif kind == "line":
                pts = [fitz.Point(float(p[0]), float(p[1])) for p in it["points"]]
                if len(pts) >= 2:
                    if native:
                        annot = page.add_line_annot(pts[0], pts[-1])
                        annot.set_colors(stroke=color)
                        annot.set_border(width=width)
                        annot.set_opacity(opacity)
                        annot.update()
                    else:
                        page.draw_line(pts[0], pts[-1], color=color, width=width,
                                       stroke_opacity=opacity, overlay=True)
                    stats["annotations"] += 1
            elif kind == "arrow":
                pts = [fitz.Point(float(p[0]), float(p[1])) for p in it["points"]]
                if len(pts) >= 2:
                    draw_arrow(page, pts[0], pts[-1], color, width, opacity=opacity)
                    stats["annotations"] += 1
            elif kind == "ink":
                pts = [fitz.Point(float(p[0]), float(p[1])) for p in it["points"]]
                if native and len(pts) >= 2:
                    annot = page.add_ink_annot([[(p.x, p.y) for p in pts]])
                    annot.set_colors(stroke=color)
                    annot.set_border(width=width)
                    annot.set_opacity(opacity)
                    annot.update()
                elif len(pts) >= 2:
                    page.draw_polyline(pts, color=color, width=width, stroke_opacity=opacity,
                                       overlay=True, lineCap=1, lineJoin=1)
                elif pts:
                    page.draw_circle(pts[0], max(0.6, width / 2), color=color, fill=color,
                                     overlay=True)
                stats["annotations"] += 1
            elif kind == "note":
                r = rect_of(it["rect"])
                annot = page.add_text_annot(fitz.Point(r.x0, r.y0), str(it.get("text", "")), icon="Note")
                annot.set_colors(stroke=color)
                annot.update()
                stats["annotations"] += 1
            elif kind == "text":
                tcolor = rgb(it.get("color"), (0.1, 0.11, 0.13))
                txt_val = apply_text_transform(str(it.get("text", "")), it.get("transform"))
                fam = str(it.get("font", "helv"))
                is_b = bool(it.get("bold", False))
                is_i = bool(it.get("italic", False))
                rot = float(it.get("angle") or 0.0)
                if native and abs(rot) < 0.1:
                    r = rect_of(it["rect"])
                    annot = page.add_freetext_annot(
                        r, txt_val,
                        fontsize=float(it.get("size") or 12),
                        fontname=font_for(txt_val, family=fam, bold=is_b, italic=is_i),
                        text_color=tcolor,
                        fill_color=fill_rgb,
                    )
                    annot.update()
                else:
                    draw_text(
                        page, rect_of(it["rect"]), txt_val,
                        it.get("size"), tcolor,
                        family=fam,
                        bold=is_b,
                        italic=is_i,
                        angle=rot,
                    )
                stats["texts"] += 1
            elif kind == "textedit":
                r = rect_of(it["rect"])
                bg = rgb(it.get("bg"), (1.0, 1.0, 1.0))
                page.draw_rect(r, color=None, fill=bg, width=0, overlay=True)
                draw_text(
                    page, r, str(it.get("text", "")), it.get("size"),
                    rgb(it.get("color"), (0.1, 0.11, 0.13)),
                    family=str(it.get("font", "helv")),
                    bold=bool(it.get("bold", False)),
                    italic=bool(it.get("italic", False)),
                )
                stats["texts"] += 1
            elif kind == "stamp":
                draw_stamp(page, rect_of(it["rect"]), str(it.get("text", "APPROVED")),
                           rgb(it.get("color"), (0.85, 0.18, 0.15)))
                stats["annotations"] += 1
            elif kind == "image":
                raw = str(it.get("image", ""))
                if "," in raw:
                    raw = raw.split(",", 1)[1]
                blob = base64.b64decode(raw)
                page.insert_image(rect_of(it["rect"]), stream=blob,
                                  keep_proportion=True, overlay=True)
                stats["images"] += 1
            elif kind == "formfield":
                r = rect_of(it["rect"])
                w = fitz.Widget()
                w.field_name = str(it.get("name") or f"field_{stats['fields'] + 1}")
                ftype = str(it.get("fieldType", "text")).lower()
                if ftype == "checkbox":
                    w.field_type = fitz.PDF_WIDGET_TYPE_CHECKBOX
                    w.field_value = bool(it.get("value", False))
                elif ftype == "dropdown":
                    w.field_type = fitz.PDF_WIDGET_TYPE_COMBOBOX
                    opts = [str(o) for o in (it.get("options") or ["Option 1", "Option 2"])]
                    w.choice_values = opts
                    w.field_value = str(it.get("value") or (opts[0] if opts else ""))
                else:
                    w.field_type = fitz.PDF_WIDGET_TYPE_TEXT
                    w.field_value = str(it.get("value", ""))
                w.rect = r
                w.border_color = (0.25, 0.4, 0.85)
                w.fill_color = (0.96, 0.98, 1.0)
                w.text_fontsize = float(it.get("size") or 11)
                page.add_widget(w)
                stats["fields"] += 1
            else:
                stats["skipped"] += 1
        except Exception:  # noqa: BLE001
            stats["skipped"] += 1
    return stats


# --------------------------------------------------------------------------- #
# search & text layer
# --------------------------------------------------------------------------- #
def _span_style_at(page_dict: dict, rect: fitz.Rect) -> tuple[float, str, str]:
    """Return (font_size, hex_color, font_family) for the text span overlapping rect."""
    best_area = 0.0
    best = (max(4.0, rect.height * 0.9), "#111318", "helv")
    for block in page_dict.get("blocks", []):
        if block.get("type") != 0:
            continue
        for line in block.get("lines", []):
            for span in line.get("spans", []):
                sr = fitz.Rect(span["bbox"])
                inter = sr & rect
                if not inter.is_empty:
                    area = inter.width * inter.height
                    if area > best_area:
                        best_area = area
                        fn = str(span.get("font", "")).lower()
                        fam = "cour" if "cour" in fn or "mono" in fn else ("times" if "time" in fn or "serif" in fn else "helv")
                        best = (
                            round(float(span.get("size", rect.height * 0.9)), 2),
                            int_color_to_hex(span.get("color")),
                            fam,
                        )
    return best


def _fold_accents(text: str) -> str:
    """Fold French/European diacritics for accent-insensitive search (é -> e, ç -> c, œ -> oe)."""
    s = unicodedata.normalize("NFD", str(text or ""))
    s = "".join(ch for ch in s if unicodedata.category(ch) != "Mn")
    return s.replace("œ", "oe").replace("Œ", "OE").replace("æ", "ae").replace("Æ", "AE").lower()


def find_text(pdf: fitz.Document, query: str, page_index: int | None = None,
              use_regex: bool = False, ignore_accents: bool = True) -> list[dict[str, Any]]:
    """Strong Unicode & French-aware search returning full word/style metadata for true in-place replacement."""
    from backend.text_edit import extract_page_words

    q = unicodedata.normalize("NFC", query.strip())
    if not q:
        return []
    pages = [page_index] if page_index is not None else list(range(pdf.page_count))
    hits: list[dict[str, Any]] = []
    q_norm = _fold_accents(q) if ignore_accents else q.lower()
    pattern = re.compile(q, re.IGNORECASE) if use_regex else None
    pattern_folded = re.compile(q_norm, re.IGNORECASE) if (use_regex and ignore_accents) else None
    q_tokens = [tok for tok in q_norm.split() if tok]

    def _hit_from_words(pno: int, wlist: list[dict[str, Any]], matched_text: str) -> dict[str, Any]:
        first = wlist[0]
        rect = [
            round(min(w["rect"][0] for w in wlist), 2),
            round(min(w["rect"][1] for w in wlist), 2),
            round(max(w["rect"][2] for w in wlist), 2),
            round(max(w["rect"][3] for w in wlist), 2),
        ]
        return {
            "page": pno,
            "text": matched_text,
            "rect": rect,
            "size": first["size"],
            "color": first["color"],
            "bg": first["bg"],
            "font": first["font"],
            "rawFont": first["rawFont"],
            "bold": first["bold"],
            "italic": first["italic"],
            "baselineY": first["baselineY"],
            "blockNo": first["blockNo"],
            "lineNo": first["lineNo"],
            "wordNo": first["wordNo"],
            "wordCount": len(wlist),
        }

    for pno in pages:
        if pno < 0 or pno >= pdf.page_count:
            continue
        words = extract_page_words(pdf, pno)
        if not words:
            continue

        # Sort in natural reading order (line by line, left to right)
        ordered = sorted(words, key=lambda w: (w["blockNo"], round(w["baselineY"] / 3.0), w["rect"][0]))

        if use_regex and pattern is not None:
            for w in ordered:
                wtxt = w["text"]
                m = pattern.search(wtxt)
                if not m and pattern_folded is not None:
                    m = pattern_folded.search(_fold_accents(wtxt))
                if m:
                    hits.append(_hit_from_words(pno, [w], wtxt))
                    if len(hits) >= 300:
                        return hits
        elif len(q_tokens) <= 1:
            # Single-word or substring search (supports French accents, elisions like l'école, etc.)
            for w in ordered:
                wtxt = w["text"]
                hay = _fold_accents(wtxt) if ignore_accents else wtxt.lower()
                if q_norm in hay:
                    hits.append(_hit_from_words(pno, [w], wtxt))
                    if len(hits) >= 300:
                        return hits
        else:
            # Multi-word phrase search across consecutive words in reading order
            n = len(q_tokens)
            for i in range(0, len(ordered) - n + 1):
                window = ordered[i:i + n]
                win_norms = [(_fold_accents(w["text"]) if ignore_accents else w["text"].lower()) for w in window]
                # Exact/substring match for first and last tokens, exact for interior tokens
                ok = True
                for j, qt in enumerate(q_tokens):
                    if j == 0:
                        if not (win_norms[j].endswith(qt) or qt in win_norms[j]):
                            ok = False
                            break
                    elif j == n - 1:
                        if not (win_norms[j].startswith(qt) or qt in win_norms[j]):
                            ok = False
                            break
                    else:
                        if win_norms[j] != qt and qt not in win_norms[j]:
                            ok = False
                            break
                if ok:
                    matched_phrase = " ".join(w["text"] for w in window)
                    hits.append(_hit_from_words(pno, window, matched_phrase))
                    if len(hits) >= 300:
                        return hits
    return hits


def extract_page_text_spans(pdf: fitz.Document, page_index: int) -> list[dict[str, Any]]:
    page = pdf[page_index]
    pdict = page.get_text("dict")
    spans: list[dict[str, Any]] = []
    for block in pdict.get("blocks", []):
        if block.get("type") != 0:
            continue
        for line in block.get("lines", []):
            for span in line.get("spans", []):
                txt = span.get("text", "")
                if not txt.strip():
                    continue
                x0, y0, x1, y1 = span["bbox"]
                spans.append({
                    "text": txt,
                    "rect": [round(x0, 2), round(y0, 2), round(x1, 2), round(y1, 2)],
                    "size": round(float(span.get("size", 11.0)), 2),
                })
    return spans


# --------------------------------------------------------------------------- #
# page ops: blank, duplicate, split, crop, resize
# --------------------------------------------------------------------------- #
def insert_blank_page(pdf_bytes: bytes, index: int | None = None,
                      width: float = 595.28, height: float = 841.89) -> bytes:
    pdf = fitz.open(stream=pdf_bytes, filetype="pdf")
    try:
        pos = pdf.page_count if index is None else max(0, min(index, pdf.page_count))
        pdf.new_page(pno=pos, width=width, height=height)
        return pdf.tobytes(garbage=3, deflate=True)
    finally:
        pdf.close()


def duplicate_page(pdf_bytes: bytes, index: int) -> bytes:
    pdf = fitz.open(stream=pdf_bytes, filetype="pdf")
    try:
        if index < 0 or index >= pdf.page_count:
            raise IndexError("Page index out of range")
        pdf.copy_page(index, to=index + 1)
        return pdf.tobytes(garbage=3, deflate=True)
    finally:
        pdf.close()


def append_pdfs(base_bytes: bytes, extra_blobs: list[bytes], at_index: int | None = None) -> bytes:
    base = fitz.open(stream=base_bytes, filetype="pdf")
    try:
        pos = base.page_count if at_index is None else max(0, min(at_index, base.page_count))
        for raw in extra_blobs:
            src = fitz.open(stream=raw, filetype="pdf")
            try:
                base.insert_pdf(src, start_at=pos)
                pos += src.page_count
            finally:
                src.close()
        return base.tobytes(garbage=3, deflate=True)
    finally:
        base.close()


def split_pdf(pdf_bytes: bytes, pages: list[int], mode: str = "single") -> tuple[bytes, str, str]:
    src = fitz.open(stream=pdf_bytes, filetype="pdf")
    try:
        valid = [p for p in pages if 0 <= p < src.page_count]
        if not valid:
            raise ValueError("No valid pages selected")
        if mode == "zip":
            buf = io.BytesIO()
            with zipfile.ZipFile(buf, "w", zipfile.ZIP_DEFLATED) as zf:
                for p in valid:
                    single = fitz.open()
                    try:
                        single.insert_pdf(src, from_page=p, to_page=p)
                        zf.writestr(f"page-{p + 1}.pdf", single.tobytes(garbage=3, deflate=True))
                    finally:
                        single.close()
            return buf.getvalue(), "application/zip", "zip"

        out = fitz.open()
        try:
            for p in valid:
                out.insert_pdf(src, from_page=p, to_page=p)
            return out.tobytes(garbage=3, deflate=True), "application/pdf", "pdf"
        finally:
            out.close()
    finally:
        src.close()


def crop_pages(pdf_bytes: bytes, rect_raw: list[float], pages: list[int]) -> bytes:
    pdf = fitz.open(stream=pdf_bytes, filetype="pdf")
    try:
        crop = rect_of(rect_raw)
        for p in pages:
            if 0 <= p < pdf.page_count:
                page = pdf[p]
                clamped = crop & page.rect
                if not clamped.is_empty and clamped.width > 10 and clamped.height > 10:
                    page.set_cropbox(clamped)
        return pdf.tobytes(garbage=3, deflate=True)
    finally:
        pdf.close()


def resize_pages(pdf_bytes: bytes, preset: str, pages: list[int]) -> bytes:
    dims = PAGE_SIZES.get(preset.lower())
    if not dims:
        raise ValueError(f"Unknown page size preset: {preset}")
    target_w, target_h = dims
    src = fitz.open(stream=pdf_bytes, filetype="pdf")
    out = fitz.open()
    page_set = set(pages)
    try:
        for i in range(src.page_count):
            if i in page_set:
                np = out.new_page(width=target_w, height=target_h)
                np.show_pdf_page(np.rect, src, i, keep_proportion=True)
            else:
                out.insert_pdf(src, from_page=i, to_page=i)
        return out.tobytes(garbage=3, deflate=True)
    finally:
        out.close()
        src.close()


# --------------------------------------------------------------------------- #
# watermark, headers/footers, page numbers
# --------------------------------------------------------------------------- #
def apply_watermark(
    pdf_bytes: bytes,
    text: str,
    *,
    opacity: float = 0.22,
    angle: float = 45.0,
    size: float = 48.0,
    color_hex: str = "#6b7280",
    pages: list[int] | None = None,
) -> bytes:
    pdf = fitz.open(stream=pdf_bytes, filetype="pdf")
    try:
        color = rgb(color_hex, (0.42, 0.45, 0.5))
        op = max(0.05, min(1.0, float(opacity)))
        fs = max(10.0, min(140.0, float(size)))
        targets = pages if pages is not None else list(range(pdf.page_count))
        font = fitz.Font("hebo") if font_for(text) != "china-ss" else pick_font(text)

        for pno in targets:
            if pno < 0 or pno >= pdf.page_count:
                continue
            page = pdf[pno]
            cx, cy = page.rect.width / 2.0, page.rect.height / 2.0
            tw_len = font.text_length(text, fs)
            tw = fitz.TextWriter(page.rect, color=color)
            tw.append((cx - tw_len / 2.0, cy + fs * 0.35), text, font=font, fontsize=fs)
            morph = (fitz.Point(cx, cy), fitz.Matrix(angle))
            tw.write_text(page, opacity=op, morph=morph, overlay=True)

        try:
            pdf.subset_fonts()
        except Exception:  # noqa: BLE001
            pass
        return pdf.tobytes(garbage=3, deflate=True)
    finally:
        pdf.close()


def apply_header_footer(
    pdf_bytes: bytes,
    *,
    header_left: str = "",
    header_center: str = "",
    header_right: str = "",
    footer_left: str = "",
    footer_center: str = "",
    footer_right: str = "",
    size: float = 9.5,
    color_hex: str = "#4b5563",
    margin: float = 28.0,
    bates_prefix: str = "DOC-",
    bates_start: int = 1,
    pages: list[int] | None = None,
) -> bytes:
    pdf = fitz.open(stream=pdf_bytes, filetype="pdf")
    try:
        color = rgb(color_hex, (0.3, 0.33, 0.39))
        total = pdf.page_count
        today = datetime.date.today().isoformat()
        targets = pages if pages is not None else list(range(total))

        def fmt(tpl: str, idx: int) -> str:
            if not tpl:
                return ""
            bates = f"{bates_prefix}{bates_start + idx:06d}"
            return (
                tpl.replace("{n}", str(idx + 1))
                .replace("{total}", str(total))
                .replace("{bates}", bates)
                .replace("{date}", today)
            )

        for pno in targets:
            if pno < 0 or pno >= total:
                continue
            page = pdf[pno]
            w, h = page.rect.width, page.rect.height
            top_box = fitz.Rect(margin, margin * 0.45, w - margin, margin + size * 1.6)
            bot_box = fitz.Rect(margin, h - margin - size * 1.2, w - margin, h - margin * 0.3)

            for tpl, box, align in (
                (header_left, top_box, 0),
                (header_center, top_box, 1),
                (header_right, top_box, 2),
                (footer_left, bot_box, 0),
                (footer_center, bot_box, 1),
                (footer_right, bot_box, 2),
            ):
                txt = fmt(tpl, pno)
                if txt:
                    page.insert_textbox(box, txt, fontsize=size, fontname="helv",
                                        color=color, align=align, overlay=True)
        return pdf.tobytes(garbage=3, deflate=True)
    finally:
        pdf.close()


# --------------------------------------------------------------------------- #
# compress, encrypt, metadata, export, ocr
# --------------------------------------------------------------------------- #
def compress_pdf(pdf_bytes: bytes, preset: str = "ebook") -> tuple[bytes, int, int]:
    presets = {
        "screen": (96, 55),
        "ebook": (144, 72),
        "print": (220, 86),
    }
    max_dpi, quality = presets.get(preset.lower(), presets["ebook"])
    before = len(pdf_bytes)
    pdf = fitz.open(stream=pdf_bytes, filetype="pdf")
    try:
        seen_xrefs: set[int] = set()
        for page in pdf:
            for img in page.get_images(full=True):
                xref = img[0]
                if xref in seen_xrefs:
                    continue
                seen_xrefs.add(xref)
                try:
                    pix = fitz.Pixmap(pdf, xref)
                    if pix.n > 4:
                        pix = fitz.Pixmap(fitz.csRGB, pix)
                    if pix.alpha:
                        pix = fitz.Pixmap(fitz.csRGB, pix)
                    # Downscale large images proportionally
                    max_dim = max_dpi * 10
                    if pix.width > max_dim or pix.height > max_dim:
                        scale = max_dim / max(pix.width, pix.height)
                        new_w = max(1, int(pix.width * scale))
                        new_h = max(1, int(pix.height * scale))
                        pix = fitz.Pixmap(pix, new_w, new_h, None)
                    jpg = pix.tobytes("jpeg", jpg_quality=quality)
                    page.replace_image(xref, stream=jpg)
                except Exception:  # noqa: BLE001
                    continue
        out = pdf.tobytes(garbage=4, deflate=True, clean=True)
        return out, before, len(out)
    finally:
        pdf.close()


def encrypt_pdf(
    pdf_bytes: bytes,
    *,
    user_password: str = "",
    owner_password: str = "",
    allow_print: bool = True,
    allow_copy: bool = True,
    allow_modify: bool = True,
) -> bytes:
    if not user_password and not owner_password:
        raise ValueError("Provide at least a user or owner password")
    perms = 0
    if allow_print:
        perms |= fitz.PDF_PERM_PRINT | fitz.PDF_PERM_PRINT_HQ
    if allow_copy:
        perms |= fitz.PDF_PERM_COPY | fitz.PDF_PERM_ACCESSIBILITY
    if allow_modify:
        perms |= fitz.PDF_PERM_MODIFY | fitz.PDF_PERM_ANNOTATE | fitz.PDF_PERM_FORM
    pdf = fitz.open(stream=pdf_bytes, filetype="pdf")
    try:
        return pdf.tobytes(
            garbage=3,
            deflate=True,
            encryption=fitz.PDF_ENCRYPT_AES_256,
            user_pw=user_password,
            owner_pw=owner_password or user_password,
            permissions=perms,
        )
    finally:
        pdf.close()


def get_metadata(pdf_bytes: bytes) -> dict[str, str]:
    pdf = fitz.open(stream=pdf_bytes, filetype="pdf")
    try:
        m = pdf.metadata or {}
        return {
            "title": m.get("title") or "",
            "author": m.get("author") or "",
            "subject": m.get("subject") or "",
            "keywords": m.get("keywords") or "",
            "creator": m.get("creator") or "",
            "producer": m.get("producer") or "",
        }
    finally:
        pdf.close()


def set_metadata(pdf_bytes: bytes, meta: dict[str, str], strip: bool = False) -> bytes:
    pdf = fitz.open(stream=pdf_bytes, filetype="pdf")
    try:
        if strip:
            pdf.set_metadata({})
            try:
                pdf.del_xml_metadata()
            except Exception:  # noqa: BLE001
                pass
        else:
            current = dict(pdf.metadata or {})
            for k in ("title", "author", "subject", "keywords", "creator"):
                if k in meta:
                    current[k] = str(meta[k] or "")
            pdf.set_metadata(current)
        return pdf.tobytes(garbage=3, deflate=True)
    finally:
        pdf.close()


def export_images_zip(pdf_bytes: bytes, fmt: str = "png", dpi: int = 150,
                      pages: list[int] | None = None) -> bytes:
    fmt = "jpeg" if fmt.lower() in ("jpg", "jpeg") else "png"
    ext = "jpg" if fmt == "jpeg" else "png"
    scale = max(0.5, min(4.0, dpi / 72.0))
    pdf = fitz.open(stream=pdf_bytes, filetype="pdf")
    try:
        targets = pages if pages is not None else list(range(pdf.page_count))
        buf = io.BytesIO()
        with zipfile.ZipFile(buf, "w", zipfile.ZIP_DEFLATED) as zf:
            for p in targets:
                if 0 <= p < pdf.page_count:
                    pix = pdf[p].get_pixmap(matrix=fitz.Matrix(scale, scale), alpha=False, colorspace=fitz.csRGB)
                    zf.writestr(f"page-{p + 1}.{ext}", pix.tobytes(fmt))
        return buf.getvalue()
    finally:
        pdf.close()


def export_text(pdf_bytes: bytes) -> str:
    pdf = fitz.open(stream=pdf_bytes, filetype="pdf")
    try:
        parts = [f"--- Page {i + 1} ---\n{page.get_text('text').strip()}" for i, page in enumerate(pdf)]
        return "\n\n".join(parts) + "\n"
    finally:
        pdf.close()


def export_markdown(pdf_bytes: bytes) -> str:
    pdf = fitz.open(stream=pdf_bytes, filetype="pdf")
    try:
        try:
            import pymupdf4llm  # type: ignore[import-not-found]
            return pymupdf4llm.to_markdown(pdf)
        except Exception:  # noqa: BLE001
            parts = [f"## Page {i + 1}\n\n{page.get_text('text').strip()}" for i, page in enumerate(pdf)]
            return "\n\n---\n\n".join(parts) + "\n"
    finally:
        pdf.close()


def run_ocr(pdf_bytes: bytes, pages: list[int] | None = None, language: str = "eng") -> tuple[bytes, int]:
    """Run OCR on pages using PyMuPDF's Tesseract integration if installed."""
    pdf = fitz.open(stream=pdf_bytes, filetype="pdf")
    try:
        targets = pages if pages is not None else list(range(pdf.page_count))
        processed = 0
        for pno in targets:
            if pno < 0 or pno >= pdf.page_count:
                continue
            page = pdf[pno]
            try:
                tp = page.get_textpage_ocr(language=language, dpi=200, full=True)
                # Insert invisible OCR text layer
                for block in tp.extractDICT().get("blocks", []):
                    for line in block.get("lines", []):
                        for span in line.get("spans", []):
                            txt = span.get("text", "").strip()
                            if txt:
                                x0, y0, x1, y1 = span["bbox"]
                                page.insert_text(
                                    (x0, y1), txt,
                                    fontsize=max(4.0, float(span.get("size", 10))),
                                    render_mode=3,  # invisible searchable text
                                )
                processed += 1
            except Exception as exc:  # noqa: BLE001
                raise RuntimeError(
                    f"OCR requires Tesseract to be installed on the server ({exc})"
                ) from exc
        return pdf.tobytes(garbage=3, deflate=True), processed
    finally:
        pdf.close()
