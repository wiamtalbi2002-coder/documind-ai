import os
import re
import time
from pathlib import Path
from typing import Literal

from dotenv import load_dotenv
from google import genai
from google.genai import types
from pydantic import BaseModel

load_dotenv(Path(__file__).resolve().parents[3] / ".env")

MODEL = os.getenv("GEMINI_MODEL", "gemini-flash-latest")
MAX_CHARS = 6000  # on n'envoie que le début du document : suffisant pour le classer

_api_key = os.getenv("GEMINI_API_KEY")
_client = genai.Client(api_key=_api_key) if _api_key else None


class ClassificationResult(BaseModel):
    """Format de réponse imposé à Gemini."""
    category: Literal["facture", "attestation", "formulaire", "autre"]
    confidence: float
    reason: str


PROMPT = """Tu es un assistant spécialisé dans l'analyse de documents administratifs (contexte marocain et francophone).

Classe le document ci-dessous dans UNE seule catégorie :
- facture : demande de paiement émise par un fournisseur (numéro de facture, montants HT, TVA, TTC, ICE...)
- attestation : document qui certifie un fait (attestation de travail, de scolarité, de stage, de salaire...)
- formulaire : document comportant des champs à remplir (demande, inscription, déclaration...)
- autre : tout le reste (cours, rapport, article, CV...)

Réponds avec :
- category : la catégorie
- confidence : ta confiance entre 0 et 1
- reason : une phrase courte en français qui justifie ton choix

Le texte peut contenir des erreurs d'OCR. Texte du document entre les balises :
<<<DEBUT>>>
{text}
<<<FIN>>>
"""

# ---------- Méthode 1 : mots-clés (référence + secours) ----------
KEYWORDS = {
    "facture": ["facture", "montant ht", "tva", "ttc", "total à payer", "ice", "net à payer", "invoice"],
    "attestation": ["attestation", "atteste", "certifie", "certificat", "pour servir et valoir", "soussigné"],
    "formulaire": ["formulaire", "à remplir", "cochez", "signature du demandeur", "date de naissance", "demande de"],
}


def classify_with_keywords(text: str) -> dict:
    lowered = text.lower()
    scores = {
        category: sum(len(re.findall(rf"\b{re.escape(k)}\b", lowered)) for k in words)
        for category, words in KEYWORDS.items()
    }
    total = sum(scores.values())
    if total == 0:
        return {"category": "autre", "confidence": 0.0, "reason": "Aucun mot-clé reconnu", "method": "keywords"}
    best = max(scores, key=scores.get)
    return {
        "category": best,
        "confidence": round(scores[best] / total, 2),
        "reason": f"Mots-clés trouvés : {scores}",
        "method": "keywords",
    }


# ---------- Méthode 2 : LLM (Gemini) ----------
def classify_with_llm(text: str) -> dict:
    if _client is None:
        raise RuntimeError("GEMINI_API_KEY manquante dans .env")

    response = _client.models.generate_content(
        model=MODEL,
        contents=PROMPT.format(text=text[:MAX_CHARS]),
        config=types.GenerateContentConfig(
            response_mime_type="application/json",
            response_schema=ClassificationResult,
            thinking_config=types.ThinkingConfig(thinking_level="low"),
        ),
    )
    result = response.parsed or ClassificationResult.model_validate_json(response.text)
    return {
        "category": result.category,
        "confidence": round(min(max(result.confidence, 0.0), 1.0), 2),
        "reason": result.reason,
        "method": "llm",
    }


# ---------- Point d'entrée ----------
def classify(text: str) -> dict:
    """Classe un document : LLM d'abord, mots-clés en secours."""
    start = time.perf_counter()

    if not text or not text.strip():
        result = {"category": "autre", "confidence": 0.0, "reason": "Document sans texte", "method": "none"}
    else:
        try:
            result = classify_with_llm(text)
        except Exception as exc:
            result = classify_with_keywords(text)
            result["method"] = "keywords_fallback"
            result["reason"] += f" (IA indisponible : {exc.__class__.__name__})"

    result["duration_ms"] = int((time.perf_counter() - start) * 1000)
    return result


