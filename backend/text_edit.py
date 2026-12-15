"""Proper in-place PDF text inspection, font matching, word-spacing typesetting, and layout reflow."""

from __future__ import annotations

import os
import re
import unicodedata
from pathlib import Path
from typing import Any

import pymupdf as fitz

from backend.pdf_ops import BASE14_MAP, int_color_to_hex, pick_font, rect_of, rgb

# Common system font directories across Windows, macOS, and Linux
SYSTEM_FONT_DIRS = [
    Path("C:/Windows/Fonts"),
    Path("/usr/share/fonts"),
    Path("/usr/local/share/fonts"),
    Path("/System/Library/Fonts"),
    Path("/Library/Fonts"),
]

# Map normalized PDF font name tokens -> candidate system TTF filenames (regular, bold, italic, bold-italic)
FONT_FILE_CANDIDATES: dict[str, dict[tuple[bool, bool], list[str]]] = {
    "arial": {
        (False, False): ["arial.ttf", "LiberationSans-Regular.ttf", "DejaVuSans.ttf"],
        (True, False): ["arialbd.ttf", "LiberationSans-Bold.ttf", "DejaVuSans-Bold.ttf"],
        (False, True): ["ariali.ttf", "LiberationSans-Italic.ttf", "DejaVuSans-Oblique.ttf"],
        (True, True): ["arialbi.ttf", "LiberationSans-BoldItalic.ttf", "DejaVuSans-BoldOblique.ttf"],
    },
    "helvetica": {
        (False, False): ["arial.ttf", "LiberationSans-Regular.ttf", "DejaVuSans.ttf"],
        (True, False): ["arialbd.ttf", "LiberationSans-Bold.ttf", "DejaVuSans-Bold.ttf"],
        (False, True): ["ariali.ttf", "LiberationSans-Italic.ttf", "DejaVuSans-Oblique.ttf"],
        (True, True): ["arialbi.ttf", "LiberationSans-BoldItalic.ttf", "DejaVuSans-BoldOblique.ttf"],
    },
    "calibri": {
        (False, False): ["calibri.ttf", "Carlito-Regular.ttf", "arial.ttf"],
        (True, False): ["calibrib.ttf", "Carlito-Bold.ttf", "arialbd.ttf"],
        (False, True): ["calibrii.ttf", "Carlito-Italic.ttf", "ariali.ttf"],
        (True, True): ["calibriz.ttf", "Carlito-BoldItalic.ttf", "arialbi.ttf"],
    },
    "segoe": {
        (False, False): ["segoeui.ttf", "arial.ttf"],
        (True, False): ["segoeuib.ttf", "arialbd.ttf"],
        (False, True): ["segoeuii.ttf", "ariali.ttf"],
        (True, True): ["segoeuiz.ttf", "arialbi.ttf"],
    },
    "times": {
        (False, False): ["times.ttf", "LiberationSerif-Regular.ttf", "DejaVuSerif.ttf"],
        (True, False): ["timesbd.ttf", "LiberationSerif-Bold.ttf", "DejaVuSerif-Bold.ttf"],
        (False, True): ["timesi.ttf", "LiberationSerif-Italic.ttf", "DejaVuSerif-Italic.ttf"],
        (True, True): ["timesbi.ttf", "LiberationSerif-BoldItalic.ttf", "DejaVuSerif-BoldItalic.ttf"],
    },
    "georgia": {
        (False, False): ["georgia.ttf", "times.ttf"],
        (True, False): ["georgiab.ttf", "timesbd.ttf"],
        (False, True): ["georgiai.ttf", "timesi.ttf"],
        (True, True): ["georgiaz.ttf", "timesbi.ttf"],
    },
    "courier": {
        (False, False): ["cour.ttf", "LiberationMono-Regular.ttf", "DejaVuSansMono.ttf"],
        (True, False): ["courbd.ttf", "LiberationMono-Bold.ttf", "DejaVuSansMono-Bold.ttf"],
        (False, True): ["couri.ttf", "LiberationMono-Italic.ttf", "DejaVuSansMono-Oblique.ttf"],
        (True, True): ["courbi.ttf", "LiberationMono-BoldItalic.ttf", "DejaVuSansMono-BoldOblique.ttf"],
    },
    "consolas": {
        (False, False): ["consola.ttf", "cour.ttf"],
        (True, False): ["consolab.ttf", "courbd.ttf"],
        (False, True): ["consolai.ttf", "couri.ttf"],
        (True, True): ["consolaz.ttf", "courbi.ttf"],
    },
    "verdana": {
        (False, False): ["verdana.ttf", "arial.ttf"],
        (True, False): ["verdanab.ttf", "arialbd.ttf"],
        (False, True): ["verdanai.ttf", "ariali.ttf"],
        (True, True): ["verdanaz.ttf", "arialbi.ttf"],
    },
    "tahoma": {
        (False, False): ["tahoma.ttf", "arial.ttf"],
        (True, False): ["tahomabd.ttf", "arialbd.ttf"],
        (False, True): ["tahoma.ttf", "ariali.ttf"],
        (True, True): ["tahomabd.ttf", "arialbi.ttf"],
    },
    "trebuchet": {
        (False, False): ["trebuc.ttf", "arial.ttf"],
        (True, False): ["trebucbd.ttf", "arialbd.ttf"],
        (False, True): ["trebucit.ttf", "ariali.ttf"],
        (True, True): ["trebucbi.ttf", "arialbi.ttf"],
    },
    "cambria": {
        (False, False): ["cambria.ttc", "cambriab.ttf", "times.ttf"],
        (True, False): ["cambriab.ttf", "timesbd.ttf"],
        (False, True): ["cambriai.ttf", "timesi.ttf"],
        (True, True): ["cambriaz.ttf", "timesbi.ttf"],
    },
    "garamond": {
        (False, False): ["gara.ttf", "pala.ttf", "times.ttf"],
        (True, False): ["garabd.ttf", "palab.ttf", "timesbd.ttf"],
        (False, True): ["garait.ttf", "palai.ttf", "timesi.ttf"],
        (True, True): ["garabd.ttf", "palabi.ttf", "timesbi.ttf"],
    },
    "palatino": {
        (False, False): ["pala.ttf", "times.ttf"],
        (True, False): ["palab.ttf", "timesbd.ttf"],
        (False, True): ["palai.ttf", "timesi.ttf"],
        (True, True): ["palabi.ttf", "timesbi.ttf"],
    },
    "constantia": {
        (False, False): ["constan.ttf", "georgia.ttf", "times.ttf"],
        (True, False): ["constanb.ttf", "georgiab.ttf", "timesbd.ttf"],
        (False, True): ["constani.ttf", "georgiai.ttf", "timesi.ttf"],
        (True, True): ["constanz.ttf", "georgiaz.ttf", "timesbi.ttf"],
    },
    "candara": {
        (False, False): ["candara.ttf", "calibri.ttf", "arial.ttf"],
        (True, False): ["candarab.ttf", "calibrib.ttf", "arialbd.ttf"],
        (False, True): ["candarai.ttf", "calibrii.ttf", "ariali.ttf"],
        (True, True): ["candaraz.ttf", "calibriz.ttf", "arialbi.ttf"],
    },
    "corbel": {
        (False, False): ["corbel.ttf", "calibri.ttf", "arial.ttf"],
        (True, False): ["corbelb.ttf", "calibrib.ttf", "arialbd.ttf"],
        (False, True): ["corbeli.ttf", "calibrii.ttf", "ariali.ttf"],
        (True, True): ["corbelz.ttf", "calibriz.ttf", "arialbi.ttf"],
    },
    "franklin": {
        (False, False): ["framd.ttf", "arial.ttf"],
        (True, False): ["framd.ttf", "arialbd.ttf"],
        (False, True): ["framdit.ttf", "ariali.ttf"],
        (True, True): ["framdit.ttf", "arialbi.ttf"],
    },
    "segoepr": {
        (False, False): ["segoepr.ttf", "segoeui.ttf", "arial.ttf"],
        (True, False): ["segoeprb.ttf", "segoeuib.ttf", "arialbd.ttf"],
        (False, True): ["segoepr.ttf", "segoeuii.ttf", "ariali.ttf"],
        (True, True): ["segoeprb.ttf", "segoeuiz.ttf", "arialbi.ttf"],
    },
}

