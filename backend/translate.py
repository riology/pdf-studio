"""Hybrid PDF translation engine (Free Online + BYOK DeepL/Gemini/OpenAI) with layout-preserving typesetting."""

from __future__ import annotations

import json
import re
import time
import urllib.error
import urllib.parse
import urllib.request
from pathlib import Path
from typing import Any

import pymupdf as fitz

from backend.pdf_ops import rect_of, rgb
from backend.text_edit import (
    _layout_paragraph_lines,
    _typeset_lines,
    extract_editable_blocks,
    resolve_fitz_font,
)

SUPPORTED_LANGUAGES: list[dict[str, str]] = [
    {"code": "auto", "name": "Auto-detect", "nameFr": "Détection auto"},
    {"code": "en", "name": "English", "nameFr": "Anglais"},
    {"code": "fr", "name": "French", "nameFr": "Français"},
    {"code": "es", "name": "Spanish", "nameFr": "Espagnol"},
    {"code": "de", "name": "German", "nameFr": "Allemand"},
    {"code": "it", "name": "Italian", "nameFr": "Italien"},
    {"code": "pt", "name": "Portuguese", "nameFr": "Portugais"},
    {"code": "nl", "name": "Dutch", "nameFr": "Néerlandais"},
    {"code": "ar", "name": "Arabic", "nameFr": "Arabe"},
    {"code": "zh-CN", "name": "Chinese (Simplified)", "nameFr": "Chinois (simplifié)"},
    {"code": "ja", "name": "Japanese", "nameFr": "Japonais"},
    {"code": "ko", "name": "Korean", "nameFr": "Coréen"},
    {"code": "hi", "name": "Hindi", "nameFr": "Hindi"},
    {"code": "ru", "name": "Russian", "nameFr": "Russe"},
    {"code": "tr", "name": "Turkish", "nameFr": "Turc"},
    {"code": "pl", "name": "Polish", "nameFr": "Polonais"},
    {"code": "uk", "name": "Ukrainian", "nameFr": "Ukrainien"},
    {"code": "sv", "name": "Swedish", "nameFr": "Suédois"},
    {"code": "da", "name": "Danish", "nameFr": "Danois"},
    {"code": "fi", "name": "Finnish", "nameFr": "Finnois"},
    {"code": "el", "name": "Greek", "nameFr": "Grec"},
    {"code": "vi", "name": "Vietnamese", "nameFr": "Vietnamien"},
]

ENGINES: list[dict[str, Any]] = [
    {"id": "free", "name": "Free (Built-in)", "nameFr": "Gratuit (intégré)", "requiresKey": False},
    {"id": "deepl", "name": "DeepL (API Key)", "nameFr": "DeepL (Clé API)", "requiresKey": True},
    {"id": "gemini", "name": "Gemini AI (API Key)", "nameFr": "Gemini AI (Clé API)", "requiresKey": True},
    {"id": "openai", "name": "OpenAI (API Key)", "nameFr": "OpenAI (Clé API)", "requiresKey": True},
]

LANG_NAME_BY_CODE = {item["code"]: item["name"] for item in SUPPORTED_LANGUAGES}

# Skip translating strings that are pure numbers, dates, currency amounts, or punctuation
_NON_TRANSLATABLE_RE = re.compile(r"^[\s\d.,:/+\-–—%$€£¥#()\[\]{}•·*_=|@]+$")

_TRANSLATION_CACHE: dict[tuple[str, str, str, str], str] = {}
_CACHE_MAX = 1500


def _cache_get(key: tuple[str, str, str, str]) -> str | None:
    return _TRANSLATION_CACHE.get(key)


def _cache_put(key: tuple[str, str, str, str], value: str) -> None:
    if len(_TRANSLATION_CACHE) >= _CACHE_MAX:
        # Evict oldest 200 entries
        for k in list(_TRANSLATION_CACHE.keys())[:200]:
            _TRANSLATION_CACHE.pop(k, None)
    _TRANSLATION_CACHE[key] = value


