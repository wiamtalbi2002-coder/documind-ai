"""Mesure le temps de réponse de Gemini pour l'extraction selon le niveau de réflexion.

Usage (depuis la racine du projet) :
    python evaluation\test_latence.py
"""
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "backend"))

from google.genai import types  # noqa: E402

from app.services import extractor  # noqa: E402
from app.services.text_extractor import extract_text  # noqa: E402

text = extract_text(str(ROOT / "data" / "samples" / "facture_01.pdf"))["text"]
prompt = extractor.PROMPT.format(category="facture", guide=extractor.FIELD_GUIDE["facture"], text=text)
print(f"Modèle : {extractor.MODEL}\n")

for level in ["minimal", "low", "minimal", "low"]:
    start = time.perf_counter()
    try:
        response = extractor._client.models.generate_content(
            model=extractor.MODEL,
            contents=prompt,
            config=types.GenerateContentConfig(
                response_mime_type="application/json",
                response_schema=extractor.FactureFields,
                thinking_config=types.ThinkingConfig(thinking_level=level),
                http_options=types.HttpOptions(timeout=60_000, retry_options=types.HttpRetryOptions(attempts=1)),
            ),
        )
        usage = response.usage_metadata
        thoughts = getattr(usage, "thoughts_token_count", None) or 0
        print(f"{level:<8} {int((time.perf_counter() - start) * 1000):>6} ms   jetons de réflexion : {thoughts}")
    except Exception as exc:
        print(f"{level:<8} ERREUR après {int((time.perf_counter() - start) * 1000)} ms : {exc.__class__.__name__} {str(exc)[:150]}")
    time.sleep(5)
