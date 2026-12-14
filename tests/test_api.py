"""API tests for PDF Studio.  Run with:  pytest -q"""

from __future__ import annotations

import base64
import io

import pymupdf as fitz
import pytest
from fastapi.testclient import TestClient

from backend.main import app

client = TestClient(app)


def make_pdf(pages: int = 3, with_form: bool = False) -> bytes:
    doc = fitz.open()
    for i in range(pages):
        page = doc.new_page(width=595, height=842)
        page.insert_text((60, 90), f"Page {i + 1} heading", fontsize=20, fontname="hebo")
        page.insert_text((60, 130), "Secret token ZX-9911 lives here.", fontsize=11)
    if with_form:
        page = doc.new_page(width=595, height=842)
        page.insert_text((60, 90), "Form", fontsize=18)
        for name, y in (("full_name", 140), ("city", 180)):
            w = fitz.Widget()
            w.field_name = name
            w.field_type = fitz.PDF_WIDGET_TYPE_TEXT
            w.rect = fitz.Rect(160, y - 14, 460, y + 6)
            page.add_widget(w)
    data = doc.tobytes()
    doc.close()
    return data


def upload(pdf: bytes, name: str = "test.pdf") -> dict:
    res = client.post("/api/docs", files=[("files", (name, pdf, "application/pdf"))])
    assert res.status_code == 200, res.text
    return res.json()


def download(doc_id: str) -> bytes:
    res = client.get(f"/api/docs/{doc_id}/download")
    assert res.status_code == 200
    return res.content


def png_signature() -> str:
    doc = fitz.open()
    page = doc.new_page(width=200, height=80)
    page.insert_text((10, 50), "Signature", fontsize=24, fontname="heit")
    png = page.get_pixmap(matrix=fitz.Matrix(2, 2)).tobytes("png")
    return "data:image/png;base64," + base64.b64encode(png).decode()


# --------------------------------------------------------------------------- #
def test_upload_reports_pages_and_fields():
    info = upload(make_pdf(3, with_form=True))
    assert len(info["pages"]) == 4
    assert {f["name"] for f in info["fields"]} == {"full_name", "city"}
    assert info["version"] == 0
    assert info["canUndo"] is False


def test_upload_rejects_non_pdf():
    res = client.post("/api/docs", files=[("files", ("x.txt", b"hello", "text/plain"))])
    assert res.status_code == 400


def test_upload_merges_multiple_files():
    info = client.post(
        "/api/docs",
        files=[
            ("files", ("a.pdf", make_pdf(2), "application/pdf")),
            ("files", ("b.pdf", make_pdf(1), "application/pdf")),
        ],
    ).json()
    assert len(info["pages"]) == 3
    assert "+1" in info["name"]


def test_page_render_dimensions():
    info = upload(make_pdf(1))
    res = client.get(f"/api/docs/{info['id']}/pages/0.png?s=2&v=0")
    assert res.status_code == 200
    assert res.headers["content-type"] == "image/png"
    pix = fitz.Pixmap(io.BytesIO(res.content))
    assert (pix.width, pix.height) == (1190, 1684)


def test_page_render_rejects_stale_version():
    info = upload(make_pdf(1))
    assert client.get(f"/api/docs/{info['id']}/pages/0.png?v=99").status_code == 409


def test_page_out_of_range():
    info = upload(make_pdf(1))
    assert client.get(f"/api/docs/{info['id']}/pages/7.png").status_code == 404


def test_organize_reorders_rotates_and_deletes():
    info = upload(make_pdf(3))
    res = client.post(
        f"/api/docs/{info['id']}/organize",
        json={"order": [2, 0], "rotations": [0, 90]},
    ).json()
    assert len(res["pages"]) == 2
    assert res["pages"][1]["rotation"] == 90
    assert (res["pages"][1]["width"], res["pages"][1]["height"]) == (842, 595)
    # the first page in the new order must be the old third page
    text = fitz.open(stream=download(info["id"]), filetype="pdf")[0].get_text()
    assert "Page 3" in text


def test_apply_bakes_annotations_and_text():
    info = upload(make_pdf(1))
    items = [
        {"type": "highlight", "page": 0, "rect": [60, 120, 300, 138], "color": "#ffe066"},
        {"type": "ink", "page": 0, "points": [[60, 300], [120, 320], [200, 300]], "color": "#d93025", "width": 2},
        {"type": "text", "page": 0, "rect": [60, 400, 320, 418], "text": "Reviewed by QA", "size": 12},
        {"type": "text", "page": 0, "rect": [60, 440, 320, 458], "text": "Signed off — QA team ✅", "size": 12},
        {"type": "image", "page": 0, "rect": [330, 600, 500, 670], "image": png_signature()},
    ]
    res = client.post(f"/api/docs/{info['id']}/apply", json={"items": items})
    assert res.status_code == 200
    stats = res.json()["stats"]
    assert stats["annotations"] == 2 and stats["texts"] == 2 and stats["images"] == 1

    pdf = fitz.open(stream=download(info["id"]), filetype="pdf")
    text = pdf[0].get_text()
    assert "Reviewed by QA" in text
    assert "Signed off — QA team" in text      # non-ASCII survives the font switch
    assert len(pdf[0].get_images(full=True)) == 1
    assert len(pdf[0].get_drawings()) >= 2
    pdf.close()


