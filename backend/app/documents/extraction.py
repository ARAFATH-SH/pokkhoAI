"""Page text extraction: PDF text layer first, Tesseract OCR (ben+eng) for scanned pages.

All page text is NFC. OCR confidence is the mean word confidence (0-1) per page.
Pages are OCR'd in greyscale (Tesseract binarizes anyway; a third of the memory of
RGB) at OCR_DPI at most; photos are scaled to the same pixel budget as an A4 page at
that DPI, which bounds memory (Render free: 512 MB, OCR_DPI=200).
If Tesseract or the requested languages are missing, scanned pages are stored
with empty text, ocr_engine 'not_configured', and quality 'needs_review', and an
`ocr_not_configured` warning is returned. Page text is never logged.
"""

import threading
import io
from dataclasses import dataclass
from functools import lru_cache

from app.rag.text import nfc

MIN_TEXT_LAYER_CHARS = 25
OCR_DPI = 300  # default; Settings.ocr_dpi (env OCR_DPI) overrides
A4_AREA_IN2 = 8.27 * 11.69
OCR_NOT_CONFIGURED = "not_configured"
OCR_TIMEOUT_SECONDS = 60  # per call; a timeout fails processing instead of hanging


# MuPDF (pymupdf) must not run in two threads at once; uploads validate PDFs while the worker reads pages.
MUPDF_LOCK = threading.RLock()


@dataclass(frozen=True)
class PageText:
    page_no: int
    text: str
    source_method: str  # text_layer | ocr
    ocr_engine: str | None
    ocr_confidence: float | None
    quality_flag: str
    language: str


@lru_cache(maxsize=4)
def ocr_engine_for(languages: str) -> str | None:
    """'tesseract-<version>' if the binary and all requested languages exist, else None."""
    try:
        import pytesseract

        available = set(pytesseract.get_languages(config=""))
        if not set(languages.split("+")) <= available:
            return None
        return f"tesseract-{pytesseract.get_tesseract_version()}"
    except Exception:
        return None


def detect_language(text: str) -> str:
    letters = [c for c in text if c.isalpha()]
    if not letters:
        return "unknown"
    bengali = sum(1 for c in letters if "ঀ" <= c <= "৿") / len(letters)
    if bengali >= 0.9:
        return "bn"
    if bengali <= 0.1:
        return "en"
    return "mixed"  # both scripts carry more than 10% of the letters


def render_dpi(width_pt: float, height_pt: float, max_dpi: int = OCR_DPI) -> int:
    """max_dpi, lowered so the rendered page never exceeds MAX_IMAGE_PIXELS (memory bound)."""
    from app.documents.validation import MAX_IMAGE_PIXELS

    area_in2 = max(width_pt / 72 * height_pt / 72, 1e-6)
    return max(36, min(max_dpi, int((MAX_IMAGE_PIXELS / area_in2) ** 0.5)))


def ocr_size(width: int, height: int, dpi: int = OCR_DPI) -> tuple[int, int]:
    """(width, height) scaled down to at most an A4 page's pixels at `dpi`."""
    budget = A4_AREA_IN2 * dpi * dpi
    scale = min(1.0, (budget / max(width * height, 1)) ** 0.5)
    return max(1, int(width * scale)), max(1, int(height * scale))


def _quality(confidence: float | None, text: str) -> str:
    if not text.strip():
        return "needs_review"
    if confidence is None or confidence >= 0.75:
        return "ok"
    return "needs_review" if confidence >= 0.5 else "poor"


def _ocr(image, languages: str, engine: str | None) -> tuple[str, float | None, str]:
    if engine is None:
        return "", None, OCR_NOT_CONFIGURED
    import pytesseract

    # One Tesseract pass: words and confidences from image_to_data, text rebuilt from its layout.
    data = pytesseract.image_to_data(image, lang=languages, output_type=pytesseract.Output.DICT,
                                     timeout=OCR_TIMEOUT_SECONDS)
    confidences = [float(c) for c, w in zip(data["conf"], data["text"]) if w.strip() and float(c) >= 0]
    text = _text_from_data(data)
    confidence = round(sum(confidences) / len(confidences) / 100, 3) if confidences else 0.0
    return text, confidence, engine


def _text_from_data(data: dict) -> str:
    """Lines of words in reading order; blank line between paragraphs (like image_to_string)."""
    lines: dict[tuple[int, int, int], list[str]] = {}
    for block, par, line, word in zip(data["block_num"], data["par_num"], data["line_num"], data["text"]):
        if word.strip():
            lines.setdefault((block, par, line), []).append(word)
    out: list[str] = []
    previous: tuple[int, int] | None = None
    for (block, par, _line), words in lines.items():
        if previous is not None and previous != (block, par):
            out.append("")
        out.append(" ".join(words))
        previous = (block, par)
    return "\n".join(out)


