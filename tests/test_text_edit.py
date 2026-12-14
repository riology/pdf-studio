"""Tests for proper in-place PDF text detection, word spacing, auto-fit, and layout reflow."""

from __future__ import annotations

import pymupdf as fitz
from fastapi.testclient import TestClient

from backend.main import app

client = TestClient(app)


def make_layout_pdf() -> bytes:
    doc = fitz.open()
    page = doc.new_page(width=595, height=842)
    # Heading in bold blue
    page.insert_text((60, 80), "Quarterly Summary", fontsize=20, fontname="hebo", color=(0.15, 0.39, 0.92))
    # Top paragraph
    page.insert_text((60, 120), "Short intro line here.", fontsize=12, fontname="tiro", color=(0.07, 0.07, 0.09))
    # Lower paragraph right below it (y ~ 145)
    page.insert_text((60, 150), "Following section must stay readable.", fontsize=12, fontname="helv", color=(0.07, 0.07, 0.09))
    data = doc.tobytes()
    doc.close()
    return data


def upload_pdf(pdf_bytes: bytes) -> dict:
    res = client.post("/api/docs", files=[("files", ("layout.pdf", pdf_bytes, "application/pdf"))])
    assert res.status_code == 200
    return res.json()


def test_detects_font_size_color_and_position():
    info = upload_pdf(make_layout_pdf())
    res = client.get(f"/api/docs/{info['id']}/pages/0/blocks")
    assert res.status_code == 200
    blocks = res.json()["blocks"]
    assert len(blocks) >= 3

    heading = next(b for b in blocks if "Quarterly Summary" in b["text"])
    assert heading["bold"] is True
    assert heading["font"] == "helv"
    assert abs(heading["size"] - 20.0) < 0.5
    assert heading["color"].lower() == "#2663eb"
    assert heading["bg"].lower() == "#ffffff"
    assert len(heading["rect"]) == 4

    intro = next(b for b in blocks if "Short intro" in b["text"])
    assert intro["font"] == "times"
    assert abs(intro["size"] - 12.0) < 0.5


def test_destructive_edit_with_word_spacing_and_justify():
    info = upload_pdf(make_layout_pdf())
    blocks = client.get(f"/api/docs/{info['id']}/pages/0/blocks").json()["blocks"]
    heading = next(b for b in blocks if "Quarterly Summary" in b["text"])

    res = client.post(
        f"/api/docs/{info['id']}/edit-text",
        json={
            "page": 0,
            "origRect": heading["rect"],
            "rect": [heading["rect"][0], heading["rect"][1], 500, heading["rect"][3]],
            "text": "Annual Financial Review",
            "rawFont": heading["rawFont"],
            "font": heading["font"],
            "bold": heading["bold"],
            "italic": heading["italic"],
            "size": heading["size"],
            "color": heading["color"],
            "bg": heading["bg"],
            "wordSpacing": 4.0,
            "align": "left",
            "layoutMode": "free",
        },
    )
    assert res.status_code == 200
    assert res.json()["layout"]["wordSpacing"] == 4.0

    raw = client.get(f"/api/docs/{info['id']}/download").content
    pdf = fitz.open(stream=raw, filetype="pdf")
    txt = pdf[0].get_text()
    pdf.close()
    assert "Quarterly Summary" not in txt
    assert "Annual Financial Review" in txt


def test_reflow_shifts_lower_content_down():
    info = upload_pdf(make_layout_pdf())
    blocks = client.get(f"/api/docs/{info['id']}/pages/0/blocks").json()["blocks"]
    intro = next(b for b in blocks if "Short intro" in b["text"])
    lower = next(b for b in blocks if "Following section" in b["text"])
    orig_lower_y = lower["rect"][1]

    long_text = (
        "This expanded introduction spans multiple lines so that the layout engine "
        "must shift the following section downward automatically without overlapping "
        "any existing text on the page."
    )
    res = client.post(
        f"/api/docs/{info['id']}/edit-text",
        json={
            "page": 0,
            "origRect": intro["rect"],
            "rect": [intro["rect"][0], intro["rect"][1], 320, intro["rect"][3]],
            "text": long_text,
            "rawFont": intro["rawFont"],
            "font": intro["font"],
            "size": intro["size"],
            "color": intro["color"],
            "bg": intro["bg"],
            "align": "justify",
            "layoutMode": "reflow",
        },
    )
    assert res.status_code == 200
    layout = res.json()["layout"]
    assert layout["reflowed"] is True
    assert layout["deltaY"] > 20.0
    assert layout["lines"] >= 4

    # Verify the lower block was pushed down cleanly
    new_blocks = client.get(f"/api/docs/{info['id']}/pages/0/blocks").json()["blocks"]
    new_lower = next(b for b in new_blocks if "Following section" in b["text"])
    assert new_lower["rect"][1] > orig_lower_y + 20.0


