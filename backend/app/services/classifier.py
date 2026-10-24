import re
import time

from pydantic import BaseModel

from app.categories import CATEGORIES, CategoryKey
from app.services.llm import PRIMARY_MODEL, generate_json

MODEL = PRIMARY_MODEL     # modèle principal (utilisé aussi par le script d'évaluation)
MAX_CHARS = 6000          # on n'envoie que le début du document : suffisant pour le classer


class ClassificationResult(BaseModel):
    """Format de réponse imposé à Gemini (la liste des catégories vient du catalogue)."""
    category: CategoryKey
    confidence: float
    reason: str


CATEGORY_LIST = "\n".join(f"- {c.key} : {c.description}" for c in CATEGORIES)

PROMPT = """Tu es un assistant spécialisé dans l'analyse de documents administratifs (contexte marocain et francophone).

Classe le document ci-dessous dans UNE seule catégorie parmi :
{categories}

Réponds avec :
- category : la catégorie (exactement l'un des identifiants ci-dessus)
- confidence : ta confiance entre 0 et 1
- reason : une phrase courte en français qui justifie ton choix

Le document peut être en français, en anglais, en espagnol ou en arabe, et contenir des erreurs d'OCR.
Texte du document entre les balises :
<<<DEBUT>>>
{text}
<<<FIN>>>
"""


# ---------- Méthode 1 : mots-clés (référence + secours) ----------
def classify_with_keywords(text: str) -> dict:
    lowered = text.lower()
    scores = {
        c.key: sum(len(re.findall(rf"(?<!\w){re.escape(k)}(?!\w)", lowered)) for k in c.keywords)
        for c in CATEGORIES if c.keywords
    }
    total = sum(scores.values())
    if total == 0:
        return {"category": "autre", "confidence": 0.0, "reason": "Aucun mot-clé reconnu", "method": "keywords"}
    best = max(scores, key=scores.get)
    found = {k: v for k, v in scores.items() if v}
    return {
        "category": best,
        "confidence": round(scores[best] / total, 2),
        "reason": f"Mots-clés trouvés : {found}",
        "method": "keywords",
    }


# ---------- Méthode 2 : LLM (Gemini, avec modèles de secours) ----------
def classify_with_llm(text: str) -> dict:
    prompt = PROMPT.format(categories=CATEGORY_LIST, text=text[:MAX_CHARS])
    answer = generate_json(prompt, ClassificationResult)
    result = answer["data"]
    return {
        "category": result.category,
        "confidence": round(min(max(result.confidence, 0.0), 1.0), 2),
        "reason": result.reason,
        "method": "llm",
        "model": answer["model"],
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
            result["reason"] += f" (IA indisponible : {str(exc)[:120]})"

    result["duration_ms"] = int((time.perf_counter() - start) * 1000)
    return result