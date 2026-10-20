import time

import pymupdf

# En dessous de ce nombre de caractères, on considère que le PDF est un scan
MIN_TEXT_LENGTH = 20


def extract_text_from_pdf(file_path: str) -> dict:
    """Extrait le texte d'un PDF natif (non scanné)."""
    start = time.perf_counter()

    with pymupdf.open(file_path) as doc:
        page_count = doc.page_count
        text = "\n".join(page.get_text() for page in doc).strip()

    method = "native" if len(text) >= MIN_TEXT_LENGTH else "needs_ocr"

    return {
        "text": text,
        "page_count": page_count,
        "method": method,
        "duration_ms": int((time.perf_counter() - start) * 1000),
    }
