import time

from app.categories import BY_KEY, SCHEMAS, validate  # noqa: F401 - SCHEMAS et validate réexportés pour l'API
from app.services.llm import generate_json

MAX_CHARS = 8000

PROMPT = """Tu extrais des informations d'un document de type « {label} » (contexte marocain et francophone).

Règles :
- Recopie les valeurs telles qu'elles apparaissent dans le document. N'invente jamais rien.
- Si une information est absente ou illisible, mets null.
- Dates au format JJ/MM/AAAA.
- Montants : nombres décimaux, sans devise ni espace (exemple : 1574.0).
- Le texte peut contenir des erreurs d'OCR : corrige seulement les erreurs évidentes.
- Respecte strictement les consignes de confidentialité indiquées pour certains champs.

Champs à extraire :
{guide}

{guidance}
Texte du document entre les balises :
<<<DEBUT>>>
{text}
<<<FIN>>>
"""


def extract_fields(text: str, category: str, guidance: str = "") -> dict:
    """Extrait les champs importants selon la catégorie du document (décrite dans le catalogue)."""
    start = time.perf_counter()
    result = {"category": category, "fields": {}, "checks": [], "missing": [], "method": "none", "error": ""}

    schema = SCHEMAS.get(category)
    if schema is None or not text or not text.strip():
        result["duration_ms"] = 0
        return result  # « autre » ou document vide : rien à extraire

    cat = BY_KEY[category]
    guide = "\n".join(f"- {f.name} : {f.hint}" for f in cat.fields)
    try:
        answer = generate_json(PROMPT.format(label=cat.label, guide=guide, guidance=guidance, text=text[:MAX_CHARS]), schema)
        fields = answer["data"].model_dump()
        result["fields"] = fields
        result["missing"] = [k for k, v in fields.items() if v in (None, "")]
        result["checks"] = validate(category, fields)
        result["method"] = "llm"
        result["model"] = answer["model"]
    except Exception as exc:
        result.update(method="error", error=str(exc)[:300])

    result["duration_ms"] = int((time.perf_counter() - start) * 1000)
    return result