class TranslatorKeyStore:
    """Stores optional user-supplied BYOK API keys locally in DATA_DIR/translator_keys.json."""

    def __init__(self, data_dir: Path) -> None:
        self.path = Path(data_dir) / "translator_keys.json"

    def _load(self) -> dict[str, str]:
        if not self.path.exists():
            return {}
        try:
            data = json.loads(self.path.read_text(encoding="utf-8"))
            return data if isinstance(data, dict) else {}
        except Exception:  # noqa: BLE001
            return {}

    def _save(self, data: dict[str, str]) -> None:
        self.path.write_text(json.dumps(data, indent=2), encoding="utf-8")

    def get(self, engine: str) -> str:
        return str(self._load().get(engine, "")).strip()

    def set(self, engine: str, api_key: str) -> None:
        data = self._load()
        cleaned = (api_key or "").strip()
        if cleaned:
            data[engine] = cleaned
        else:
            data.pop(engine, None)
        self._save(data)

    def configured_map(self) -> dict[str, bool]:
        data = self._load()
        return {e["id"]: bool(data.get(e["id"])) for e in ENGINES if e["requiresKey"]}


def _http_json(url: str, *, method: str = "GET", headers: dict[str, str] | None = None,
               body: bytes | None = None, timeout: int = 20) -> Any:
    req = urllib.request.Request(
        url,
        data=body,
        method=method,
        headers={"User-Agent": "PDFStudio/2.2", **(headers or {})},
    )
    try:
        with urllib.request.urlopen(req, timeout=timeout) as resp:
            return json.loads(resp.read().decode("utf-8"))
    except urllib.error.HTTPError as exc:
        detail = ""
        try:
            detail = exc.read().decode("utf-8", errors="ignore")[:220]
        except Exception:  # noqa: BLE001
            pass
        raise RuntimeError(f"Translation provider HTTP {exc.code}: {detail or exc.reason}") from exc
    except Exception as exc:  # noqa: BLE001
        raise RuntimeError(f"Translation request failed: {exc}") from exc


def _translate_free_google(text: str, source: str, target: str) -> str:
    params = urllib.parse.urlencode({
        "client": "gtx",
        "sl": source or "auto",
        "tl": target,
        "dt": "t",
        "q": text,
    })
    url = f"https://translate.googleapis.com/translate_a/single?{params}"
    data = _http_json(url, timeout=15)
    if not isinstance(data, list) or not data or not isinstance(data[0], list):
        raise RuntimeError("Unexpected response from free translator")
    parts = [seg[0] for seg in data[0] if isinstance(seg, list) and seg and seg[0]]
    return "".join(parts).strip() or text


def _translate_free_mymemory(text: str, source: str, target: str) -> str:
    sl = "en" if (not source or source == "auto") else source.split("-")[0]
    tl = target.split("-")[0]
    if sl == tl:
        return text
    params = urllib.parse.urlencode({"q": text[:490], "langpair": f"{sl}|{tl}"})
    url = f"https://api.mymemory.translated.net/get?{params}"
    data = _http_json(url, timeout=15)
    out = str((data.get("responseData") or {}).get("translatedText") or "").strip()
    return out or text


def _translate_deepl(text: str, source: str, target: str, api_key: str) -> str:
    if not api_key:
        raise ValueError("DeepL API key is required")
    host = "https://api-free.deepl.com" if api_key.endswith(":fx") else "https://api.deepl.com"
    tl_map = {"zh-CN": "ZH", "en": "EN-US", "pt": "PT-PT"}
    tl = tl_map.get(target, target.split("-")[0].upper())
    payload: dict[str, Any] = {"text": [text], "target_lang": tl}
    if source and source != "auto":
        payload["source_lang"] = source.split("-")[0].upper()
    data = _http_json(
        f"{host}/v2/translate",
        method="POST",
        headers={"Authorization": f"DeepL-Auth-Key {api_key}", "Content-Type": "application/json"},
        body=json.dumps(payload).encode("utf-8"),
        timeout=25,
    )
    items = data.get("translations") or []
    return str(items[0].get("text", text)).strip() if items else text


GEMINI_MODEL_CANDIDATES = (
    "gemini-3.5-flash-lite",
    "gemini-2.5-flash-lite",
    "gemini-2.5-flash",
    "gemini-flash-latest",
)


