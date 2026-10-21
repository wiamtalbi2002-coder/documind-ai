import os
import time
from pathlib import Path

import pymupdf
import pytesseract
from dotenv import load_dotenv
from PIL import Image, ImageOps

load_dotenv(Path(__file__).resolve().parents[3] / ".env")

if os.getenv("TESSERACT_CMD"):
    pytesseract.pytesseract.tesseract_cmd = os.getenv("TESSERACT_CMD")

OCR_LANG = os.getenv("OCR_LANG", "fra+eng")
OCR_DPI = 300                 # résolution de rendu des pages scannées
MIN_TEXT_LENGTH = 20          # en dessous, on considère que le PDF est un scan
IMAGE_EXTENSIONS = {".png", ".jpg", ".jpeg", ".tif", ".tiff", ".bmp", ".webp"}


def _ocr_image(image: Image.Image) -> tuple[str, float]:
    """Lit une image avec Tesseract. Renvoie le texte et la confiance moyenne (0-100)."""
    image = ImageOps.exif_transpose(image).convert("L")  # remet à l'endroit + niveaux de gris
    data = pytesseract.image_to_data(image, lang=OCR_LANG, output_type=pytesseract.Output.DICT)

    lines: dict[tuple, list[str]] = {}
    confidences: list[float] = []
    for i, word in enumerate(data["text"]):
        if not word.strip():
            continue
        line_key = (data["block_num"][i], data["par_num"][i], data["line_num"][i])
        lines.setdefault(line_key, []).append(word)
        conf = float(data["conf"][i])
        if conf >= 0:
            confidences.append(conf)

    text = "\n".join(" ".join(words) for words in lines.values())
    mean_conf = sum(confidences) / len(confidences) if confidences else 0.0
    return text.strip(), mean_conf


def _page_to_image(page) -> Image.Image:
    """Convertit une page PDF en image pour l'OCR."""
    pix = page.get_pixmap(dpi=OCR_DPI)
    return Image.frombytes("RGB", (pix.width, pix.height), pix.samples)


def extract_text(file_path: str) -> dict:
    """Extrait le texte d'un PDF (natif ou scanné) ou d'une image."""
    start = time.perf_counter()
    ext = Path(file_path).suffix.lower()
    confidence = None

    if ext in IMAGE_EXTENSIONS:
        with Image.open(file_path) as img:
            text, confidence = _ocr_image(img)
        page_count, method = 1, "ocr"
    else:
        with pymupdf.open(file_path) as doc:
            page_count = doc.page_count
            text = "\n".join(page.get_text() for page in doc).strip()
            method = "native"

            if len(text) < MIN_TEXT_LENGTH:
                texts, confs = [], []
                for page in doc:
                    page_text, page_conf = _ocr_image(_page_to_image(page))
                    texts.append(page_text)
                    confs.append(page_conf)
                text = "\n\n".join(texts).strip()
                confidence = sum(confs) / len(confs) if confs else 0.0
                method = "ocr"

    return {
        "text": text,
        "page_count": page_count,
        "method": method,
        "ocr_confidence": round(confidence, 1) if confidence is not None else None,
        "duration_ms": int((time.perf_counter() - start) * 1000),
    }
