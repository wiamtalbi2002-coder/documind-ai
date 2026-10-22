"""Appel robuste à Gemini : délai maximal, modèles de secours, réponse JSON validée.

Si le modèle principal est surchargé (503), trop lent (504 / délai dépassé) ou
a épuisé son quota (429), on essaie automatiquement le modèle suivant.
"""
import os
import time
from pathlib import Path

from dotenv import load_dotenv
from google import genai
from google.genai import errors, types

load_dotenv(Path(__file__).resolve().parents[3] / ".env")

PRIMARY_MODEL = os.getenv("GEMINI_MODEL", "gemini-flash-lite-latest")
FALLBACK_MODELS = [m.strip() for m in os.getenv("GEMINI_FALLBACK_MODELS", "").split(",") if m.strip()]
MODELS = [PRIMARY_MODEL] + [m for m in FALLBACK_MODELS if m != PRIMARY_MODEL]
TIMEOUT_S = int(os.getenv("LLM_TIMEOUT_S", "30"))
THINKING_LEVEL = os.getenv("GEMINI_THINKING_LEVEL", "low")

_api_key = os.getenv("GEMINI_API_KEY")
_client = genai.Client(api_key=_api_key) if _api_key else None


class LLMUnavailable(Exception):
    """Aucun modèle n'a pu répondre."""


def _config(schema, with_thinking: bool) -> types.GenerateContentConfig:
    return types.GenerateContentConfig(
        response_mime_type="application/json",
        response_schema=schema,
        thinking_config=types.ThinkingConfig(thinking_level=THINKING_LEVEL) if with_thinking else None,
        # un seul essai par modèle : c'est nous qui gérons les secours, pas d'attente cachée
        http_options=types.HttpOptions(timeout=TIMEOUT_S * 1000, retry_options=types.HttpRetryOptions(attempts=1)),
    )


def generate_json(prompt: str, schema) -> dict:
    """Envoie le prompt et renvoie {"data": objet Pydantic, "model": modèle utilisé, "attempts": [...]}."""
    if _client is None:
        raise LLMUnavailable("GEMINI_API_KEY manquante dans .env")

    attempts = []
    for model in MODELS:
        with_thinking = True
        for _ in range(2):  # 2e passage seulement si le niveau de réflexion est refusé
            start = time.perf_counter()
            try:
                response = _client.models.generate_content(
                    model=model, contents=prompt, config=_config(schema, with_thinking)
                )
                data = response.parsed or schema.model_validate_json(response.text)
                attempts.append({"model": model, "ok": True, "ms": int((time.perf_counter() - start) * 1000)})
                return {"data": data, "model": model, "attempts": attempts}
            except errors.ClientError as exc:
                elapsed = int((time.perf_counter() - start) * 1000)
                if exc.code == 400 and "thinking" in str(exc).lower() and with_thinking:
                    with_thinking = False  # ce modèle n'accepte pas ce niveau : on réessaie sans
                    continue
                attempts.append({"model": model, "ok": False, "ms": elapsed, "error": f"{exc.code} {exc.status}"})
                if exc.code != 429:  # erreur de notre requête : inutile d'essayer un autre modèle
                    raise LLMUnavailable(f"{exc.code} {exc.status}") from exc
                break  # quota épuisé : modèle suivant
            except Exception as exc:  # 5xx, délai dépassé, coupure réseau...
                attempts.append({"model": model, "ok": False, "ms": int((time.perf_counter() - start) * 1000),
                                 "error": exc.__class__.__name__ + (f" {exc.code}" if hasattr(exc, "code") else "")})
                break  # modèle suivant

    raise LLMUnavailable("Aucun modèle disponible : " + " | ".join(f"{a['model']} ({a['error']})" for a in attempts))
