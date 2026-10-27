"""Apprentissage à partir des vérifications humaines (few-shot learning).

Les documents validés par un utilisateur deviennent des exemples, et ses corrections
deviennent des conventions à respecter : on les ajoute au prompt d'extraction des
documents suivants du même type. L'IA s'améliore ainsi sans réentraînement.
Par confidentialité, rien n'est réutilisé pour les catégories sensibles.
"""
import json

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.categories import BY_KEY
from app.models.correction import Correction
from app.models.document import Document

MAX_EXAMPLES = 2
MAX_CORRECTIONS = 8
EXAMPLE_CHARS = 1500


def is_allowed(category: str) -> bool:
    cat = BY_KEY.get(category)
    return bool(cat and cat.fields and not cat.sensitive)


def validated_examples(db: Session, category: str, exclude_id: int | None = None) -> list[dict]:
    """Les derniers documents validés de cette catégorie (texte + valeurs validées)."""
    query = (select(Document)
             .where(Document.category == category, Document.status == "validated",
                    Document.extracted_text.isnot(None))
             .order_by(Document.id.desc()).limit(MAX_EXAMPLES + 1))
    docs = [d for d in db.scalars(query).all() if d.id != exclude_id][:MAX_EXAMPLES]
    return [{"text": d.extracted_text[:EXAMPLE_CHARS], "fields": d.fields or {}} for d in docs]


def recent_corrections(db: Session, category: str) -> list[tuple]:
    """Les dernières corrections humaines (champ, ancienne valeur, nouvelle valeur), sans doublon."""
    rows = db.execute(
        select(Correction.field, Correction.old_value, Correction.new_value)
        .join(Document, Document.id == Correction.document_id)
        .where(Document.category == category)
        .order_by(Correction.id.desc()).limit(50)
    ).all()
    seen, result = set(), []
    for field, old, new in rows:
        key = (field, json.dumps(old, ensure_ascii=False, default=str), json.dumps(new, ensure_ascii=False, default=str))
        if key not in seen and new not in (None, ""):
            seen.add(key)
            result.append((field, old, new))
        if len(result) == MAX_CORRECTIONS:
            break
    return result


def guidance_text(category: str, examples: list[dict], corrections: list[tuple]) -> str:
    """Bloc de texte ajouté au prompt d'extraction (vide s'il n'y a rien à apprendre)."""
    if not is_allowed(category) or (not examples and not corrections):
        return ""
    labels = {f.name: f.label for f in BY_KEY[category].fields}
    parts = ["Apprentissage à partir des vérifications humaines (respecte les mêmes conventions) :"]
    for i, example in enumerate(examples, 1):
        values = {k: v for k, v in example["fields"].items() if k in labels}
        parts.append(f"--- Exemple validé n°{i} ---\nTexte :\n{example['text']}\n"
                     f"Valeurs validées : {json.dumps(values, ensure_ascii=False, default=str)}")
    if corrections:
        parts.append("Corrections déjà faites par les utilisateurs sur ce type de document :")
        parts += [f"- {labels.get(f, f)} : « {old} » corrigé en « {new} »" for f, old, new in corrections]
    return "\n".join(parts) + "\n"


def build_guidance(db: Session, category: str, exclude_id: int | None = None) -> tuple[str, int, int]:
    """Renvoie (texte à ajouter au prompt, nombre d'exemples, nombre de corrections)."""
    if not is_allowed(category):
        return "", 0, 0
    examples = validated_examples(db, category, exclude_id)
    corrections = recent_corrections(db, category)
    return guidance_text(category, examples, corrections), len(examples), len(corrections)
