"""Feature tests for PDF Studio v2 capabilities."""

from __future__ import annotations

import io
import zipfile

import pymupdf as fitz
from fastapi.testclient import TestClient

from backend.main import DATA_DIR, app
from backend.store import DocStore

client = TestClient(app)


def make_pdf(pages: int = 3, with_toc: bool = False) -> bytes:
    doc = fitz.open()
    for i in range(pages):
        page = doc.new_page(width=595, height=842)
        page.insert_text((60, 90), f"Chapter {i + 1} Overview", fontsize=18, fontname="hebo")
        page.insert_text((60, 130), "The quick brown fox jumps over ZX-9911.", fontsize=11)
    if with_toc:
        doc.set_toc([[1, "Chapter 1", 1], [1, "Chapter 2", 2]])
    data = doc.tobytes()
    doc.close()
    return data


def make_png() -> bytes:
    doc = fitz.open()
    page = doc.new_page(width=200, height=120)
    page.draw_rect(fitz.Rect(10, 10, 190, 110), color=(0, 0, 1), fill=(0.9, 0.95, 1))
    png = page.get_pixmap().tobytes("png")
    doc.close()
    return png


def upload(pdf: bytes, name: str = "test.pdf", content_type: str = "application/pdf", password: str | None = None):
    data = {"password": password} if password is not None else {}
    return client.post("/api/docs", files=[("files", (name, pdf, content_type))], data=data)


def test_redo_and_undo_cycle():
    info = upload(make_pdf(2)).json()
    doc_id = info["id"]
    assert info["canUndo"] is False and info["canRedo"] is False

    r1 = client.post(f"/api/docs/{doc_id}/pages/blank", json={"index": 1}).json()
    assert len(r1["pages"]) == 3 and r1["canUndo"] is True and r1["canRedo"] is False

    r2 = client.post(f"/api/docs/{doc_id}/undo").json()
    assert len(r2["pages"]) == 2 and r2["canRedo"] is True

    r3 = client.post(f"/api/docs/{doc_id}/redo").json()
    assert len(r3["pages"]) == 3 and r3["canRedo"] is False
    assert client.post(f"/api/docs/{doc_id}/redo").status_code == 400


def test_persistence_list_and_delete():
    info = upload(make_pdf(1), name="persisted.pdf").json()
    doc_id = info["id"]

    # Simulate restart by loading a fresh DocStore over the same DATA_DIR
    reloaded = DocStore(DATA_DIR)
    assert reloaded.get(doc_id) is not None
    assert reloaded.get(doc_id).name == "persisted.pdf"

    listed = client.get("/api/docs").json()["docs"]
    assert any(d["id"] == doc_id for d in listed)

    assert client.delete(f"/api/docs/{doc_id}").status_code == 200
    assert client.get(f"/api/docs/{doc_id}").status_code == 404


def test_upload_image_converts_to_pdf():
    res = upload(make_png(), name="photo.png", content_type="image/png")
    assert res.status_code == 200
    info = res.json()
    assert info["name"] == "photo.pdf"
    assert len(info["pages"]) == 1


def test_encrypted_pdf_protect_and_unlock():
    info = upload(make_pdf(1)).json()
    prot = client.post(
        f"/api/docs/{info['id']}/protect",
        json={"userPassword": "secret", "ownerPassword": "admin", "allowPrint": True, "allowCopy": False},
    )
    assert prot.status_code == 200
    enc_bytes = prot.content

    # Uploading without password -> 422 PASSWORD_REQUIRED
    r_no_pw = upload(enc_bytes, name="locked.pdf")
    assert r_no_pw.status_code == 422
    assert r_no_pw.json()["code"] == "PASSWORD_REQUIRED"

    # Wrong password -> 422 INVALID_PASSWORD
    r_bad_pw = upload(enc_bytes, name="locked.pdf", password="wrong")
    assert r_bad_pw.status_code == 422
    assert r_bad_pw.json()["code"] == "INVALID_PASSWORD"

    # Correct password -> 200 unlocked
    r_ok = upload(enc_bytes, name="locked.pdf", password="secret")
    assert r_ok.status_code == 200
    assert len(r_ok.json()["pages"]) == 1


def test_append_blank_duplicate_and_split():
    info = upload(make_pdf(2)).json()
    doc_id = info["id"]

    # Duplicate page 0 -> 3 pages
    d = client.post(f"/api/docs/{doc_id}/pages/duplicate", json={"index": 0}).json()
    assert len(d["pages"]) == 3

    # Append 2-page PDF -> 5 pages
    ap = client.post(
        f"/api/docs/{doc_id}/append",
        files=[("files", ("extra.pdf", make_pdf(2), "application/pdf"))],
    ).json()
    assert len(ap["pages"]) == 5

    # Split single PDF (pages 1, 4-5 -> 3 pages)
    sp = client.post(f"/api/docs/{doc_id}/split", json={"pages": "1, 4-5", "mode": "single"})
    assert sp.status_code == 200
    pdf = fitz.open(stream=sp.content, filetype="pdf")
    assert pdf.page_count == 3
    pdf.close()

    # Split ZIP (pages 1-2 -> 2 PDFs inside ZIP)
    spz = client.post(f"/api/docs/{doc_id}/split", json={"pages": "1-2", "mode": "zip"})
    assert spz.status_code == 200
    with zipfile.ZipFile(io.BytesIO(spz.content)) as zf:
        assert sorted(zf.namelist()) == ["page-1.pdf", "page-2.pdf"]


