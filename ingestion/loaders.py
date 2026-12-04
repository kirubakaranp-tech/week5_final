import io
import os
import unicodedata
from datetime import date, datetime
from pathlib import Path

import pymupdf
import pytesseract
from docx import Document
from docx.table import Table
from dotenv import load_dotenv
from openpyxl import load_workbook
from PIL import Image

load_dotenv()

if os.getenv("TESSERACT_CMD"):
    pytesseract.pytesseract.tesseract_cmd = os.getenv("TESSERACT_CMD")

MIN_TEXT_CHARACTERS = 20
OCR_DPI = 300
SUPPORTED_TYPES = [".pdf", ".docx", ".xlsx"]


def make_item(text, path, page_or_section, method="text"):
    text = unicodedata.normalize("NFKC", text).strip()
    return {"text": text, "source": Path(path).name, "page_or_section": page_or_section, "method": method}


def ocr_page(page):
    picture = page.get_pixmap(dpi=OCR_DPI)
    image = Image.open(io.BytesIO(picture.tobytes("png")))
    try:
        return pytesseract.image_to_string(image)
    except pytesseract.TesseractNotFoundError:
        raise RuntimeError(f"Page {page.number + 1} has no text layer and needs OCR, but Tesseract was not found. "
                           "Install Tesseract or set TESSERACT_CMD in .env.")


def load_pdf(path):
    items = []
    with pymupdf.open(path) as document:
        for page in document:
            text = page.get_text()
            method = "text"
            if len(text.strip()) < MIN_TEXT_CHARACTERS:
                text = ocr_page(page)
                method = "ocr"
            if text.strip():
                items.append(make_item(text, path, f"page {page.number + 1}", method))
    return items


def table_lines(table):
    rows = []
    for row in table.rows:
        cells = []
        for cell in row.cells:
            cells.append(cell.text.strip())
        rows.append(cells)

    lines = []
    if len(rows) < 2:
        for row in rows:
            lines.append(" | ".join(row))
        return lines

    headers = rows[0]
    for row in rows[1:]:
        parts = []
        for number in range(len(headers)):
            parts.append(f"{headers[number]}: {row[number]}")
        lines.append(", ".join(parts))
    return lines


def load_docx(path):
    items = []
    heading = "Introduction"
    lines = []
    for block in Document(path).iter_inner_content():
        if isinstance(block, Table):
            lines = lines + table_lines(block)
            continue

        text = block.text.strip()
        if text == "":
            continue

        style = block.style.name
        if style.startswith("Heading") or style == "Title":
            if lines:
                items.append(make_item("\n".join(lines), path, heading))
            heading = text
            lines = [text]
        else:
            lines.append(text)

    if lines:
        items.append(make_item("\n".join(lines), path, heading))
    return items


def cell_text(value):
    if isinstance(value, datetime):
        return value.date().isoformat()
    if isinstance(value, date):
        return value.isoformat()
    if isinstance(value, float) and value.is_integer():
        return str(int(value))
    return str(value).strip()


def load_xlsx(path):
    items = []
    workbook = load_workbook(path, read_only=True, data_only=True)
    for sheet in workbook.worksheets:
        headers = []
        row_number = 0
        for row in sheet.iter_rows(values_only=True):
            row_number = row_number + 1
            if row_number == 1:
                for value in row:
                    if value is None:
                        headers.append("")
                    else:
                        headers.append(cell_text(value))
                continue

            parts = []
            for number in range(min(len(headers), len(row))):
                value = row[number]
                if headers[number] and value is not None and cell_text(value):
                    parts.append(f"{headers[number]}: {cell_text(value)}")
            if parts:
                text = f"{sheet.title}. " + "; ".join(parts)
                items.append(make_item(text, path, f"{sheet.title} row {row_number}"))
    workbook.close()
    return items


def load_document(path):
    path = Path(path)
    file_type = path.suffix.lower()
    if file_type == ".pdf":
        return load_pdf(path)
    if file_type == ".docx":
        return load_docx(path)
    if file_type == ".xlsx":
        return load_xlsx(path)
    raise ValueError(f"Unsupported file type: {path.name}. Supported types: {', '.join(SUPPORTED_TYPES)}")


def created_date(path):
    path = Path(path)
    file_type = path.suffix.lower()
    created = None

    if file_type == ".pdf":
        with pymupdf.open(path) as document:
            stamp = document.metadata.get("creationDate") or ""
        if stamp.startswith("D:") and stamp[2:10].isdigit():
            created = datetime.strptime(stamp[2:10], "%Y%m%d")
    elif file_type == ".docx":
        created = Document(path).core_properties.created
    elif file_type == ".xlsx":
        workbook = load_workbook(path, read_only=True)
        created = workbook.properties.created
        workbook.close()

    if created is None:
        created = datetime.fromtimestamp(path.stat().st_mtime)
    return created.strftime("%Y-%m-%d")