FONT_KEY_TO_BASE = {
    "helv": ("helvetica", "helv"),
    "calibri": ("calibri", "helv"),
    "segoe": ("segoe", "helv"),
    "verdana": ("verdana", "helv"),
    "tahoma": ("tahoma", "helv"),
    "trebuchet": ("trebuchet", "helv"),
    "candara": ("candara", "helv"),
    "corbel": ("corbel", "helv"),
    "franklin": ("franklin", "helv"),
    "segoepr": ("segoepr", "helv"),
    "times": ("times", "times"),
    "georgia": ("georgia", "times"),
    "cambria": ("cambria", "times"),
    "garamond": ("garamond", "times"),
    "palatino": ("palatino", "times"),
    "constantia": ("constantia", "times"),
    "cour": ("courier", "cour"),
    "consolas": ("consolas", "cour"),
}

_FONT_INDEX: dict[str, Path] | None = None


def _get_font_index() -> dict[str, Path]:
    global _FONT_INDEX
    if _FONT_INDEX is not None:
        return _FONT_INDEX
    idx: dict[str, Path] = {}
    for root in SYSTEM_FONT_DIRS:
        if not root.exists():
            continue
        try:
            for dirpath, _, filenames in os.walk(root):
                for fn in filenames:
                    low = fn.lower()
                    if low.endswith((".ttf", ".otf", ".ttc")) and low not in idx:
                        idx[low] = Path(dirpath) / fn
        except OSError:
            continue
    _FONT_INDEX = idx
    return idx


def clean_pdf_font_name(raw_font: str) -> str:
    """Strip subset prefix like 'BCDFEE+Calibri-Bold' -> 'Calibri-Bold'."""
    if "+" in raw_font and len(raw_font.split("+", 1)[0]) == 6:
        return raw_font.split("+", 1)[1]
    return raw_font


def classify_font(raw_font: str, flags: int = 0) -> tuple[str, bool, bool]:
    """Infer (font_key, bold, italic) from PDF font name and PyMuPDF span flags."""
    name = clean_pdf_font_name(raw_font).lower()
    bold = bool(flags & 16) or any(k in name for k in ("bold", "hebo", "hebi", "tibo", "tibi", "cobo", "cobi", "black", "heavy", "demi", "semibold"))
    italic = bool(flags & 2) or any(k in name for k in ("italic", "oblique", "heit", "hebi", "tiit", "tibi", "coit", "cobi", "slant"))

    for key, tokens in (
        ("consolas", ("consola",)),
        ("cour", ("cour", "mono", "menlo", "code", "fixed")),
        ("georgia", ("georgia",)),
        ("cambria", ("cambria",)),
        ("palatino", ("palatino", "pala", "bookantiqua")),
        ("constantia", ("constan", "constantia")),
        ("garamond", ("garamond", "gara")),
        ("times", ("time", "tiro", "tibo", "tiit", "tibi", "serif")),
        ("candara", ("candara",)),
        ("corbel", ("corbel",)),
        ("franklin", ("franklin", "framd")),
        ("segoepr", ("segoepr", "segoeprint")),
        ("calibri", ("calibri", "carlito")),
        ("segoe", ("segoe",)),
        ("verdana", ("verdana",)),
        ("tahoma", ("tahoma",)),
        ("trebuchet", ("trebuc", "trebuchet")),
    ):
        if any(tok in name for tok in tokens):
            return key, bold, italic
    if bool(flags & 8):
        return "cour", bold, italic
    return "helv", bold, italic


def _font_supports_text(font: fitz.Font, text: str) -> bool:
    """Return True if `font` has glyphs for every printable character in `text`."""
    for ch in text:
        if ch.isspace() or ord(ch) < 0x20:
            continue
        try:
            if not font.has_glyph(ord(ch)):
                return False
        except Exception:  # noqa: BLE001
            return False
    return True


def resolve_fitz_font(text: str, raw_font: str = "", family: str = "helv",
                      bold: bool = False, italic: bool = False) -> fitz.Font:
    """Resolve the closest available fitz.Font with full French/European Unicode glyph support."""
    norm_text = unicodedata.normalize("NFC", text or "")
    fam = family if family in FONT_KEY_TO_BASE else "helv"
    cand_key, b14_fam = FONT_KEY_TO_BASE[fam]
    key = cand_key

    # Only refine from raw_font if user kept generic helv/times/cour AND raw_font shares the same base family
    if raw_font and fam in ("helv", "times", "cour"):
        raw_key, _, _ = classify_font(raw_font)
        raw_cand, raw_b14 = FONT_KEY_TO_BASE.get(raw_key, ("helvetica", "helv"))
        if raw_b14 == b14_fam:
            key = raw_cand

    idx = _get_font_index()
    # Try TrueType / OpenType system fonts first — these support full French & Latin Extended glyphs
    for cand in FONT_FILE_CANDIDATES.get(key, {}).get((bool(bold), bool(italic)), []):
        path = idx.get(cand.lower())
        if path and path.exists():
            try:
                fobj = fitz.Font(fontfile=str(path))
                if _font_supports_text(fobj, norm_text):
                    return fobj
            except Exception:  # noqa: BLE001
                continue

    # Fallback: try Arial / LiberationSans / DejaVuSans for Latin Extended (French, German, etc.)
    for fallback_ttf in ("arial.ttf", "liberationSans-regular.ttf", "dejavusans.ttf"):
        path = idx.get(fallback_ttf.lower())
        if path and path.exists():
            try:
                fobj = fitz.Font(fontfile=str(path))
                if _font_supports_text(fobj, norm_text):
                    return fobj
            except Exception:  # noqa: BLE001
                continue

    is_latin1 = all(ord(c) <= 0xFF or c in "\n\t" for c in norm_text)
    if is_latin1:
        b14 = BASE14_MAP.get((b14_fam, bool(bold), bool(italic)), "helv")
        return fitz.Font(b14)

    return pick_font(norm_text)


def _sample_bg_hex(pix: fitz.Pixmap, rect: fitz.Rect, page_rect: fitz.Rect) -> str:
    """Sample background color right around the block's corners from a 1x RGB pixmap."""
    w, h = pix.width, pix.height
    if w <= 0 or h <= 0:
        return "#ffffff"
    sx = w / max(1.0, page_rect.width)
    sy = h / max(1.0, page_rect.height)
    pts = [
        (rect.x0 - 2, rect.y0 - 2),
        (rect.x1 + 2, rect.y0 - 2),
        (rect.x0 - 2, rect.y1 + 2),
        (rect.x1 + 2, rect.y1 + 2),
    ]
    samples = []
    for px, py in pts:
        ix = max(0, min(w - 1, int(px * sx)))
        iy = max(0, min(h - 1, int(py * sy)))
        r, g, b = pix.pixel(ix, iy)[:3]
        samples.append((r, g, b))
    # Pick the brightest sample (least likely to hit a border or adjacent glyph)
    r, g, b = max(samples, key=lambda c: c[0] + c[1] + c[2])
    return f"#{r:02x}{g:02x}{b:02x}"


