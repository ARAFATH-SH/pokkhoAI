"""Synthetic multi-page PDFs for large-document tests (SAMPLE_DATA_NOT_REAL_LAW, no real law).

Text pages carry a text layer; scanned pages are bitmaps (no text layer) that need OCR.
Every page holds a unique marker "MARK-0087" so tests can prove which page a fact came from.
"""

import io
import secrets

import pymupdf
from PIL import Image, ImageDraw, ImageFont

SAMPLE = "SAMPLE_DATA_NOT_REAL_LAW"


def marker(page_no: int) -> str:
    return f"MARK-{page_no:04d}"


def page_sentence(page_no: int) -> str:
    return f"{SAMPLE} the buyer paid the seller on page {page_no} {marker(page_no)} in full."


def _scan_jpeg(lines: list[str]) -> bytes:
    font = ImageFont.load_default(size=34)
    image = Image.new("L", (1240, 1754), 255)  # A4 at 150 dpi
    draw = ImageDraw.Draw(image)
    for row, line in enumerate(lines):
        draw.text((80, 120 + row * 70), line, fill=0, font=font)
    buffer = io.BytesIO()
    image.save(buffer, format="JPEG", quality=70)  # small, like a real scan
    return buffer.getvalue()


def build_pdf(pages: int = 100, scanned: set[int] | None = None, dense: int = 3) -> bytes:
    """`scanned` are 1-based page numbers drawn as bitmaps (`dense` filler lines each); others get a text layer."""
    scanned = scanned or set()
    document = pymupdf.open()
    for number in range(1, pages + 1):
        page = document.new_page(width=595, height=842)
        text = page_sentence(number)
        if number in scanned:
            filler = [f"line {n} the buyer paid the seller the agreed price in full" for n in range(1, dense + 1)]
            page.insert_image(page.rect, stream=_scan_jpeg([f"{SAMPLE} page {number}", marker(number), *filler]))
        else:
            page.insert_text((72, 100), text, fontsize=11)
    document.set_metadata({"title": f"{SAMPLE} {secrets.token_hex(6)}"})  # unique file hash per call
    data = document.tobytes()
    document.close()
    return data
