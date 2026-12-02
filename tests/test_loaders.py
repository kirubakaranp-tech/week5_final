from datetime import date, datetime
from pathlib import Path

import pytest

from ingestion import loaders
from ingestion.loaders import cell_text, created_date, load_document
from tests.helpers import needs_ocr

DATA = Path("data")
FILES = ["leave_policy.pdf", "it_security_policy.pdf", "employee_handbook.docx", "leave_data.xlsx",
         "salary_revision_2026.pdf"]


def by_place(items):
    return {item["page_or_section"]: item for item in items}


@needs_ocr
@pytest.mark.parametrize("name", FILES)
def test_every_type_returns_the_same_item_shape(name):
    items = load_document(DATA / name)
    assert items
    for item in items:
        assert set(item) == {"text", "source", "page_or_section", "method"}
        assert item["source"] == name
        assert item["text"]


def test_text_pdf_gives_one_item_per_page():
    items = load_document(DATA / "leave_policy.pdf")
    assert [item["page_or_section"] for item in items] == ["page 1", "page 2", "page 3"]
    assert all(item["method"] == "text" for item in items)
    assert "up to a maximum of 30 days" in by_place(items)["page 2"]["text"]


@needs_ocr
def test_the_scanned_page_is_read_with_ocr():
    pages = by_place(load_document(DATA / "it_security_policy.pdf"))
    assert pages["page 1"]["method"] == pages["page 2"]["method"] == "text"
    assert pages["page 3"]["method"] == "ocr"
    for fact in ["2 hours", "4357", "24 hours", "3 working days", "25,000"]:
        assert fact in pages["page 3"]["text"]


def test_missing_tesseract_gives_a_clear_message(monkeypatch):
    def not_installed(image):
        raise loaders.pytesseract.TesseractNotFoundError()

    monkeypatch.setattr(loaders.pytesseract, "image_to_string", not_installed)
    with pytest.raises(RuntimeError, match="Page 3 has no text layer and needs OCR"):
        load_document(DATA / "it_security_policy.pdf")


def test_pdf_ligatures_and_special_spaces_become_plain_text():
    text = load_document(DATA / "leave_policy.pdf")[0]["text"]
    assert "Effective from" in text
    assert not any(character in text for character in "ﬀﬁ\xa0")


def test_docx_gives_one_item_per_section_with_the_table():
    sections = by_place(load_document(DATA / "employee_handbook.docx"))
    assert list(sections)[:3] == ["Acme Analytics Employee Handbook 2025", "Welcome", "Working Hours"]
    assert len(sections) == 10
    notice = sections["Probation and Notice Period"]["text"]
    assert "Grade: G4 to G5, Notice period: 60 days" in notice
    assert sections["Remote Work"]["text"].startswith("Remote Work\n")


def test_excel_reads_both_sheets_row_by_row():
    items = load_document(DATA / "leave_data.xlsx")
    sheets = [item["page_or_section"].split(" row ")[0] for item in items]
    assert sheets.count("Leave Balances") == 40
    assert sheets.count("Leave Requests") == 88
    first = by_place(items)["Leave Balances row 2"]["text"]
    assert first.startswith("Leave Balances. Employee ID: E001;")
    assert "As Of: 2026-11-30" in first
    assert "Start Date: 2026-01-05" in by_place(items)["Leave Requests row 2"]["text"]


def test_unsupported_types_are_refused(tmp_path):
    path = tmp_path / "notes.txt"
    path.write_text("hello", encoding="utf-8")
    with pytest.raises(ValueError, match="Unsupported file type: notes.txt"):
        load_document(path)


def test_created_date_comes_from_the_document_properties():
    dates = {name: created_date(DATA / name) for name in FILES}
    assert dates == {"leave_policy.pdf": "2025-04-01", "it_security_policy.pdf": "2025-06-15",
                     "employee_handbook.docx": "2025-01-10", "leave_data.xlsx": "2026-11-30",
                     "salary_revision_2026.pdf": "2026-01-20"}


def test_cell_text():
    assert cell_text(datetime(2026, 1, 5, 0, 0)) == "2026-01-05"
    assert cell_text(date(2026, 1, 5)) == "2026-01-05"
    assert cell_text(12.0) == "12"
    assert cell_text(2.5) == "2.5"
    assert cell_text("  Approved ") == "Approved"