def extract_editable_blocks(pdf: fitz.Document, page_index: int) -> list[dict[str, Any]]:
    """Inspect a page and return editable text blocks with detected font, size, color, spacing, and alignment."""
    page = pdf[page_index]
    pdict = page.get_text("dict")
    pix = page.get_pixmap(matrix=fitz.Matrix(1, 1), alpha=False, colorspace=fitz.csRGB)
    blocks_out: list[dict[str, Any]] = []

    for b_idx, block in enumerate(pdict.get("blocks", [])):
        if block.get("type") != 0:
            continue
        lines = block.get("lines", [])
        if not lines:
            continue

        line_texts: list[str] = []
        span_votes: list[tuple[int, dict[str, Any]]] = []
        line_ys: list[float] = []
        line_x0s: list[float] = []
        line_x1s: list[float] = []

        for line in lines:
            spans = [s for s in line.get("spans", []) if s.get("text", "")]
            if not spans:
                continue
            ltxt = "".join(s.get("text", "") for s in spans)
            if not ltxt.strip():
                continue
            line_texts.append(ltxt.rstrip())
            lb = line["bbox"]
            line_ys.append(lb[1])
            line_x0s.append(lb[0])
            line_x1s.append(lb[2])
            for s in spans:
                txt = s.get("text", "").strip()
                if txt:
                    span_votes.append((len(txt), s))

        if not line_texts or not span_votes:
            continue

        # Dominant span by character count
        _, dom = max(span_votes, key=lambda item: item[0])
        raw_font = str(dom.get("font", "Helvetica"))
        flags = int(dom.get("flags", 0))
        fam, bold, italic = classify_font(raw_font, flags)
        font_size = round(float(dom.get("size", 11.0)), 2)
        color_hex = int_color_to_hex(dom.get("color"))

        bx0, by0, bx1, by1 = block["bbox"]
        brect = fitz.Rect(bx0, by0, bx1, by1)
        bg_hex = _sample_bg_hex(pix, brect, page.rect)

        # Estimate line height ratio from actual vertical line steps
        line_height = 1.28
        if len(line_ys) >= 2:
            gaps = [line_ys[i + 1] - line_ys[i] for i in range(len(line_ys) - 1) if line_ys[i + 1] > line_ys[i]]
            if gaps and font_size > 0:
                avg_gap = sum(gaps) / len(gaps)
                line_height = round(max(1.0, min(2.5, avg_gap / font_size)), 2)

        # Infer horizontal alignment when there are multiple lines
        align = "left"
        if len(line_x0s) >= 2:
            left_spread = max(line_x0s) - min(line_x0s)
            right_spread = max(line_x1s) - min(line_x1s)
            centers = [(a + b) / 2.0 for a, b in zip(line_x0s, line_x1s)]
            center_spread = max(centers) - min(centers)
            if left_spread < 3.0 and right_spread < 3.0:
                align = "justify"
            elif center_spread < 3.0 and left_spread > 4.0:
                align = "center"
            elif right_spread < 3.0 and left_spread > 4.0:
                align = "right"

        blocks_out.append({
            "id": f"b{page_index}_{b_idx}",
            "page": page_index,
            "text": "\n".join(line_texts),
            "rect": [round(bx0, 2), round(by0, 2), round(bx1, 2), round(by1, 2)],
            "rawFont": clean_pdf_font_name(raw_font),
            "font": fam,
            "bold": bold,
            "italic": italic,
            "size": font_size,
            "color": color_hex,
            "bg": bg_hex,
            "lineHeight": line_height,
            "wordSpacing": 0.0,
            "align": align,
            "lineCount": len(line_texts),
        })

    return blocks_out


# --------------------------------------------------------------------------- #
# typesetting with custom word spacing, justification, and reflow
# --------------------------------------------------------------------------- #
def _measure_words(font: fitz.Font, words: list[str], fs: float, base_space: float, word_spacing: float) -> float:
    if not words:
        return 0.0
    total = sum(font.text_length(w, fs) for w in words)
    if len(words) > 1:
        total += (len(words) - 1) * (base_space + word_spacing)
    return total


def _layout_paragraph_lines(
    font: fitz.Font,
    text: str,
    fs: float,
    max_width: float,
    word_spacing: float = 0.0,
) -> list[tuple[list[str], bool]]:
    """Wrap text into lines of words. Returns [(words, is_paragraph_end), ...]."""
    base_space = max(fs * 0.24, font.text_length(" ", fs))
    result: list[tuple[list[str], bool]] = []
    paragraphs = text.split("\n")

    for para in paragraphs:
        stripped = para.strip()
        if not stripped:
            result.append(([], True))
            continue
        words = re.split(r"\s+", stripped)
        cur: list[str] = []
        for w in words:
            trial = cur + [w]
            if not cur or _measure_words(font, trial, fs, base_space, word_spacing) <= max_width:
                cur = trial
            else:
                result.append((cur, False))
                cur = [w]
        result.append((cur, True))
    return result


def _typeset_lines(
    page: fitz.Page,
    rect: fitz.Rect,
    font: fitz.Font,
    lines: list[tuple[list[str], bool]],
    fs: float,
    color: tuple[float, float, float],
    line_height: float,
    word_spacing: float,
    align: str,
) -> float:
    """Write wrapped lines onto page using TextWriter with exact word spacing & alignment. Returns total height used."""
    base_space = max(fs * 0.24, font.text_length(" ", fs))
    box_w = max(20.0, rect.width)
    step_y = fs * line_height
    asc = getattr(font, "ascender", 0.8) or 0.8
    y = rect.y0 + asc * fs

    tw = fitz.TextWriter(page.rect, color=color)
    for words, is_last in lines:
        if words:
            if align == "justify" and not is_last and len(words) > 1:
                words_w = sum(font.text_length(w, fs) for w in words)
                gap = max(base_space * 0.5, (box_w - words_w) / (len(words) - 1))
                x = rect.x0
            else:
                gap = max(1.0, base_space + word_spacing)
                line_w = sum(font.text_length(w, fs) for w in words) + max(0, len(words) - 1) * gap
                if align == "center":
                    x = rect.x0 + max(0.0, (box_w - line_w) / 2.0)
                elif align == "right":
                    x = rect.x0 + max(0.0, box_w - line_w)
                else:
                    x = rect.x0

            for idx, w in enumerate(words):
                tw.append((x, y), w, font=font, fontsize=fs)
                x += font.text_length(w, fs) + (gap if idx < len(words) - 1 else 0.0)
        y += step_y

    tw.write_text(page, overlay=True)
    return len(lines) * step_y