def _translate_gemini(text: str, source: str, target: str, api_key: str) -> str:
    if not api_key:
        raise ValueError("Gemini API key is required")
    tgt_name = LANG_NAME_BY_CODE.get(target, target)
    src_clause = f" from {LANG_NAME_BY_CODE.get(source, source)}" if source and source != "auto" else ""
    prompt = (
        f"Translate the following text{src_clause} into {tgt_name}. "
        "Preserve line breaks, numbers, and punctuation. Return ONLY the translated text with no quotes or explanation.\n\n"
        f"{text}"
    )
    body = json.dumps({"contents": [{"parts": [{"text": prompt}]}]}).encode("utf-8")
    last_err: Exception | None = None
    data: Any = None
    for model in GEMINI_MODEL_CANDIDATES:
        url = (
            f"https://generativelanguage.googleapis.com/v1beta/models/{model}:generateContent"
            f"?key={urllib.parse.quote(api_key)}"
        )
        try:
            data = _http_json(url, method="POST", headers={"Content-Type": "application/json"}, body=body, timeout=30)
            break
        except RuntimeError as exc:
            last_err = exc
            if "HTTP 404" in str(exc):
                continue
            raise
    if data is None:
        raise last_err or RuntimeError("Gemini translation failed")
    cands = data.get("candidates") or []
    parts = ((cands[0].get("content") or {}).get("parts") or []) if cands else []
    return str(parts[0].get("text", text)).strip() if parts else text


def _translate_openai(text: str, source: str, target: str, api_key: str) -> str:
    if not api_key:
        raise ValueError("OpenAI API key is required")
    tgt_name = LANG_NAME_BY_CODE.get(target, target)
    src_clause = f" from {LANG_NAME_BY_CODE.get(source, source)}" if source and source != "auto" else ""
    body = json.dumps({
        "model": "gpt-4o-mini",
        "temperature": 0.1,
        "messages": [
            {
                "role": "system",
                "content": f"Translate the user text{src_clause} into {tgt_name}. Preserve line breaks, numbers, and formatting. Output ONLY the translated text.",
            },
            {"role": "user", "content": text},
        ],
    }).encode("utf-8")
    data = _http_json(
        "https://api.openai.com/v1/chat/completions",
        method="POST",
        headers={"Authorization": f"Bearer {api_key}", "Content-Type": "application/json"},
        body=body,
        timeout=30,
    )
    choices = data.get("choices") or []
    return str(((choices[0].get("message") or {}).get("content") or text)).strip() if choices else text


def translate_text(
    text: str,
    *,
    source: str = "auto",
    target: str = "fr",
    engine: str = "free",
    api_key: str = "",
) -> str:
    """Translate a single text block using the chosen engine, with caching and non-text skipping."""
    raw = str(text or "")
    if not raw.strip() or _NON_TRANSLATABLE_RE.match(raw):
        return raw
    if source and source != "auto" and source.lower() == target.lower():
        return raw

    eng = (engine or "free").lower()
    cache_key = (eng, source or "auto", target, raw)
    cached = _cache_get(cache_key)
    if cached is not None:
        return cached

    if eng == "deepl":
        out = _translate_deepl(raw, source, target, api_key)
    elif eng == "gemini":
        out = _translate_gemini(raw, source, target, api_key)
    elif eng == "openai":
        out = _translate_openai(raw, source, target, api_key)
    else:
        try:
            out = _translate_free_google(raw, source, target)
        except Exception:
            out = _translate_free_mymemory(raw, source, target)

    _cache_put(cache_key, out)
    return out