def _ocr_page(page_no: int, image, languages: str, engine: str | None) -> PageText:
    text, confidence, used = _ocr(image, languages, engine)
    text = nfc(text).strip()
    return PageText(page_no, text, "ocr", used, confidence, _quality(confidence, text), detect_language(text))


def _ocr_image(frame, dpi: int):
    """Greyscale frame within the OCR pixel budget."""
    from PIL import Image

    size = ocr_size(frame.width, frame.height, dpi)
    frame = frame.convert("L")
    return frame if size == frame.size else frame.resize(size, Image.Resampling.LANCZOS)


class PageSource:
    """Opens a document once and yields its pages one at a time (never renders the whole file).

    Text-layer pages skip OCR. A scanned page is rendered to a greyscale bitmap, OCRed, and every
    bitmap is released before the next page, so peak memory is the file bytes plus one page.
    Use as a context manager; `extract(page_no)` returns the PageText for one 1-based page.
    """

    def __init__(self, data: "bytes | str", mime_type: str, languages: str, dpi: int = OCR_DPI):
        """`data` is the file's bytes or, for big files, its path on disk (nothing is read up front)."""
        self._data, self._mime, self._languages, self._dpi = data, mime_type, languages, dpi
        self._engine = ocr_engine_for(languages)
        self._document = None
        self._image = None

    @property
    def ocr_engine(self) -> str | None:
        return self._engine

    def __enter__(self) -> "PageSource":
        if self._mime == "application/pdf":
            import pymupdf

            with MUPDF_LOCK:
                self._document = (pymupdf.open(stream=self._data, filetype="pdf")
                                  if isinstance(self._data, bytes) else pymupdf.open(self._data))
        else:
            from PIL import Image

            self._image = Image.open(io.BytesIO(self._data) if isinstance(self._data, bytes) else self._data)
        return self

    def __exit__(self, *exc) -> None:
        if self._document is not None:
            with MUPDF_LOCK:
                self._document.close()
        if self._image is not None:
            self._image.close()
        self._data = b""

    @property
    def page_count(self) -> int:
        if self._document is not None:
            return self._document.page_count
        return getattr(self._image, "n_frames", 1)

    def extract(self, page_no: int) -> PageText:
        if self._document is not None:
            return self._extract_pdf_page(page_no)
        return self._extract_frame(page_no)

    def _extract_pdf_page(self, page_no: int) -> PageText:
        import pymupdf
        from PIL import Image

        with MUPDF_LOCK:  # MuPDF is not thread-safe: only its own calls are serialised, not the OCR
            page = self._document.load_page(page_no - 1)
            try:
                text = nfc(page.get_text("text")).strip()
                if len("".join(text.split())) >= MIN_TEXT_LAYER_CHARS:
                    return PageText(page_no, text, "text_layer", None, None, "ok", detect_language(text))
                pixmap = page.get_pixmap(dpi=render_dpi(page.rect.width, page.rect.height, self._dpi),
                                         colorspace=pymupdf.csGRAY, alpha=False)
                image = Image.frombytes("L", (pixmap.width, pixmap.height), pixmap.samples)
                del pixmap
            finally:
                page = None
                pymupdf.TOOLS.store_shrink(100)  # drop MuPDF's cached page data
        try:
            return _ocr_page(page_no, image, self._languages, self._engine)
        finally:
            image.close()

    def _extract_frame(self, page_no: int) -> PageText:
        self._image.seek(page_no - 1)
        if self._image.format == "JPEG":  # decode straight to reduced-size greyscale
            self._image.draft("L", ocr_size(self._image.width, self._image.height, self._dpi))
        frame = _ocr_image(self._image, self._dpi)
        try:
            return _ocr_page(page_no, frame, self._languages, self._engine)
        finally:
            frame.close()


def extract_pages(data: bytes, mime_type: str, languages: str,
                  dpi: int = OCR_DPI) -> tuple[list[PageText], list[str]]:
    """All pages at once (small files, scripts). Background jobs use PageSource page by page."""
    with PageSource(data, mime_type, languages, dpi) as source:
        pages = [source.extract(number) for number in range(1, source.page_count + 1)]
    return pages, ocr_warnings(pages)


def ocr_warnings(pages: list[PageText]) -> list[str]:
    if any(p.ocr_engine == OCR_NOT_CONFIGURED for p in pages):
        return ["ocr_not_configured: scanned pages have no text until Tesseract ben+eng is installed"]
    return []


def document_language(pages: list[PageText]) -> str:
    languages = {p.language for p in pages if p.language != "unknown"}
    if not languages:
        return "unknown"
    return languages.pop() if len(languages) == 1 else "mixed"