def edit_text_block(
    pdf_bytes: bytes,
    *,
    page_index: int,
    orig_rect_raw: list[float],
    target_rect_raw: list[float] | None,
    text: str,
    raw_font: str = "",
    font_family: str = "helv",
    bold: bool = False,
    italic: bool = False,
    size: float = 11.0,
    color_hex: str = "#111318",
    bg_hex: str = "#ffffff",
    line_height: float = 1.28,
    word_spacing: float = 0.0,
    align: str = "left",
    layout_mode: str = "reflow",  # "reflow" | "autofit" | "free"
) -> tuple[bytes, dict[str, Any]]:
    """Destructively replace a text block, preserving font/color/spacing and optionally reflowing page layout."""
    pdf = fitz.open(stream=pdf_bytes, filetype="pdf")
    try:
        if page_index < 0 or page_index >= pdf.page_count:
            raise IndexError("Page index out of range")

        page = pdf[page_index]
        orig_rect = rect_of(orig_rect_raw)
        target_rect = rect_of(target_rect_raw) if target_rect_raw else fitz.Rect(orig_rect)
        # Ensure reasonable minimum box width
        if target_rect.width < 24:
            target_rect.x1 = min(page.rect.width - 12, target_rect.x0 + max(120.0, orig_rect.width))

        font = resolve_fitz_font(text, raw_font=raw_font, family=font_family, bold=bold, italic=italic)
        fs = max(5.0, min(144.0, float(size)))
        lh = max(0.9, min(3.0, float(line_height)))
        ws = max(-6.0, min(30.0, float(word_spacing)))
        color = rgb(color_hex, (0.07, 0.07, 0.09))
        bg = rgb(bg_hex, (1.0, 1.0, 1.0))

        lines = _layout_paragraph_lines(font, text, fs, target_rect.width, ws)
        needed_h = max(fs * lh, len(lines) * fs * lh)

        # Mode: autofit -> gently tighten word spacing, line height, then font size to stay inside target_rect
        if layout_mode == "autofit" and target_rect.height > 8:
            max_h = target_rect.height + 2.0
            if needed_h > max_h:
                # Step 1: tighten word spacing slightly
                for trial_ws in (ws - 0.5, ws - 1.0, -1.5):
                    trial_lines = _layout_paragraph_lines(font, text, fs, target_rect.width, trial_ws)
                    if len(trial_lines) * fs * lh <= max_h:
                        ws = trial_ws
                        lines = trial_lines
                        needed_h = len(lines) * fs * lh
                        break
            if needed_h > max_h:
                # Step 2: tighten line height
                trial_lh = max(1.02, max_h / max(1, len(lines)) / fs)
                if len(lines) * fs * trial_lh <= max_h:
                    lh = trial_lh
                    needed_h = len(lines) * fs * lh
            # Step 3: scale font size down if still overflowing
            for _ in range(12):
                if needed_h <= max_h or fs <= 5.5:
                    break
                fs *= 0.92
                lines = _layout_paragraph_lines(font, text, fs, target_rect.width, ws)
                needed_h = len(lines) * fs * lh

        delta_y = round(needed_h - orig_rect.height, 2)
        reflowed = False

        # Step 1: Destructively remove ONLY the original text in orig_rect (keep graphics/images intact)
        page.add_redact_annot(orig_rect, fill=None)
        page.apply_redactions(
            images=fitz.PDF_REDACT_IMAGE_NONE,
            graphics=getattr(fitz, "PDF_REDACT_LINE_ART_NONE", 0),
        )

        # Step 2: If reflow mode and edited text grew taller, shift lower page content down cleanly!
        if layout_mode == "reflow" and delta_y > 3.0:
            # Check if there is any text block below orig_rect that would collide
            below_y = orig_rect.y1 + 1.0
            has_content_below = False
            for b in page.get_text("blocks"):
                if b[1] >= orig_rect.y1 - 2.0 and b[1] < target_rect.y0 + needed_h + 6.0:
                    has_content_below = True
                    break

            if has_content_below and below_y < page.rect.height - 8.0:
                reflowed = True
                # Snapshot current page (with old text already redacted)
                snap = fitz.open()
                snap.insert_pdf(pdf, from_page=page_index, to_page=page_index)

                orig_w, orig_h = page.rect.width, page.rect.height
                new_h = orig_h
                # Expand page height if lower content would be pushed past bottom margin
                content_bottom = max((b[3] for b in page.get_text("blocks")), default=orig_h - 36.0)
                if content_bottom + delta_y > orig_h - 18.0:
                    new_h = content_bottom + delta_y + 36.0

                # Rebuild the page cleanly: top portion static, lower portion shifted down by delta_y
                rebuilt = fitz.open()
                np = rebuilt.new_page(width=orig_w, height=new_h)
                top_clip = fitz.Rect(0, 0, orig_w, below_y)
                bot_clip = fitz.Rect(0, below_y, orig_w, orig_h)
                np.show_pdf_page(top_clip, snap, 0, clip=top_clip)
                if bot_clip.height > 1:
                    dest_bot = fitz.Rect(0, below_y + delta_y, orig_w, orig_h + delta_y)
                    np.show_pdf_page(dest_bot, snap, 0, clip=bot_clip)

                # Fill the newly opened gap with sampled background color
                gap_rect = fitz.Rect(0, below_y, orig_w, below_y + delta_y)
                np.draw_rect(gap_rect, color=None, fill=bg, width=0, overlay=True)

                # Replace page in document
                pdf.delete_page(page_index)
                pdf.insert_pdf(rebuilt, start_at=page_index)
                page = pdf[page_index]
                rebuilt.close()
                snap.close()

        # Step 3: Typeset the edited text with exact word spacing, alignment, and font
        used_h = _typeset_lines(page, target_rect, font, lines, fs, color, lh, ws, align)

        try:
            pdf.subset_fonts()
        except Exception:  # noqa: BLE001
            pass

        meta = {
            "fontSize": round(fs, 2),
            "lineHeight": round(lh, 2),
            "wordSpacing": round(ws, 2),
            "lines": len(lines),
            "usedHeight": round(used_h, 2),
            "deltaY": delta_y,
            "reflowed": reflowed,
        }
        return pdf.tobytes(garbage=4, deflate=True), meta
    finally:
        pdf.close()


# --------------------------------------------------------------------------- #
# word-level inspection & automatic reflow editing
# --------------------------------------------------------------------------- #
def _span_for_rect(pdict: dict, rect: fitz.Rect) -> dict[str, Any] | None:
    best_area = 0.0
    best_span = None
    for block in pdict.get("blocks", []):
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
                        best_span = span
    return best_span


_ZERO_WIDTH_RE = re.compile(r"[\u200b\u200c\u200d\ufeff\u00ad]")
_DIACRITIC_ONLY_RE = re.compile(r"^[\u0300-\u036f´`ˆ¨¸~^]+$")
_FRENCH_ELISION_RE = re.compile(r"^(?:[cdjlmnst]|qu|jusqu|lorsqu|puisqu|presqu|quelqu)['’]$", re.IGNORECASE)


def _normalize_word_text(text: str) -> str:
    """Normalize decomposed Unicode (e.g. French NFD e+acute -> é) and strip invisible PDF artifacts."""
    cleaned = _ZERO_WIDTH_RE.sub("", str(text or ""))
    cleaned = cleaned.replace("\u00a0", " ").replace("\u202f", " ").strip()
    return unicodedata.normalize("NFC", cleaned)