def test_redaction_really_removes_text():
    info = upload(make_pdf(1))
    pdf = fitz.open(stream=download(info["id"]), filetype="pdf")
    words = pdf[0].search_for("ZX-9911")
    assert words, "fixture should contain the token"
    rect = list(words[0])
    prefix = pdf[0].get_text().count("ZX-9911")
    pdf.close()
    assert prefix == 1

    res = client.post(
        f"/api/docs/{info['id']}/apply",
        json={"items": [{"type": "redact", "page": 0, "rects": [rect]}]},
    ).json()
    assert res["stats"]["redactions"] == 1

    pdf = fitz.open(stream=download(info["id"]), filetype="pdf")
    text = pdf[0].get_text()
    assert "ZX-9911" not in text          # gone from the content stream
    assert "Secret token" in text         # neighbours untouched
    assert "ZZ-0000" not in text
    pdf.close()


def test_redaction_keeps_rest_of_page_intact():
    info = upload(make_pdf(2))
    client.post(f"/api/docs/{info['id']}/apply",
                json={"items": [{"type": "redact", "page": 0, "rects": [[50, 70, 540, 110]]}]})
    pdf = fitz.open(stream=download(info["id"]), filetype="pdf")
    assert pdf.page_count == 2
    assert "Page 1 heading" not in pdf[0].get_text()   # header was inside the box
    assert "Page 2 heading" in pdf[1].get_text()
    pdf.close()


def test_form_fill_and_flatten():
    info = upload(make_pdf(1, with_form=True))
    res = client.post(
        f"/api/docs/{info['id']}/fields",
        json={"values": {"full_name": "Ayesha Rahman", "city": "Dhaka"}, "flatten": True},
    ).json()
    assert res["filled"] == 2
    assert res["info"]["fields"] == []          # widgets were baked away
    pdf = fitz.open(stream=download(info["id"]), filetype="pdf")
    assert "Ayesha Rahman" in pdf[-1].get_text()
    pdf.close()


def test_form_fill_without_flatten_keeps_widgets():
    info = upload(make_pdf(1, with_form=True))
    res = client.post(
        f"/api/docs/{info['id']}/fields",
        json={"values": {"city": "Chattogram"}, "flatten": False},
    ).json()
    assert res["filled"] == 1
    names = {f["name"]: f["value"] for f in res["info"]["fields"]}
    assert names["city"] == "Chattogram"
    assert len(res["info"]["fields"]) == 2


def test_find_returns_rects_and_size():
    info = upload(make_pdf(3))
    hits = client.post(f"/api/docs/{info['id']}/find", json={"query": "ZX-9911"}).json()["hits"]
    assert len(hits) == 3
    h = hits[0]
    assert h["text"] == "ZX-9911"
    assert len(h["rect"]) == 4 and h["size"] > 4
    assert h["rect"][2] > h["rect"][0]


def test_find_can_be_scoped_to_one_page():
    info = upload(make_pdf(3))
    hits = client.post(f"/api/docs/{info['id']}/find", json={"query": "heading", "page": 1}).json()["hits"]
    assert len(hits) == 1 and hits[0]["page"] == 1


def test_undo_steps_back_one_version():
    info = upload(make_pdf(2))
    client.post(f"/api/docs/{info['id']}/organize", json={"order": [1], "rotations": [0]})
    res = client.post(f"/api/docs/{info['id']}/undo")
    assert res.status_code == 200
    assert res.json()["version"] == 0
    assert len(res.json()["pages"]) == 2
    assert client.post(f"/api/docs/{info['id']}/undo").status_code == 400  # nothing left


def test_unknown_document_is_404():
    assert client.get("/api/docs/deadbeefdead").status_code == 404


def test_download_filename_is_sanitised():
    info = upload(make_pdf(1), name="my report/final.pdf")
    res = client.get(f"/api/docs/{info['id']}/download")
    assert "attachment" in res.headers["content-disposition"]
    assert res.headers["content-disposition"].endswith('-edited.pdf"')


def test_large_upload_is_rejected(monkeypatch):
    import backend.main as m
    monkeypatch.setattr(m, "MAX_UPLOAD", 10)
    res = client.post("/api/docs", files=[("files", ("a.pdf", make_pdf(1), "application/pdf"))])
    assert res.status_code == 413
