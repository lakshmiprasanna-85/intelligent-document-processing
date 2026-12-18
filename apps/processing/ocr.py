"""OCR for scans, through Tesseract.

Tesseract is optional at runtime: when the binary or the Python binding is
missing, extraction still succeeds and simply leaves the fields for review.
Nothing here raises on import, so a machine without OCR can still run the app.
"""
import io
import logging
import shutil

logger = logging.getLogger(__name__)

MAX_OCR_PAGES = 5
OCR_DPI = 200


class OcrUnavailable(RuntimeError):
    """Tesseract is not installed, so scans cannot be read."""


def _bindings():
    try:
        import pytesseract
        from PIL import Image
    except ImportError as exc:
        raise OcrUnavailable("pytesseract and Pillow are not installed.") from exc
    if shutil.which("tesseract") is None:
        raise OcrUnavailable("The tesseract binary is not on PATH.")
    return pytesseract, Image


def ocr_available():
    """True when scans can actually be read on this machine."""
    try:
        _bindings()
    except OcrUnavailable:
        return False
    return True


def ocr_image(raw):
    """Read text from an image file (PNG or JPEG)."""
    pytesseract, Image = _bindings()
    with Image.open(io.BytesIO(raw)) as image:
        return pytesseract.image_to_string(image)


def ocr_pdf(raw, max_pages=MAX_OCR_PAGES, dpi=OCR_DPI):
    """Render the first pages of a PDF and read them, for files with no text layer."""
    import pymupdf

    pytesseract, Image = _bindings()
    pages = []
    with pymupdf.open(stream=raw, filetype="pdf") as pdf:
        for index in range(min(max_pages, pdf.page_count)):
            pixmap = pdf[index].get_pixmap(dpi=dpi)
            with Image.open(io.BytesIO(pixmap.tobytes("png"))) as image:
                pages.append(pytesseract.image_to_string(image))
    return "\n".join(pages)
