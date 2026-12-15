"""Tests for hybrid PDF translation engine, key storage, and layout-preserving PDF translation."""

from __future__ import annotations

from pathlib import Path

import pymupdf as fitz
from fastapi.testclient import TestClient

from backend.main import app
from backend.translate import TranslatorKeyStore, translate_pdf_in_place, translate_text


def _make_sample_pdf() -> bytes:
    doc = fitz.open()
    p1 = doc.new_page(width=595, height=842)
    p1.insert_text((72, 100), "Welcome to PDF Studio", fontsize=14, fontname="helv")
    p1.insert_text((72, 140), "2026-12-15", fontsize=11, fontname="helv")
    p2 = doc.new_page(width=595, height=842)
    p2.insert_text((72, 100), "Thank you for your business", fontsize=12, fontname="helv")
    data = doc.tobytes()
    doc.close()
    return data


def test_key_store_saves_and_clears(tmp_path: Path):
    ks = TranslatorKeyStore(tmp_path)
    assert ks.configured_map() == {"deepl": False, "gemini": False, "openai": False}
    ks.set("deepl", "abc-123:fx")
    assert ks.get("deepl") == "abc-123:fx"
    assert ks.configured_map()["deepl"] is True
    ks.set("deepl", "")
    assert ks.configured_map()["deepl"] is False


def test_skips_pure_numbers_and_same_language():
    assert translate_text("123.45 €", source="en", target="fr") == "123.45 €"
    assert translate_text("Hello", source="en", target="en") == "Hello"


def test_translate_pdf_in_place_page_and_document():
    raw = _make_sample_pdf()
    mapping = {
        "Welcome to PDF Studio": "Bienvenue dans PDF Studio",
        "Thank you for your business": "Merci pour votre confiance",
    }
    fake_tx = lambda s: mapping.get(s.strip(), f"[FR] {s}")

    # Page 0 only: translates text block, preserves date "2026-12-15" untouched, leaves page 2 untouched
    out_page, meta_p = translate_pdf_in_place(raw, scope="page", page_index=0, target="fr", translator_fn=fake_tx)
    assert meta_p["pagesProcessed"] == 1
    assert meta_p["translatedBlocks"] == 1
    pdf1 = fitz.open(stream=out_page, filetype="pdf")
    try:
        t0 = pdf1[0].get_text("text")
        t1 = pdf1[1].get_text("text")
    finally:
        pdf1.close()
    assert "Bienvenue dans PDF Studio" in t0
    assert "2026-12-15" in t0
    assert "Thank you for your business" in t1

    # Full document: translates both pages
    out_doc, meta_d = translate_pdf_in_place(raw, scope="document", target="fr", translator_fn=fake_tx)
    assert meta_d["pagesProcessed"] == 2
    assert meta_d["translatedBlocks"] == 2
    pdf2 = fitz.open(stream=out_doc, filetype="pdf")
    try:
        assert "Bienvenue dans PDF Studio" in pdf2[0].get_text("text")
        assert "Merci pour votre confiance" in pdf2[1].get_text("text")
    finally:
        pdf2.close()


def test_translate_api_config_and_block_override():
    client = TestClient(app)
    cfg = client.get("/api/translate/config")
    assert cfg.status_code == 200
    body = cfg.json()
    assert any(l["code"] == "fr" for l in body["languages"])
    assert any(e["id"] == "free" for e in body["engines"])
    assert any(e["id"] == "deepl" for e in body["engines"])

    raw = _make_sample_pdf()
    doc_id = client.post("/api/docs", files={"files": ("doc.pdf", raw, "application/pdf")}).json()["id"]
    blocks = client.get(f"/api/docs/{doc_id}/pages/0/blocks").json()["blocks"]
    welcome_blk = next(b for b in blocks if "Welcome" in b["text"])

    res = client.post(
        f"/api/docs/{doc_id}/translate",
        json={
            "scope": "block",
            "page": 0,
            "blockRect": welcome_blk["rect"],
            "translatedText": "Bienvenue sur PDF Studio",
            "target": "fr",
        },
    )
    assert res.status_code == 200
    assert res.json()["result"]["translatedBlocks"] == 1

    # Verify translated text is in PDF and Undo restores the original
    blocks_after = client.get(f"/api/docs/{doc_id}/pages/0/blocks").json()["blocks"]
    assert any("Bienvenue" in b["text"] for b in blocks_after)
    undo_res = client.post(f"/api/docs/{doc_id}/undo")
    assert undo_res.status_code == 200
    blocks_undone = client.get(f"/api/docs/{doc_id}/pages/0/blocks").json()["blocks"]
    assert any("Welcome" in b["text"] for b in blocks_undone)
