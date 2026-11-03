"""OCR engines and image preprocessing for scanned pages."""

from qurylys.document_processing.ocr.base import (
    OcrEngine,
    OcrError,
    OcrFailedError,
    OcrLine,
    OcrPage,
    OcrTimeoutError,
    OcrUnavailableError,
    OcrWord,
)
from qurylys.document_processing.ocr.tesseract import TesseractCli

__all__ = [
    "OcrEngine",
    "OcrError",
    "OcrFailedError",
    "OcrLine",
    "OcrPage",
    "OcrTimeoutError",
    "OcrUnavailableError",
    "OcrWord",
    "TesseractCli",
]
