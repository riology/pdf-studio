"""Tests for French/Unicode word detection, French TrueType fonts, and in-place Find & Replace."""

from __future__ import annotations

import pymupdf as fitz
from fastapi.testclient import TestClient

from backend.main import app
from backend.pdf_ops import find_text
from backend.text_edit import (
    edit_word_in_place,
    extract_page_words,
    replace_matches_in_place,
    resolve_fitz_font,
)


def _make_french_pdf() -> bytes:
    doc = fitz.open()
    page = doc.new_page(width=595, height=842)
    font = resolve_fitz_font("école français œuvre", family="palatino", bold=False, italic=False)
    tw = fitz.TextWriter(page.rect, color=(0.07, 0.07, 0.09))
    tw.append((72, 100), "L'école française présente une œuvre d'art à été.", font=font, fontsize=12)
    tw.append((72, 130), "Facture numéro 42 : école primaire et école secondaire.", font=font, fontsize=12)
    tw.write_text(page)
    data = doc.tobytes()
    doc.close()
    return data


def test_french_fonts_resolve_to_truetype_not_cjk():
    sample = "Éléphant français à l'école : œuvre, cœur, naïve, où, ça, 15 €"
    for fam in ("helv", "calibri", "palatino", "constantia", "candara", "corbel", "franklin", "segoepr", "times"):
        fobj = resolve_fitz_font(sample, family=fam, bold=True, italic=False)
        assert fobj.name != "china-ss"
        assert fobj.has_glyph(ord("é"))
        assert fobj.has_glyph(ord("ç"))
        assert fobj.has_glyph(ord("œ"))


def test_french_word_detection_and_in_place_edit():
    raw = _make_french_pdf()
    pdf = fitz.open(stream=raw, filetype="pdf")
    try:
        words = extract_page_words(pdf, 0)
    finally:
        pdf.close()

    texts = [w["text"] for w in words]
    assert any("école" in t for t in texts)
    assert any("française" in t for t in texts)
    assert any("œuvre" in t for t in texts)

    target = next(w for w in words if w["text"] == "française")
    updated, _ = edit_word_in_place(
        raw,
        page_index=0,
        block_no=target["blockNo"],
        line_no=target["lineNo"],
        word_no=target["wordNo"],
        new_text="européenne",
        font_family="palatino",
        bold=True,
    )
    pdf2 = fitz.open(stream=updated, filetype="pdf")
    try:
        full_text = pdf2[0].get_text("text")
    finally:
        pdf2.close()
    assert "européenne" in full_text
    assert "française" not in full_text
    assert "œuvre" in full_text


def test_accent_insensitive_french_find_and_replace_all():
    raw = _make_french_pdf()
    pdf = fitz.open(stream=raw, filetype="pdf")
    try:
        # Searching without accent ("ecole") should find all 3 "école" occurrences (including "L'école")
        hits = find_text(pdf, "ecole", ignore_accents=True)
        assert len(hits) == 3
        assert all("font" in h and "bold" in h and "size" in h for h in hits)

        # Phrase search without accents
        phrase_hits = find_text(pdf, "ecole primaire", ignore_accents=True)
        assert len(phrase_hits) == 1
    finally:
        pdf.close()

    # Replace the two standalone "école" matches on line 2 using the real in-place engine
    line2_hits = [h for h in hits if h["text"] == "école"]
    assert len(line2_hits) == 2
    replaced_bytes, meta = replace_matches_in_place(raw, line2_hits, "académie", font_family="constantia")
    assert meta["replaced"] == 2

    pdf2 = fitz.open(stream=replaced_bytes, filetype="pdf")
    try:
        text2 = pdf2[0].get_text("text")
    finally:
        pdf2.close()
    assert text2.count("académie") == 2
    assert "primaire" in text2
    assert "secondaire" in text2


def test_replace_text_api_endpoint():
    client = TestClient(app)
    raw = _make_french_pdf()
    up = client.post("/api/docs", files={"files": ("french.pdf", raw, "application/pdf")})
    assert up.status_code == 200
    doc_id = up.json()["id"]

    found = client.post(f"/api/docs/{doc_id}/find", json={"query": "oeuvre", "ignoreAccents": True})
    assert found.status_code == 200
    hits = found.json()["hits"]
    assert len(hits) == 1

    rep = client.post(
        f"/api/docs/{doc_id}/replace-text",
        json={"matches": hits, "replacement": "création", "font": "candara", "bold": True},
    )
    assert rep.status_code == 200
    assert rep.json()["result"]["replaced"] == 1

    # Verify the replacement is now searchable and old text is gone
    check_new = client.post(f"/api/docs/{doc_id}/find", json={"query": "creation", "ignoreAccents": True})
    assert len(check_new.json()["hits"]) == 1
    check_old = client.post(f"/api/docs/{doc_id}/find", json={"query": "oeuvre", "ignoreAccents": True})
    assert len(check_old.json()["hits"]) == 0
