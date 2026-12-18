"""Détection des doublons : deux fichiers identiques (même empreinte SHA-256) sont le même document.

- À l'import, un fichier déjà connu n'est pas ré-analysé : on réutilise l'analyse de l'original
  (aucun appel à l'IA) et le document est marqué « doublon de #N ».
- Les doublons sont ignorés par l'assistant (listes, comptages, sommes) et ne sont pas indexés.
- Au démarrage de l'API, les documents importés avant cette fonctionnalité sont vérifiés.
"""
import hashlib
from pathlib import Path

from sqlalchemy import delete, select
from sqlalchemy.orm import Session

from app.models.chunk import DocumentChunk
from app.models.document import Document

# Résultats d'analyse recopiés de l'original vers son doublon
COPIED = ["page_count", "extracted_text", "extraction_method", "ocr_confidence", "category",
          "category_confidence", "category_reason", "classification_method", "classification_time_ms",
          "fields", "field_checks", "extraction_status", "extraction_error", "extraction_time_ms", "llm_model"]


def sha256_bytes(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def sha256_file(path: str | Path) -> str | None:
    path = Path(path)
    if not path.exists():
        return None
    digest = hashlib.sha256()
    with path.open("rb") as f:
        for block in iter(lambda: f.read(1 << 20), b""):
            digest.update(block)
    return digest.hexdigest()


def find_original(db: Session, file_hash: str, exclude_id: int | None = None,
                  owner_id: int | None = None) -> Document | None:
    """Le plus ancien document (non doublon) ayant la même empreinte, chez le même propriétaire
    (un utilisateur n'apprend jamais qu'un autre a importé le même fichier)."""
    query = select(Document).where(Document.file_hash == file_hash, Document.duplicate_of.is_(None),
                                   Document.owner_id.is_(None) if owner_id is None else Document.owner_id == owner_id)
    if exclude_id is not None:
        query = query.where(Document.id != exclude_id)
    return db.scalars(query.order_by(Document.id).limit(1)).first()


def copy_analysis(original: Document, doc: Document) -> None:
    for name in COPIED:
        value = getattr(original, name)
        setattr(doc, name, dict(value) if isinstance(value, dict) else list(value) if isinstance(value, list) else value)
    doc.status = "extracted" if original.status == "validated" else original.status
    doc.duplicate_of = original.id


def drop_chunks(db: Session, document_id: int) -> None:
    db.execute(delete(DocumentChunk).where(DocumentChunk.document_id == document_id))


def backfill(db: Session) -> int:
    """Calcule les empreintes manquantes et marque les doublons existants. Renvoie le nombre de doublons trouvés."""
    for doc in db.scalars(select(Document).where(Document.file_hash.is_(None))).all():
        doc.file_hash = sha256_file(doc.file_path)
    db.flush()
    found = 0
    first_by_hash = {}
    for doc in db.scalars(select(Document).where(Document.file_hash.isnot(None)).order_by(Document.id)).all():
        original_id = first_by_hash.setdefault((doc.owner_id, doc.file_hash), doc.id)
        if original_id != doc.id and doc.duplicate_of is None:
            doc.duplicate_of = original_id
            drop_chunks(db, doc.id)
            found += 1
    db.commit()
    return found


def promote_after_delete(db: Session, deleted_id: int) -> Document | None:
    """Quand un original est supprimé, son plus ancien doublon devient l'original des autres."""
    copies = db.scalars(select(Document).where(Document.duplicate_of == deleted_id).order_by(Document.id)).all()
    if not copies:
        return None
    new_original, others = copies[0], copies[1:]
    new_original.duplicate_of = None
    for doc in others:
        doc.duplicate_of = new_original.id
    return new_original