def _fit_and_typeset_block(page: fitz.Page, block: dict[str, Any], translated_text: str) -> None:
    """Typeset `translated_text` neatly inside `block['rect']` with automatic autofit."""
    rect = rect_of(block["rect"])
    if rect.width < 16:
        rect.x1 = min(page.rect.width - 10, rect.x0 + 100.0)

    font = resolve_fitz_font(
        translated_text,
        raw_font=str(block.get("rawFont") or ""),
        family=str(block.get("font") or "helv"),
        bold=bool(block.get("bold", False)),
        italic=bool(block.get("italic", False)),
    )
    fs = max(5.0, min(96.0, float(block.get("size") or 11.0)))
    lh = max(1.05, min(2.2, float(block.get("lineHeight") or 1.24)))
    ws = 0.0
    align = str(block.get("align") or "left")
    color = rgb(str(block.get("color") or "#111318"), (0.07, 0.07, 0.09))

    lines = _layout_paragraph_lines(font, translated_text, fs, rect.width, ws)
    max_h = max(fs * 1.35, rect.height + 3.0)
    needed_h = len(lines) * fs * lh

    # Gently tighten line height, then font size so translated text stays cleanly inside its original box
    if needed_h > max_h:
        trial_lh = max(1.02, max_h / max(1, len(lines)) / fs)
        if len(lines) * fs * trial_lh <= max_h:
            lh = trial_lh
            needed_h = len(lines) * fs * lh
    for _ in range(12):
        if needed_h <= max_h or fs <= 5.5:
            break
        fs *= 0.91
        lines = _layout_paragraph_lines(font, translated_text, fs, rect.width, ws)
        needed_h = len(lines) * fs * lh

    _typeset_lines(page, rect, font, lines, fs, color, lh, ws, align)


def translate_pdf_in_place(
    pdf_bytes: bytes,
    *,
    scope: str = "page",  # "block" | "page" | "document"
    page_index: int = 0,
    block_rect: list[float] | None = None,
    translated_override: str | None = None,
    source: str = "auto",
    target: str = "fr",
    engine: str = "free",
    api_key: str = "",
    translator_fn=None,
) -> tuple[bytes, dict[str, Any]]:
    """Translate a single block, a page, or the full PDF in place while preserving layout & visuals."""
    tx = translator_fn or (lambda s: translate_text(s, source=source, target=target, engine=engine, api_key=api_key))
    pdf = fitz.open(stream=pdf_bytes, filetype="pdf")
    try:
        if scope == "document":
            pages = list(range(pdf.page_count))
        else:
            if page_index < 0 or page_index >= pdf.page_count:
                raise IndexError("Page index out of range")
            pages = [page_index]

        total_blocks = 0
        pages_processed = 0

        for pno in pages:
            blocks = extract_editable_blocks(pdf, pno)
            if not blocks:
                continue

            if scope == "block" and block_rect:
                target_r = rect_of(block_rect)
                best = max(
                    blocks,
                    key=lambda b: (rect_of(b["rect"]) & target_r).get_area(),
                )
                selected = [best]
            else:
                selected = blocks

            # Translate all selected blocks first (so we never redact a page if translation fails!)
            pairs: list[tuple[dict[str, Any], str]] = []
            for idx, blk in enumerate(selected):
                orig_txt = str(blk.get("text") or "").strip()
                if not orig_txt or _NON_TRANSLATABLE_RE.match(orig_txt):
                    continue
                if scope == "block" and translated_override is not None:
                    new_txt = translated_override.strip()
                else:
                    new_txt = tx(orig_txt)
                    # Gentle pacing for free online provider on multi-block pages
                    if engine == "free" and translator_fn is None and idx > 0 and idx % 8 == 0:
                        time.sleep(0.15)
                if new_txt:
                    pairs.append((blk, new_txt))

            if not pairs:
                continue

            page = pdf[pno]
            # Step 1: Destructively redact ONLY the original text in each translated block (preserve images & borders)
            for blk, _ in pairs:
                r = rect_of(blk["rect"])
                inset = min(0.8, r.height * 0.06)
                safe_r = fitz.Rect(r.x0, r.y0 + inset, r.x1, r.y1 - inset) if r.height > 4 else r
                page.add_redact_annot(safe_r, fill=None)
            page.apply_redactions(
                images=fitz.PDF_REDACT_IMAGE_NONE,
                graphics=getattr(fitz, "PDF_REDACT_LINE_ART_NONE", 0),
            )

            # Step 2: Typeset translated blocks neatly into their original rectangles
            for blk, new_txt in pairs:
                _fit_and_typeset_block(page, blk, new_txt)
                total_blocks += 1

            pages_processed += 1

        try:
            pdf.subset_fonts()
        except Exception:  # noqa: BLE001
            pass

        return pdf.tobytes(garbage=4, deflate=True), {
            "translatedBlocks": total_blocks,
            "pagesProcessed": pages_processed,
            "target": target,
            "engine": engine,
        }
    finally:
        pdf.close()
