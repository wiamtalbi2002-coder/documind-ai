"""Localisation des valeurs extraites sur l'image du document (surlignage dans l'aperçu).

- PDF natif : recherche directe du texte dans la page (PyMuPDF).
- Scan ou photo : OCR avec positions des mots (Tesseract), puis recherche de la suite de mots.
Une valeur introuvable n'est pas forcément fausse (l'IA a pu reformuler), mais mérite un coup d'œil.
"""
import io
import os
import re
import unicodedata

import pymupdf
import pytesseract
from PIL import Image, ImageDraw

OCR_LANG = "fra+eng"
if os.getenv("TESSERACT_CMD"):
    pytesseract.pytesseract.tesseract_cmd = os.getenv("TESSERACT_CMD")
MAX_WIDTH = 1000          # largeur maximale de l'aperçu, en pixels
SELECTED = (14, 165, 233)  # bleu ciel : champ choisi
OTHERS = (236, 72, 153)    # rose : autres champs


def _norm(text: str) -> str:
    text = unicodedata.normalize("NFKD", str(text))
    text = "".join(ch for ch in text if not unicodedata.combining(ch)).casefold()
    return re.sub(r"[^\w]", "", text)


def variants(value, field_type: str) -> list[str]:
    """Différentes écritures possibles d'une valeur (ex. 18480.0 -> « 18 480,00 », « 18480,00 »...)."""
    text = str(value).strip()
    found = {text}
    if field_type in ("amount", "int"):
        try:
            number = float(value)
        except (TypeError, ValueError):
            number = None
        if number is not None:
            whole, dec = f"{abs(number):.2f}".split(".")
            grouped = f"{int(whole):,}".replace(",", " ")
            found |= {f"{grouped},{dec}", f"{whole},{dec}", f"{whole}.{dec}", f"{grouped}.{dec}",
                      f"{int(whole):,}.{dec}"}
            if dec == "00":
                found |= {grouped, whole}
    return sorted((v for v in found if len(_norm(v)) >= 2), key=len, reverse=True)


def _render(page, zoom: float) -> Image.Image:
    pix = page.get_pixmap(matrix=pymupdf.Matrix(zoom, zoom))
    return Image.frombytes("RGB", (pix.width, pix.height), pix.samples)


def _native_boxes(page, values, zoom):
    boxes = {}
    for name, candidates in values.items():
        for candidate in candidates:
            rects = page.search_for(candidate)
            if rects:
                boxes[name] = [tuple(v * zoom for v in (r.x0, r.y0, r.x1, r.y1)) for r in rects[:3]]
                break
    return boxes


def _ocr_boxes(image, values):
    data = pytesseract.image_to_data(image, lang=OCR_LANG, output_type=pytesseract.Output.DICT)
    words = [(_norm(t), (l, tp, l + w, tp + h)) for t, l, tp, w, h in
             zip(data["text"], data["left"], data["top"], data["width"], data["height"]) if _norm(t)]
    tokens = [w for w, _ in words]
    boxes = {}
    for name, candidates in values.items():
        for candidate in candidates:
            target = _norm(candidate)
            for i in range(len(tokens)):           # suite de mots dont la concaténation = la valeur
                joined, j = "", i
                while j < len(tokens) and len(joined) < len(target):
                    joined += tokens[j]
                    j += 1
                if joined == target:
                    parts = [box for _, box in words[i:j]]
                    boxes[name] = [(min(b[0] for b in parts), min(b[1] for b in parts),
                                    max(b[2] for b in parts), max(b[3] for b in parts))]
                    break
            if name in boxes:
                break
    return boxes


def render_with_highlights(path: str, page_number: int, fields: dict, field_types: dict,
                           native: bool, selected: str | None = "all"):
    """Image PNG de la page avec les valeurs surlignées. Renvoie (png, nb_pages, trouvés, introuvables)."""
    with pymupdf.open(path) as document:
        count = document.page_count
        page = document[min(max(page_number, 1), count) - 1]
        zoom = min(110 / 72, MAX_WIDTH / page.rect.width)
        image = _render(page, zoom)
        wanted = {name: variants(value, field_types.get(name, "text"))
                  for name, value in (fields or {}).items() if value not in (None, "")}
        if selected in (None, "none") or not wanted:
            boxes = {}
        elif native and page.get_text().strip():
            boxes = _native_boxes(page, wanted, zoom)
        else:
            boxes = _ocr_boxes(image, wanted)

    overlay = Image.new("RGBA", image.size, (0, 0, 0, 0))
    draw = ImageDraw.Draw(overlay)
    for name, rects in boxes.items():
        is_selected = selected == name
        if selected not in ("all", name):
            continue
        color = SELECTED if is_selected else OTHERS
        for x0, y0, x1, y1 in rects:
            draw.rectangle((x0 - 3, y0 - 2, x1 + 3, y1 + 2), fill=color + (70 if is_selected else 45,),
                           outline=color + (255,), width=3 if is_selected else 2)
    result = Image.alpha_composite(image.convert("RGBA"), overlay).convert("RGB")

    buffer = io.BytesIO()
    result.save(buffer, format="PNG")
    found = sorted(boxes)
    missing = sorted(set(wanted) - set(boxes)) if selected not in (None, "none") else []
    return buffer.getvalue(), count, found, missing