def test_autofit_keeps_text_inside_box():
    info = upload_pdf(make_layout_pdf())
    blocks = client.get(f"/api/docs/{info['id']}/pages/0/blocks").json()["blocks"]
    intro = next(b for b in blocks if "Short intro" in b["text"])

    res = client.post(
        f"/api/docs/{info['id']}/edit-text",
        json={
            "page": 0,
            "origRect": intro["rect"],
            "rect": intro["rect"],
            "text": "Much longer text that needs to auto-fit inside the original tight bounding box.",
            "font": intro["font"],
            "size": 14.0,
            "layoutMode": "autofit",
        },
    )
    assert res.status_code == 200
    layout = res.json()["layout"]
    assert layout["reflowed"] is False
    assert layout["fontSize"] < 14.0


def test_word_detection_divides_full_page_by_word():
    info = upload_pdf(make_layout_pdf())
    res = client.get(f"/api/docs/{info['id']}/pages/0/words")
    assert res.status_code == 200
    words = res.json()["words"]
    texts = [w["text"] for w in words]
    assert "Quarterly" in texts and "Summary" in texts
    assert "Short" in texts and "intro" in texts
    q = next(w for w in words if w["text"] == "Quarterly")
    assert q["bold"] is True and abs(q["size"] - 20.0) < 0.5
    assert q["color"].lower() == "#2663eb"


def test_word_edit_shifts_following_words_right_and_pulls_left_on_delete():
    info = upload_pdf(make_layout_pdf())
    doc_id = info["id"]
    words = client.get(f"/api/docs/{doc_id}/pages/0/words").json()["words"]
    w_short = next(w for w in words if w["text"] == "Short")
    w_intro = next(w for w in words if w["text"] == "intro")
    orig_intro_x = w_intro["rect"][0]

    # Replace "Short" with a much longer word -> "intro" must shift right automatically
    res = client.post(
        f"/api/docs/{doc_id}/edit-word",
        json={
            "page": 0,
            "blockNo": w_short["blockNo"],
            "lineNo": w_short["lineNo"],
            "wordNo": w_short["wordNo"],
            "text": "ExtraordinarilyLongWord",
        },
    )
    assert res.status_code == 200

    words2 = client.get(f"/api/docs/{doc_id}/pages/0/words").json()["words"]
    new_long = next(w for w in words2 if w["text"] == "ExtraordinarilyLongWord")
    new_intro = next(w for w in words2 if w["text"] == "intro")
    assert new_intro["rect"][0] > orig_intro_x + 40.0
    assert new_intro["rect"][0] > new_long["rect"][2]  # zero overlap!

    # Delete the long word -> "intro" pulls back left to the start of the line
    res2 = client.post(
        f"/api/docs/{doc_id}/edit-word",
        json={
            "page": 0,
            "blockNo": new_long["blockNo"],
            "lineNo": new_long["lineNo"],
            "wordNo": new_long["wordNo"],
            "text": "",
        },
    )
    assert res2.status_code == 200
    words3 = client.get(f"/api/docs/{doc_id}/pages/0/words").json()["words"]
    pulled_intro = next(w for w in words3 if w["text"] == "intro")
    assert pulled_intro["rect"][0] < orig_intro_x


def test_word_edit_wraps_and_reflows_lower_content():
    info = upload_pdf(make_layout_pdf())
    doc_id = info["id"]
    words = client.get(f"/api/docs/{doc_id}/pages/0/words").json()["words"]
    w_short = next(w for w in words if w["text"] == "Short")
    w_follow = next(w for w in words if w["text"] == "Following")
    orig_follow_y = w_follow["rect"][1]

    # Replace one word with a long multi-word phrase that overflows the line width
    long_phrase = (
        "Comprehensive expanded replacement text that overflows the single line "
        "and wraps automatically across multiple lines just like a regular word processor "
        "while pushing the following section safely downward on the page"
    )
    res = client.post(
        f"/api/docs/{doc_id}/edit-word",
        json={
            "page": 0,
            "blockNo": w_short["blockNo"],
            "lineNo": w_short["lineNo"],
            "wordNo": w_short["wordNo"],
            "text": long_phrase,
        },
    )
    assert res.status_code == 200
    ly = res.json()["layout"]
    assert ly["wrapped"] is True
    assert ly["reflowedPage"] is True

    words2 = client.get(f"/api/docs/{doc_id}/pages/0/words").json()["words"]
    new_follow = next(w for w in words2 if w["text"] == "Following")
    assert new_follow["rect"][1] > orig_follow_y + 20.0


