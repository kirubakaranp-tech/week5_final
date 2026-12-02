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


def make_item(text, path, page_or_section, method="text"):
    text = unicodedata.normalize("NFKC", text).strip()
    return {"text": text, "source": Path(path).name, "page_or_section": page_or_section, "method": method}


def ocr_page(page):
    image = Image.open(io.BytesIO(page.get_pixmap(dpi=OCR_DPI).tobytes("png")))
    try:
        return pytesseract.image_to_string(image)
    except pytesseract.TesseractNotFoundError:
        raise RuntimeError(f"Page {page.number + 1} has no text layer and needs OCR, but Tesseract was not found. "
                           "Install Tesseract or set TESSERACT_CMD in .env.") from None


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
    rows = [[cell.text.strip() for cell in row.cells] for row in table.rows]
    if len(rows) < 2:
        return [" | ".join(row) for row in rows]
    headers = rows[0]
    return [", ".join(f"{header}: {value}" for header, value in zip(headers, row)) for row in rows[1:]]


def load_docx(path):
    sections = []
    heading, lines = "Introduction", []
    for block in Document(path).iter_inner_content():
        if isinstance(block, Table):
            lines += table_lines(block)
            continue
        text = block.text.strip()
        if not text:
            continue
        if block.style.name.startswith("Heading") or block.style.name == "Title":
            if lines:
                sections.append((heading, lines))
            heading, lines = text, [text]
        else:
            lines.append(text)
    if lines:
        sections.append((heading, lines))
    return [make_item("\n".join(lines), path, heading) for heading, lines in sections]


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
    try:
        for sheet in workbook.worksheets:
            rows = sheet.iter_rows(values_only=True)
            headers = [cell_text(value) if value is not None else "" for value in next(rows, [])]
            for number, row in enumerate(rows, start=2):
                pairs = [f"{header}: {cell_text(value)}" for header, value in zip(headers, row)
                         if header and value is not None and cell_text(value)]
                if pairs:
                    items.append(make_item(f"{sheet.title}. " + "; ".join(pairs), path, f"{sheet.title} row {number}"))
    finally:
        workbook.close()
    return items


LOADERS = {".pdf": load_pdf, ".docx": load_docx, ".xlsx": load_xlsx}
SUPPORTED_TYPES = tuple(LOADERS)


def load_document(path):
    path = Path(path)
    loader = LOADERS.get(path.suffix.lower())
    if loader is None:
        raise ValueError(f"Unsupported file type: {path.name}. Supported types: {', '.join(SUPPORTED_TYPES)}")
    return loader(path)


def created_date(path):
    path = Path(path)
    created = None
    if path.suffix.lower() == ".pdf":
        with pymupdf.open(path) as document:
            stamp = document.metadata.get("creationDate") or ""
        if stamp.startswith("D:") and stamp[2:10].isdigit():
            created = datetime.strptime(stamp[2:10], "%Y%m%d")
    elif path.suffix.lower() == ".docx":
        created = Document(path).core_properties.created
    elif path.suffix.lower() == ".xlsx":
        workbook = load_workbook(path, read_only=True)
        created = workbook.properties.created
        workbook.close()
    if created is None:
        created = datetime.fromtimestamp(path.stat().st_mtime)
    return created.strftime("%Y-%m-%d")