def _merge_fragmented_line_words(words: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """Merge split French accents, kerning micro-fragments, and split elisions on the same visual line."""
    if len(words) <= 1:
        return words

    # Group into visual lines by vertical overlap / baseline proximity
    lines: list[list[dict[str, Any]]] = []
    for w in sorted(words, key=lambda x: (round(x["baselineY"] / 3.0), x["rect"][0])):
        placed = False
        for ln in lines:
            ref = ln[0]
            h = max(4.0, min(w["rect"][3] - w["rect"][1], ref["rect"][3] - ref["rect"][1]))
            if abs(w["baselineY"] - ref["baselineY"]) <= max(2.2, h * 0.42):
                ln.append(w)
                placed = True
                break
        if not placed:
            lines.append([w])

    merged_all: list[dict[str, Any]] = []
    for ln in lines:
        ln.sort(key=lambda x: x["rect"][0])
        buf: list[dict[str, Any]] = []
        for cur in ln:
            if not buf:
                buf.append(cur)
                continue
            prev = buf[-1]
            gap = cur["rect"][0] - prev["rect"][2]
            min_fs = max(5.0, min(prev["size"], cur["size"]))
            same_style = prev["font"] == cur["font"] and abs(prev["size"] - cur["size"]) <= 1.5
            is_accent_frag = bool(_DIACRITIC_ONLY_RE.match(prev["text"]) or _DIACRITIC_ONLY_RE.match(cur["text"]))
            is_elision_join = bool(_FRENCH_ELISION_RE.match(prev["text"])) and gap <= min_fs * 0.20
            # Tiny kerning/diacritic gap inside a single word (common in French PDFs from LaTeX/Canva/Word)
            is_micro_gap = same_style and (-min_fs * 0.35 <= gap <= max(0.85, min_fs * 0.13))
            if is_accent_frag and gap <= min_fs * 0.30 or is_elision_join or is_micro_gap:
                prev["text"] = _normalize_word_text(prev["text"] + cur["text"])
                prev["rect"] = [
                    round(min(prev["rect"][0], cur["rect"][0]), 2),
                    round(min(prev["rect"][1], cur["rect"][1]), 2),
                    round(max(prev["rect"][2], cur["rect"][2]), 2),
                    round(max(prev["rect"][3], cur["rect"][3]), 2),
                ]
            else:
                buf.append(cur)
        merged_all.extend(buf)
    return merged_all


def extract_page_words(pdf: fitz.Document, page_index: int) -> list[dict[str, Any]]:
    """Detect every word on the page with NFC Unicode normalization, accent/kerning merging, and span recovery."""
    page = pdf[page_index]
    text_flags = (
        getattr(fitz, "TEXT_PRESERVE_LIGATURES", 1)
        | getattr(fitz, "TEXT_PRESERVE_WHITESPACE", 2)
        | getattr(fitz, "TEXT_DEHYPHENATE", 16)
        | getattr(fitz, "TEXT_MEDIABOX_CLIP", 32)
        | getattr(fitz, "TEXT_CLIP", 64)
    )
    pdict = page.get_text("dict", flags=text_flags)
    pix = page.get_pixmap(matrix=fitz.Matrix(1, 1), alpha=False, colorspace=fitz.csRGB)
    raw_words = page.get_text("words", flags=text_flags)  # (x0, y0, x1, y1, word, block_no, line_no, word_no)

    out: list[dict[str, Any]] = []
    covered_rects: list[fitz.Rect] = []
    for idx, w in enumerate(raw_words):
        x0, y0, x1, y1, word_text, bno, lno, wno = w[0], w[1], w[2], w[3], w[4], int(w[5]), int(w[6]), int(w[7])
        norm = _normalize_word_text(word_text)
        if not norm:
            continue
        r = fitz.Rect(x0, y0, x1, y1)
        covered_rects.append(r)
        span = _span_for_rect(pdict, r) or {}
        raw_font = str(span.get("font", "Helvetica"))
        flags = int(span.get("flags", 0))
        fam, bold, italic = classify_font(raw_font, flags)
        size = round(float(span.get("size", max(6.0, (y1 - y0) * 0.85))), 2)
        color_hex = int_color_to_hex(span.get("color"))
        bg_hex = _sample_bg_hex(pix, r, page.rect)
        origin = span.get("origin")
        baseline_y = round(float(origin[1]), 2) if origin and len(origin) >= 2 else round(y1 - size * 0.2, 2)

        out.append({
            "id": f"w{page_index}_{idx}",
            "page": page_index,
            "blockNo": bno,
            "lineNo": lno,
            "wordNo": wno,
            "text": norm,
            "rect": [round(x0, 2), round(y0, 2), round(x1, 2), round(y1, 2)],
            "baselineY": baseline_y,
            "rawFont": clean_pdf_font_name(raw_font),
            "font": fam,
            "bold": bold,
            "italic": italic,
            "size": size,
            "color": color_hex,
            "bg": bg_hex,
        })

    # Recovery pass: catch any visible text spans missed by get_text("words") (e.g., tight/clipped/special French glyphs)
    next_bno = max((w["blockNo"] for w in out), default=-1) + 1
    for b_idx, block in enumerate(pdict.get("blocks", [])):
        if block.get("type") != 0:
            continue
        for l_idx, line in enumerate(block.get("lines", [])):
            for span in line.get("spans", []):
                stxt = _normalize_word_text(span.get("text", ""))
                if not stxt:
                    continue
                sr = fitz.Rect(span["bbox"])
                if sr.is_empty or sr.width < 1.0 or sr.height < 1.0:
                    continue
                # Check if at least 40% of this span is already covered by detected words
                span_area = max(1.0, sr.width * sr.height)
                overlap = 0.0
                for cr in covered_rects:
                    inter = sr & cr
                    if not inter.is_empty:
                        overlap += inter.width * inter.height
                if overlap / span_area >= 0.35:
                    continue

                raw_font = str(span.get("font", "Helvetica"))
                flags = int(span.get("flags", 0))
                fam, bold, italic = classify_font(raw_font, flags)
                size = round(float(span.get("size", max(6.0, sr.height * 0.85))), 2)
                color_hex = int_color_to_hex(span.get("color"))
                bg_hex = _sample_bg_hex(pix, sr, page.rect)
                origin = span.get("origin")
                baseline_y = round(float(origin[1]), 2) if origin and len(origin) >= 2 else round(sr.y1 - size * 0.2, 2)

                parts = [p for p in stxt.split(" ") if p]
                total_chars = max(1, sum(len(p) for p in parts) + max(0, len(parts) - 1))
                cursor_x = sr.x0
                for p_i, part in enumerate(parts):
                    pw = sr.width * (len(part) / total_chars)
                    pr = fitz.Rect(cursor_x, sr.y0, min(sr.x1, cursor_x + max(2.0, pw)), sr.y1)
                    cursor_x = pr.x1 + sr.width * (1.0 / total_chars)
                    covered_rects.append(pr)
                    out.append({
                        "id": f"w{page_index}_r{b_idx}_{l_idx}_{p_i}",
                        "page": page_index,
                        "blockNo": next_bno + b_idx,
                        "lineNo": l_idx,
                        "wordNo": p_i,
                        "text": part,
                        "rect": [round(pr.x0, 2), round(pr.y0, 2), round(pr.x1, 2), round(pr.y1, 2)],
                        "baselineY": baseline_y,
                        "rawFont": clean_pdf_font_name(raw_font),
                        "font": fam,
                        "bold": bold,
                        "italic": italic,
                        "size": size,
                        "color": color_hex,
                        "bg": bg_hex,
                    })

    # Merge any split French accents / micro-kerning fragments on the same visual line
    out = _merge_fragmented_line_words(out)

    # Re-assign clean sequential IDs and wordNos per (blockNo, lineNo) so edit_word_in_place always matches reliably
    counters: dict[tuple[int, int], int] = {}
    for idx, w in enumerate(out):
        key = (w["blockNo"], w["lineNo"])
        wno = counters.get(key, 0)
        counters[key] = wno + 1
        w["wordNo"] = wno
        w["id"] = f"w{page_index}_{idx}"

    return out


def _reflow_lower_page(pdf: fitz.Document, page_index: int, below_y: float,
                       delta_y: float, bg: tuple[float, float, float]) -> fitz.Page:
    """Shift all page content below `below_y` downward by `delta_y`, expanding page height if needed."""
    page = pdf[page_index]
    snap = fitz.open()
    snap.insert_pdf(pdf, from_page=page_index, to_page=page_index)

    orig_w, orig_h = page.rect.width, page.rect.height
    content_bottom = max((b[3] for b in page.get_text("blocks")), default=orig_h - 36.0)
    new_h = orig_h
    if content_bottom + delta_y > orig_h - 18.0:
        new_h = content_bottom + delta_y + 36.0

    rebuilt = fitz.open()
    np = rebuilt.new_page(width=orig_w, height=new_h)
    top_clip = fitz.Rect(0, 0, orig_w, below_y)
    bot_clip = fitz.Rect(0, below_y, orig_w, orig_h)
    if top_clip.height > 0.5:
        np.show_pdf_page(top_clip, snap, 0, clip=top_clip)
    if bot_clip.height > 1.0:
        dest_bot = fitz.Rect(0, below_y + delta_y, orig_w, orig_h + delta_y)
        np.show_pdf_page(dest_bot, snap, 0, clip=bot_clip)
    np.draw_rect(fitz.Rect(0, below_y, orig_w, below_y + delta_y), color=None, fill=bg, width=0, overlay=True)

    pdf.delete_page(page_index)
    pdf.insert_pdf(rebuilt, start_at=page_index)
    rebuilt.close()
    snap.close()
    return pdf[page_index]


def _safe_word_redact_rect(
    w_rect: list[float],
    *,
    above_y1: float | None = None,
    below_y0: float | None = None,
) -> fitz.Rect:
    """Build a vertically-inset redaction rect that hits ONLY this word's glyphs
    and NEVER touches the descenders of the line above or ascenders of the line below."""
    x0, y0, x1, y1 = w_rect[0], w_rect[1], w_rect[2], w_rect[3]
    h = max(1.0, y1 - y0)
    inset_y = max(1.0, min(h * 0.22, 3.0))
    ry0 = y0 + inset_y
    ry1 = y1 - inset_y
    if above_y1 is not None:
        ry0 = max(ry0, above_y1 + 0.4)
    if below_y0 is not None:
        ry1 = min(ry1, below_y0 - 0.4)
    if ry1 <= ry0 + 0.5:
        mid = (y0 + y1) / 2.0
        ry0, ry1 = mid - 0.5, mid + 0.5
    # Slight horizontal inset so we never clip an adjacent word on the left
    rx0 = x0 + 0.3 if (x1 - x0) > 2.0 else x0
    rx1 = x1 - 0.3 if (x1 - x0) > 2.0 else x1
    return fitz.Rect(rx0, ry0, rx1, ry1)


def _find_containing_table_cell(page: fitz.Page, target_rect: fitz.Rect) -> fitz.Rect | None:
    """Return the bounding rect of the table cell containing target_rect, or None if not in a table."""
    cx = (target_rect.x0 + target_rect.x1) / 2.0
    cy = (target_rect.y0 + target_rect.y1) / 2.0
    try:
        tf = page.find_tables()
        for tbl in getattr(tf, "tables", []) or []:
            for cell in getattr(tbl, "cells", []) or []:
                if not cell:
                    continue
                cr = fitz.Rect(cell)
                if cr.x0 - 1.0 <= cx <= cr.x1 + 1.0 and cr.y0 - 1.0 <= cy <= cr.y1 + 1.0:
                    return cr
    except Exception:  # noqa: BLE001
        pass
    return None


def _split_line_into_runs(words: list[dict[str, Any]], gap_threshold: float) -> list[list[dict[str, Any]]]:
    """Split a sorted line of words into contiguous horizontal runs separated by large column/tab gaps."""
    if not words:
        return []
    runs: list[list[dict[str, Any]]] = [[words[0]]]
    for w in words[1:]:
        prev = runs[-1][-1]
        if (w["rect"][0] - prev["rect"][2]) > gap_threshold:
            runs.append([w])
        else:
            runs[-1].append(w)
    return runs


def edit_word_in_place(
    pdf_bytes: bytes,
    *,
    page_index: int,
    block_no: int,
    line_no: int,
    word_no: int,
    new_text: str,
    raw_font: str | None = None,
    font_family: str | None = None,
    bold: bool | None = None,
    italic: bool | None = None,
    size: float | None = None,
    color_hex: str | None = None,
    word_spacing: float = 0.0,
) -> tuple[bytes, dict[str, Any]]:
    """MS Word-style word edit:
    - Never touches lines above or words to the left.
    - Uses vertically-inset per-word redaction so upper/lower lines never vanish.
    - Respects bordered table cells (via find_tables) and borderless column gaps.
    - Shifts following words on the same line by exact delta_w to preserve formatting."""
    pdf = fitz.open(stream=pdf_bytes, filetype="pdf")
    try:
        if page_index < 0 or page_index >= pdf.page_count:
            raise IndexError("Page index out of range")

        all_words = extract_page_words(pdf, page_index)
        target = next(
            (w for w in all_words if w["blockNo"] == block_no and w["lineNo"] == line_no and w["wordNo"] == word_no),
            None,
        )
        if target is None:
            raise ValueError("Target word not found on page")

        page = pdf[page_index]
        target_rect = fitz.Rect(target["rect"])
        table_cell = _find_containing_table_cell(page, target_rect)

        # Scope working words: if inside a table cell, strictly stay inside that cell!
        if table_cell is not None:
            scope_words = [
                w for w in all_words
                if table_cell.x0 - 1.0 <= (w["rect"][0] + w["rect"][2]) / 2.0 <= table_cell.x1 + 1.0
                and table_cell.y0 - 1.0 <= (w["rect"][1] + w["rect"][3]) / 2.0 <= table_cell.y1 + 1.0
            ]
        else:
            scope_words = [w for w in all_words if w["blockNo"] == block_no]

        if not scope_words:
            scope_words = [target]

        # Group scope_words into visual lines by baselineY proximity
        avg_size = sum(w["size"] for w in scope_words) / len(scope_words)
        visual_lines: list[list[dict[str, Any]]] = []
        for w in sorted(scope_words, key=lambda x: (round(x["baselineY"] / max(2.0, avg_size * 0.45)), x["rect"][0])):
            if visual_lines and abs(w["baselineY"] - visual_lines[-1][0]["baselineY"]) <= max(2.5, avg_size * 0.45):
                visual_lines[-1].append(w)
            else:
                visual_lines.append([w])
        for vl in visual_lines:
            vl.sort(key=lambda x: x["rect"][0])

        # Find which visual line contains `target`
        t_line_idx = next(
            (li for li, vl in enumerate(visual_lines) if any(w["id"] == target["id"] for w in vl)),
            0,
        )
        full_cur_line = visual_lines[t_line_idx]

        # Split current line into contiguous runs to protect borderless table columns!
        col_gap_threshold = max(avg_size * 1.85, 18.0)
        runs = _split_line_into_runs(full_cur_line, col_gap_threshold)
        run_idx = next(
            (ri for ri, run in enumerate(runs) if any(w["id"] == target["id"] for w in run)),
            0,
        )
        cur_line_words = runs[run_idx]
        pos_in_line = next(i for i, w in enumerate(cur_line_words) if w["id"] == target["id"])

        # Neighboring line vertical bounds (for safe redaction clamping!)
        above_y1 = max((w["rect"][3] for w in visual_lines[t_line_idx - 1]), default=None) if t_line_idx > 0 else None
        below_y0 = min((w["rect"][1] for w in visual_lines[t_line_idx + 1]), default=None) if t_line_idx + 1 < len(visual_lines) else None

        # Determine horizontal column bounds
        run_x0 = cur_line_words[0]["rect"][0]
        run_x1 = cur_line_words[-1]["rect"][2]
        is_borderless_col = len(runs) > 1
        bx0 = (
            max(table_cell.x0 + 2.0, min(w["rect"][0] for w in scope_words))
            if table_cell is not None
            else (run_x0 if is_borderless_col else min(w["rect"][0] for w in scope_words))
        )
        by0 = min(w["rect"][1] for w in scope_words)
        bx1 = max(w["rect"][2] for w in scope_words)
        by1 = max(w["rect"][3] for w in scope_words)
        block_rect = fitz.Rect(bx0, by0, bx1, by1)
        is_multiline = len(visual_lines) > 1

        # Line spacing from actual baselines
        line_baselines = [vl[0]["baselineY"] for vl in visual_lines]
        line_step = avg_size * 1.25
        if len(line_baselines) >= 2:
            gaps = [line_baselines[i + 1] - line_baselines[i] for i in range(len(line_baselines) - 1) if line_baselines[i + 1] > line_baselines[i]]
            if gaps:
                line_step = max(avg_size * 1.05, sum(gaps) / len(gaps))

        # Estimate natural word space from the current run
        def _measure_gaps(wlist: list[dict[str, Any]]) -> list[float]:
            return [
                wlist[i + 1]["rect"][0] - wlist[i]["rect"][2]
                for i in range(len(wlist) - 1)
                if 0.5 <= (wlist[i + 1]["rect"][0] - wlist[i]["rect"][2]) <= avg_size * 1.2
            ]

        space_gaps = _measure_gaps(cur_line_words)
        if not space_gaps:
            for vl in visual_lines:
                space_gaps.extend(_measure_gaps(vl))
        natural_gap = (sum(space_gaps) / len(space_gaps)) if space_gaps else (avg_size * 0.28)
        word_gap = max(1.0, natural_gap + float(word_spacing))

        # Safe right margin
        if table_cell is not None:
            wrap_right = table_cell.x1 - 3.0
        elif run_idx + 1 < len(runs):
            # Stop strictly before the next column on the same line!
            wrap_right = runs[run_idx + 1][0]["rect"][0] - 6.0
        else:
            right_limit = page.rect.width - 36.0
            for other in page.get_text("blocks"):
                ox0, oy0, ox1, oy1 = other[0], other[1], other[2], other[3]
                if ox0 >= bx1 - 2.0 and oy1 >= by0 and oy0 <= by1 + line_step:
                    right_limit = min(right_limit, ox0 - 8.0)
            wrap_right = min(right_limit, max(bx1 + 4.0, bx0 + 80.0)) if is_multiline else right_limit

        edited_style = {
            "rawFont": raw_font if raw_font is not None else target["rawFont"],
            "font": font_family if font_family is not None else target["font"],
            "bold": bold if bold is not None else target["bold"],
            "italic": italic if italic is not None else target["italic"],
            "size": float(size) if size is not None else target["size"],
            "color": color_hex if color_hex is not None else target["color"],
        }

        def make_token(txt: str, style: dict[str, Any], orig_x0: float | None = None) -> dict[str, Any]:
            fobj = resolve_fitz_font(
                txt,
                raw_font=style["rawFont"],
                family=style["font"],
                bold=style["bold"],
                italic=style["italic"],
            )
            return {
                "text": txt,
                "size": style["size"],
                "color": style["color"],
                "_font": fobj,
                "_w": fobj.text_length(txt, style["size"]),
                "_orig_x0": orig_x0,
            }

        def word_to_token(w: dict[str, Any]) -> dict[str, Any]:
            return make_token(w["text"], w, orig_x0=w["rect"][0])

        replacement_parts = re.split(r"\s+", new_text.strip()) if new_text.strip() else []
        replacement_tokens = [make_token(part, edited_style) for part in replacement_parts]
        right_same_line = [word_to_token(w) for w in cur_line_words[pos_in_line + 1:]]
        same_line_tail = replacement_tokens + right_same_line

        start_x = target["rect"][0]
        base_y = target["baselineY"]
        orig_word_w = target["rect"][2] - target["rect"][0]
        new_word_w = (
            sum(t["_w"] for t in replacement_tokens) + max(0, len(replacement_tokens) - 1) * word_gap
            if replacement_tokens else -word_gap
        )
        delta_w = new_word_w - orig_word_w

        # Projected right edge using exact delta_w (prevents false wrapping from tiny font metric differences!)
        if right_same_line:
            projected_end_x = cur_line_words[-1]["rect"][2] + delta_w
        else:
            projected_end_x = start_x + max(0.0, new_word_w)

        fits_same_line = projected_end_x <= (wrap_right + 2.0)

        # Affected words on the current line (ONLY target + words to its right in the SAME run)
        affected_cur_words = cur_line_words[pos_in_line:]

        if fits_same_line:
            # --- FAST PATH: redact ONLY each affected word individually with vertical inset ---
            for w in affected_cur_words:
                page.add_redact_annot(_safe_word_redact_rect(w["rect"], above_y1=above_y1, below_y0=below_y0), fill=None)
            page.apply_redactions(
                images=fitz.PDF_REDACT_IMAGE_NONE,
                graphics=getattr(fitz, "PDF_REDACT_LINE_ART_NONE", 0),
            )

            # Draw replacement word(s) at exact start_x
            x = start_x
            for ti, tok in enumerate(replacement_tokens):
                tw = fitz.TextWriter(page.rect, color=rgb(tok["color"], (0.07, 0.07, 0.09)))
                tw.append((x, base_y), tok["text"], font=tok["_font"], fontsize=tok["size"])
                tw.write_text(page, overlay=True)
                x += tok["_w"] + (word_gap if ti < len(replacement_tokens) - 1 else 0.0)

            # Shift remaining words on this run by exact delta_w (preserving original spacing!)
            min_next_x = (x + word_gap) if replacement_tokens else start_x
            for ti, tok in enumerate(right_same_line):
                shifted_x = max(min_next_x, (tok["_orig_x0"] or min_next_x) + delta_w)
                tw = fitz.TextWriter(page.rect, color=rgb(tok["color"], (0.07, 0.07, 0.09)))
                tw.append((shifted_x, base_y), tok["text"], font=tok["_font"], fontsize=tok["size"])
                tw.write_text(page, overlay=True)
                min_next_x = shifted_x + tok["_w"] + word_gap

            try:
                pdf.subset_fonts()
            except Exception:  # noqa: BLE001
                pass

            return pdf.tobytes(garbage=4, deflate=True), {
                "lines": len(visual_lines),
                "origLines": len(visual_lines),
                "wrapped": False,
                "deltaY": 0.0,
                "reflowedPage": False,
                "inTable": table_cell is not None,
            }

        # --- OVERFLOW PATH: wrap from target onward inside cell/column ---
        # If this is a borderless multi-column line, only wrap within THIS column's cell (don't swallow other columns!)
        if is_borderless_col and table_cell is None:
            following_words: list[dict[str, Any]] = []
            orig_tail_lines = 1
        else:
            following_lines = visual_lines[t_line_idx + 1:]
            following_words = [w for vl in following_lines for w in vl]
            orig_tail_lines = 1 + len(following_lines)

        all_flow_tokens = same_line_tail + [word_to_token(w) for w in following_words]

        def _wrap_tokens(scale: float = 1.0) -> list[tuple[float, list[dict[str, Any]]]]:
            lines_out: list[tuple[float, list[dict[str, Any]]]] = []
            c_start = start_x
            c_toks: list[dict[str, Any]] = []
            c_x = start_x
            gap_s = max(1.0, word_gap * scale)
            for tok in all_flow_tokens:
                tw_s = tok["_w"] * scale
                nxt_x = (c_x + tw_s) if not c_toks else (c_x + gap_s + tw_s)
                if c_toks and nxt_x > wrap_right:
                    lines_out.append((c_start, c_toks))
                    c_start = bx0
                    c_toks = [tok]
                    c_x = bx0 + tw_s
                else:
                    c_toks.append(tok)
                    c_x = nxt_x
            if c_toks:
                lines_out.append((c_start, c_toks))
            return lines_out

        font_scale = 1.0
        wrapped_lines = _wrap_tokens(font_scale)

        # Inside a table cell, gently auto-fit scale so text stays strictly inside cell_rect (preserving table grid!)
        if table_cell is not None:
            avail_h = max(avg_size, (table_cell.y1 - 2.0) - (base_y - avg_size * 0.8))
            while len(wrapped_lines) * (line_step * font_scale) > avail_h and font_scale > 0.55:
                font_scale *= 0.9
                wrapped_lines = _wrap_tokens(font_scale)

        eff_step = line_step * font_scale
        extra_lines = max(0, len(wrapped_lines) - orig_tail_lines)
        new_bottom = base_y + (len(wrapped_lines) - 1) * eff_step + avg_size * font_scale * 0.35
        delta_y = round(max(0.0, new_bottom - block_rect.y1), 2)
        reflowed_page = False

        # Step 1: Vertically-inset per-word redaction for affected words ONLY (never touches upper line!)
        for w in affected_cur_words:
            page.add_redact_annot(_safe_word_redact_rect(w["rect"], above_y1=above_y1), fill=None)
        for w in following_words:
            page.add_redact_annot(_safe_word_redact_rect(w["rect"]), fill=None)
        page.apply_redactions(
            images=fitz.PDF_REDACT_IMAGE_NONE,
            graphics=getattr(fitz, "PDF_REDACT_LINE_ART_NONE", 0),
        )

        # Step 2: Shift lower page content down ONLY if NOT inside a table and genuinely colliding
        if table_cell is None and not is_borderless_col and delta_y > 2.5:
            below_y = block_rect.y1 + 1.0
            has_below = any(
                b[1] >= block_rect.y1 - 2.0 and b[1] < new_bottom + 6.0
                for b in page.get_text("blocks")
            )
            if has_below and below_y < page.rect.height - 8.0:
                reflowed_page = True
                page = _reflow_lower_page(pdf, page_index, below_y, delta_y, rgb(target["bg"], (1, 1, 1)))

        # Step 3: Draw wrapped lines from `t_line_idx` onward on exact baselines
        gap_eff = max(1.0, word_gap * font_scale)
        for li, (lx0, line_tokens) in enumerate(wrapped_lines):
            x = lx0
            y = base_y + li * eff_step
            for ti, tok in enumerate(line_tokens):
                fs = tok["size"] * font_scale
                tw = fitz.TextWriter(page.rect, color=rgb(tok["color"], (0.07, 0.07, 0.09)))
                tw.append((x, y), tok["text"], font=tok["_font"], fontsize=fs)
                tw.write_text(page, overlay=True)
                x += (tok["_w"] * font_scale) + (gap_eff if ti < len(line_tokens) - 1 else 0.0)

        try:
            pdf.subset_fonts()
        except Exception:  # noqa: BLE001
            pass

        meta = {
            "lines": t_line_idx + len(wrapped_lines),
            "origLines": len(visual_lines),
            "wrapped": extra_lines > 0 or len(wrapped_lines) > 1,
            "deltaY": delta_y,
            "reflowedPage": reflowed_page,
            "inTable": table_cell is not None,
        }
        return pdf.tobytes(garbage=4, deflate=True), meta
    finally:
        pdf.close()


def replace_matches_in_place(
    pdf_bytes: bytes,
    matches: list[dict[str, Any]],
    replacement: str,
    *,
    font_family: str | None = None,
    bold: bool | None = None,
    italic: bool | None = None,
    size: float | None = None,
    color_hex: str | None = None,
) -> tuple[bytes, dict[str, Any]]:
    """Replace one or more search matches using the true in-place word/paragraph reflow engine.

    Matches are applied right-to-left, bottom-to-top per page so shifting words on a line
    never invalidates earlier coordinates on that same line.
    """
    current = pdf_bytes
    replaced = 0

    # Sort matches: page ascending, then bottom-to-top, then right-to-left
    ordered = sorted(
        matches,
        key=lambda m: (int(m.get("page", 0)), -float(m["rect"][1]), -float(m["rect"][0])),
    )

    for m in ordered:
        pno = int(m.get("page", 0))
        mrect = rect_of(m["rect"])
        pdf = fitz.open(stream=current, filetype="pdf")
        try:
            if pno < 0 or pno >= pdf.page_count:
                continue
            words = extract_page_words(pdf, pno)
        finally:
            pdf.close()

        # Find all detected words overlapping the search match rectangle
        overlapping: list[dict[str, Any]] = []
        for w in words:
            wr = fitz.Rect(w["rect"])
            inter = wr & mrect
            if not inter.is_empty:
                w_area = max(1.0, wr.width * wr.height)
                if (inter.width * inter.height) / w_area >= 0.25 or inter.width >= min(wr.width, mrect.width) * 0.45:
                    overlapping.append(w)

        if len(overlapping) == 1:
            w = overlapping[0]
            # If the match was a substring inside a word (e.g. searching "fact" inside "facture"), preserve surrounding chars
            match_txt = _normalize_word_text(m.get("text", ""))
            word_txt = w["text"]
            new_word_txt = replacement
            if match_txt and len(match_txt) < len(word_txt):
                idx = word_txt.lower().find(match_txt.lower())
                if idx >= 0:
                    new_word_txt = word_txt[:idx] + replacement + word_txt[idx + len(match_txt):]
            current, _ = edit_word_in_place(
                current,
                page_index=pno,
                block_no=w["blockNo"],
                line_no=w["lineNo"],
                word_no=w["wordNo"],
                new_text=new_word_txt,
                raw_font=None if font_family else w["rawFont"],
                font_family=font_family or w["font"],
                bold=bold if bold is not None else w["bold"],
                italic=italic if italic is not None else w["italic"],
                size=size if size is not None else w["size"],
                color_hex=color_hex or w["color"],
            )
            replaced += 1
        elif len(overlapping) > 1:
            # Multi-word phrase match: check if all words are on the same visual line
            overlapping.sort(key=lambda x: (round(x["baselineY"] / 3.0), x["rect"][0]))
            first = overlapping[0]
            last = overlapping[-1]
            same_line = all(abs(w["baselineY"] - first["baselineY"]) <= max(3.0, first["size"] * 0.5) for w in overlapping)
            if same_line:
                # Delete trailing words right-to-left, then replace the first word with `replacement`
                for extra in reversed(overlapping[1:]):
                    current, _ = edit_word_in_place(
                        current,
                        page_index=pno,
                        block_no=extra["blockNo"],
                        line_no=extra["lineNo"],
                        word_no=extra["wordNo"],
                        new_text="",
                    )
                current, _ = edit_word_in_place(
                    current,
                    page_index=pno,
                    block_no=first["blockNo"],
                    line_no=first["lineNo"],
                    word_no=first["wordNo"],
                    new_text=replacement,
                    raw_font=None if font_family else first["rawFont"],
                    font_family=font_family or first["font"],
                    bold=bold if bold is not None else first["bold"],
                    italic=italic if italic is not None else first["italic"],
                    size=size if size is not None else first["size"],
                    color_hex=color_hex or first["color"],
                )
            else:
                # Multi-line phrase: use true paragraph block editor
                union = [
                    min(w["rect"][0] for w in overlapping),
                    min(w["rect"][1] for w in overlapping),
                    max(w["rect"][2] for w in overlapping),
                    max(w["rect"][3] for w in overlapping),
                ]
                current, _ = edit_text_block(
                    current,
                    page_index=pno,
                    orig_rect_raw=union,
                    target_rect_raw=union,
                    text=replacement,
                    raw_font="" if font_family else first["rawFont"],
                    font_family=font_family or first["font"],
                    bold=bold if bold is not None else first["bold"],
                    italic=italic if italic is not None else first["italic"],
                    size=size if size is not None else first["size"],
                    color_hex=color_hex or first["color"],
                    bg_hex=first["bg"],
                    layout_mode="autofit",
                )
            replaced += 1
        else:
            # Fallback to paragraph block edit at exact match rect
            current, _ = edit_text_block(
                current,
                page_index=pno,
                orig_rect_raw=m["rect"],
                target_rect_raw=m["rect"],
                text=replacement,
                raw_font="" if font_family else str(m.get("rawFont", "")),
                font_family=font_family or str(m.get("font", "helv")),
                bold=bool(bold if bold is not None else m.get("bold", False)),
                italic=bool(italic if italic is not None else m.get("italic", False)),
                size=float(size if size is not None else m.get("size", 11.0)),
                color_hex=color_hex or str(m.get("color", "#111318")),
                bg_hex=str(m.get("bg", "#ffffff")),
                layout_mode="autofit",
            )
            replaced += 1

    return current, {"replaced": replaced}