def test_selected_font_override_applies_over_raw_font():
    info = upload_pdf(make_layout_pdf())
    doc_id = info["id"]
    words = client.get(f"/api/docs/{doc_id}/pages/0/words").json()["words"]
    q = next(w for w in words if w["text"] == "Quarterly")
    assert q["font"] == "helv"

    # Change font to "cour" even while rawFont is still "Helvetica-Bold"
    res = client.post(
        f"/api/docs/{doc_id}/edit-word",
        json={
            "page": 0,
            "blockNo": q["blockNo"],
            "lineNo": q["lineNo"],
            "wordNo": q["wordNo"],
            "text": "Monthly",
            "rawFont": q["rawFont"],
            "font": "cour",
            "bold": False,
            "italic": False,
            "size": q["size"],
        },
    )
    assert res.status_code == 200
    words2 = client.get(f"/api/docs/{doc_id}/pages/0/words").json()["words"]
    m = next(w for w in words2 if w["text"] == "Monthly")
    assert m["font"] == "cour"


def test_word_edit_leaves_lines_above_left_and_below_untouched():
    doc = fitz.open()
    page = doc.new_page(width=595, height=842)
    # 3-line paragraph inside one block
    page.insert_textbox(
        fitz.Rect(60, 80, 480, 200),
        "Alpha line stays completely untouched.\n"
        "Bravo prefix oldword suffix end.\n"
        "Charlie bottom line stays untouched too.",
        fontsize=12,
        fontname="helv",
    )
    pdf_bytes = doc.tobytes()
    doc.close()

    info = upload_pdf(pdf_bytes)
    doc_id = info["id"]
    words = client.get(f"/api/docs/{doc_id}/pages/0/words").json()["words"]

    w_alpha = next(w for w in words if w["text"] == "Alpha")
    w_prefix = next(w for w in words if w["text"] == "prefix")
    w_old = next(w for w in words if w["text"] == "oldword")
    w_suffix = next(w for w in words if w["text"] == "suffix")
    w_charlie = next(w for w in words if w["text"] == "Charlie")

    # Edit "oldword" -> "longerword" (fits on line 2 without wrapping)
    res = client.post(
        f"/api/docs/{doc_id}/edit-word",
        json={
            "page": 0,
            "blockNo": w_old["blockNo"],
            "lineNo": w_old["lineNo"],
            "wordNo": w_old["wordNo"],
            "text": "longerword",
        },
    )
    assert res.status_code == 200
    assert res.json()["layout"]["wrapped"] is False

    words2 = client.get(f"/api/docs/{doc_id}/pages/0/words").json()["words"]
    new_alpha = next(w for w in words2 if w["text"] == "Alpha")
    new_prefix = next(w for w in words2 if w["text"] == "prefix")
    new_longer = next(w for w in words2 if w["text"] == "longerword")
    new_suffix = next(w for w in words2 if w["text"] == "suffix")
    new_charlie = next(w for w in words2 if w["text"] == "Charlie")

    # Line 1, left of edited word on line 2, and line 3 are 100% pixel-identical!
    assert new_alpha["rect"] == w_alpha["rect"]
    assert new_prefix["rect"] == w_prefix["rect"]
    assert new_charlie["rect"] == w_charlie["rect"]
    # "suffix" shifted right cleanly on the same line without overlapping "longerword"
    assert new_suffix["rect"][0] > w_suffix["rect"][0]
    assert new_suffix["rect"][0] > new_longer["rect"][2]


