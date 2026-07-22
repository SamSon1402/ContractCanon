"""Document ingestion.

Native-text PDFs are read directly; scanned PDFs fall back to OCR. The OCR body
is behind an optional dependency (`pip install contractcanon[ocr]`) and is left
as a thin, clearly-marked integration seam — the pipeline treats its output the
same as any other text.
"""
from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path


@dataclass(frozen=True)
class RawDocument:
    text: str
    source: str
    ocr_used: bool = False


def load(path: str | Path) -> RawDocument:
    p = Path(path)
    if p.suffix.lower() == ".pdf":
        return _load_pdf(p)
    if p.suffix.lower() in {".txt", ".md"}:
        return RawDocument(text=p.read_text(encoding="utf-8"), source=str(p))
    raise ValueError(f"unsupported document type: {p.suffix}")


def _load_pdf(p: Path) -> RawDocument:
    import pdfplumber

    with pdfplumber.open(p) as pdf:
        pages = [page.extract_text() or "" for page in pdf.pages]
    text = "\n".join(pages).strip()

    # Heuristic: a rate card with almost no extractable text is a scan -> OCR.
    if len(text) < 40:
        return _ocr_pdf(p)
    return RawDocument(text=text, source=str(p))


def _ocr_pdf(p: Path) -> RawDocument:  # pragma: no cover - optional dependency
    """OCR seam. Requires the 'ocr' extra (pytesseract + pdf2image + poppler)."""
    try:
        import pytesseract
        from pdf2image import convert_from_path
    except ImportError as exc:
        raise RuntimeError(
            "scanned PDF detected but OCR extra not installed: pip install 'contractcanon[ocr]'"
        ) from exc
    text = "\n".join(pytesseract.image_to_string(img, lang="eng+fra")
                     for img in convert_from_path(str(p)))
    return RawDocument(text=text.strip(), source=str(p), ocr_used=True)