def test_crop_and_resize():
    info = upload(make_pdf(2)).json()
    doc_id = info["id"]

    cr = client.post(f"/api/docs/{doc_id}/crop", json={"rect": [50, 50, 450, 650], "pages": [0]}).json()
    assert cr["pages"][0]["width"] == 400.0
    assert cr["pages"][0]["height"] == 600.0
    assert cr["pages"][1]["width"] == 595.0

    rs = client.post(f"/api/docs/{doc_id}/resize", json={"preset": "letter", "pages": "all"}).json()
    assert rs["pages"][0]["width"] == 612.0 and rs["pages"][0]["height"] == 792.0


def test_watermark_and_headers():
    info = upload(make_pdf(2)).json()
    doc_id = info["id"]

    wm = client.post(f"/api/docs/{doc_id}/watermark", json={"text": "CONFIDENTIAL", "pages": "all"})
    assert wm.status_code == 200

    hf = client.post(
        f"/api/docs/{doc_id}/headers",
        json={"footerCenter": "Page {n} of {total}", "footerLeft": "{bates}", "batesPrefix": "INV-", "batesStart": 10},
    )
    assert hf.status_code == 200

    raw = client.get(f"/api/docs/{doc_id}/download").content
    pdf = fitz.open(stream=raw, filetype="pdf")
    txt0 = pdf[0].get_text()
    txt1 = pdf[1].get_text()
    pdf.close()
    assert "CONFIDENTIAL" in txt0
    assert "Page 1 of 2" in txt0
    assert "INV-000010" in txt0
    assert "Page 2 of 2" in txt1


def test_compress_metadata_and_exports():
    info = upload(make_pdf(2, with_toc=True)).json()
    doc_id = info["id"]

    # Compress
    comp = client.post(f"/api/docs/{doc_id}/compress", json={"preset": "ebook"})
    assert comp.status_code == 200
    assert comp.json()["beforeBytes"] > 0 and comp.json()["afterBytes"] > 0

    # Metadata set & strip
    m1 = client.post(f"/api/docs/{doc_id}/metadata", json={"title": "Q4 Report", "author": "Jane"}).json()
    assert m1["metadata"]["title"] == "Q4 Report" and m1["metadata"]["author"] == "Jane"
    m2 = client.post(f"/api/docs/{doc_id}/metadata", json={"strip": True}).json()
    assert m2["metadata"]["title"] == "" and m2["metadata"]["author"] == ""

    # Exports
    e_png = client.get(f"/api/docs/{doc_id}/export?fmt=png")
    assert e_png.status_code == 200
    with zipfile.ZipFile(io.BytesIO(e_png.content)) as zf:
        assert len(zf.namelist()) == 2

    e_txt = client.get(f"/api/docs/{doc_id}/export?fmt=txt")
    assert e_txt.status_code == 200 and "Chapter 1 Overview" in e_txt.text

    e_md = client.get(f"/api/docs/{doc_id}/export?fmt=md")
    assert e_md.status_code == 200 and "Chapter 1" in e_md.text

    # TOC & text layer
    toc = client.get(f"/api/docs/{doc_id}/toc").json()["toc"]
    assert len(toc) == 2 and toc[0]["title"] == "Chapter 1"

    spans = client.get(f"/api/docs/{doc_id}/pages/0/text").json()["spans"]
    assert any("Chapter 1" in s["text"] for s in spans)


def test_multiword_regex_search_native_annots_stamps_and_form_builder():
    info = upload(make_pdf(1)).json()
    doc_id = info["id"]

    # Multi-word phrase search
    hits = client.post(f"/api/docs/{doc_id}/find", json={"query": "quick brown fox"}).json()["hits"]
    assert len(hits) == 1
    assert "color" in hits[0] and "font" in hits[0]

    # Regex search
    rhits = client.post(f"/api/docs/{doc_id}/find", json={"query": r"ZX-\d+", "regex": True}).json()["hits"]
    assert len(rhits) == 1

    # Native annotations, stamps, and form field creation
    items = [
        {"type": "highlight", "page": 0, "rect": [60, 120, 220, 136], "color": "#ffe066", "native": True},
        {"type": "note", "page": 0, "rect": [300, 120, 320, 140], "text": "Check this"},
        {"type": "stamp", "page": 0, "rect": [350, 80, 500, 120], "text": "APPROVED", "color": "#15803d"},
        {"type": "formfield", "page": 0, "rect": [60, 220, 240, 244], "fieldType": "text", "name": "reviewer"},
        {"type": "formfield", "page": 0, "rect": [60, 260, 240, 284], "fieldType": "dropdown", "name": "status", "options": ["Open", "Closed"]},
    ]
    res = client.post(f"/api/docs/{doc_id}/apply", json={"items": items}).json()
    assert res["stats"]["annotations"] == 3
    assert res["stats"]["fields"] == 2
    field_names = {f["name"] for f in res["info"]["fields"]}
    assert {"reviewer", "status"} <= field_names

    # Fill the created dropdown & text fields
    fill = client.post(
        f"/api/docs/{doc_id}/fields",
        json={"values": {"reviewer": "Alex", "status": "Closed"}, "flatten": False},
    ).json()
    assert fill["filled"] == 2


def test_optional_token_auth(monkeypatch):
    monkeypatch.setenv("PDF_STUDIO_TOKEN", "s3cr3t")
    assert client.get("/api/docs").status_code == 401
    assert client.get("/api/docs", headers={"Authorization": "Bearer s3cr3t"}).status_code == 200