def test_tight_line_spacing_does_not_vanish_upper_line():
    doc = fitz.open()
    page = doc.new_page(width=595, height=842)
    # Very tight 12pt line step for 11pt font
    page.insert_text((60, 100), "UpperLineWord MustSurvive Completely", fontsize=11, fontname="helv")
    page.insert_text((60, 112), "LowerLine targetword remains here", fontsize=11, fontname="helv")
    pdf_bytes = doc.tobytes()
    doc.close()

    info = upload_pdf(pdf_bytes)
    doc_id = info["id"]
    words = client.get(f"/api/docs/{doc_id}/pages/0/words").json()["words"]
    w_upper = next(w for w in words if w["text"] == "MustSurvive")
    w_target = next(w for w in words if w["text"] == "targetword")

    res = client.post(
        f"/api/docs/{doc_id}/edit-word",
        json={
            "page": 0,
            "blockNo": w_target["blockNo"],
            "lineNo": w_target["lineNo"],
            "wordNo": w_target["wordNo"],
            "text": "updatedword",
        },
    )
    assert res.status_code == 200
    words2 = client.get(f"/api/docs/{doc_id}/pages/0/words").json()["words"]
    texts2 = [w["text"] for w in words2]
    assert "UpperLineWord" in texts2
    assert "MustSurvive" in texts2
    assert "Completely" in texts2
    assert "updatedword" in texts2
    new_upper = next(w for w in words2 if w["text"] == "MustSurvive")
    assert new_upper["rect"] == w_upper["rect"]


def test_bordered_table_cell_edit_preserves_table_and_neighbor_cells():
    doc = fitz.open()
    page = doc.new_page(width=595, height=842)
    # Draw a 2x2 bordered table
    xs = [60, 240, 420]
    ys = [80, 115, 150]
    for y in ys:
        page.draw_line((xs[0], y), (xs[-1], y), color=(0, 0, 0), width=1)
    for x in xs:
        page.draw_line((x, ys[0]), (x, ys[-1]), color=(0, 0, 0), width=1)
    page.insert_text((68, 102), "ItemOne", fontsize=11, fontname="helv")
    page.insert_text((248, 102), "$250.00", fontsize=11, fontname="helv")
    page.insert_text((68, 137), "ItemTwo", fontsize=11, fontname="helv")
    page.insert_text((248, 137), "$99.00", fontsize=11, fontname="helv")
    pdf_bytes = doc.tobytes()
    doc.close()

    info = upload_pdf(pdf_bytes)
    doc_id = info["id"]
    words = client.get(f"/api/docs/{doc_id}/pages/0/words").json()["words"]
    w_item1 = next(w for w in words if w["text"] == "ItemOne")
    w_price1 = next(w for w in words if w["text"] == "$250.00")
    w_item2 = next(w for w in words if w["text"] == "ItemTwo")

    res = client.post(
        f"/api/docs/{doc_id}/edit-word",
        json={
            "page": 0,
            "blockNo": w_item1["blockNo"],
            "lineNo": w_item1["lineNo"],
            "wordNo": w_item1["wordNo"],
            "text": "Expanded Table Cell Product Description",
        },
    )
    assert res.status_code == 200
    ly = res.json()["layout"]
    assert ly["inTable"] is True
    assert ly["reflowedPage"] is False

    words2 = client.get(f"/api/docs/{doc_id}/pages/0/words").json()["words"]
    new_price1 = next(w for w in words2 if w["text"] == "$250.00")
    new_item2 = next(w for w in words2 if w["text"] == "ItemTwo")
    assert new_price1["rect"] == w_price1["rect"]
    assert new_item2["rect"] == w_item2["rect"]


def test_borderless_multicolumn_row_preserves_right_column():
    doc = fitz.open()
    page = doc.new_page(width=595, height=842)
    page.insert_text((60, 120), "Widget", fontsize=11, fontname="helv")
    page.insert_text((360, 120), "$120.00", fontsize=11, fontname="helv")
    pdf_bytes = doc.tobytes()
    doc.close()

    info = upload_pdf(pdf_bytes)
    doc_id = info["id"]
    words = client.get(f"/api/docs/{doc_id}/pages/0/words").json()["words"]
    w_widget = next(w for w in words if w["text"] == "Widget")
    w_price = next(w for w in words if w["text"] == "$120.00")

    res = client.post(
        f"/api/docs/{doc_id}/edit-word",
        json={
            "page": 0,
            "blockNo": w_widget["blockNo"],
            "lineNo": w_widget["lineNo"],
            "wordNo": w_widget["wordNo"],
            "text": "SuperWidgetPro",
        },
    )
    assert res.status_code == 200
    words2 = client.get(f"/api/docs/{doc_id}/pages/0/words").json()["words"]
    new_price = next(w for w in words2 if w["text"] == "$120.00")
    assert new_price["rect"] == w_price["rect"]
