from collections import Counter
from statistics import median

from fastapi import APIRouter, Depends
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.db import get_db
from app.models.correction import Correction
from app.models.document import Document
from app.models.user import User
from app.security import any_user, visible

router = APIRouter(prefix="/stats", tags=["stats"])


def _avg(values):
    values = [v for v in values if v is not None]
    return round(sum(values) / len(values), 1) if values else None


def _median(values):
    values = [v for v in values if v is not None]
    return round(median(values), 1) if values else None


@router.get("")
def get_stats(user: User = Depends(any_user), db: Session = Depends(get_db)):
    """Indicateurs d'utilisation calculés sur les documents visibles par l'utilisateur."""
    docs = db.scalars(visible(select(Document), user)).all()
    corrections = db.scalars(visible(select(Correction).join(Document, Document.id == Correction.document_id),
                                     user)).all()
    total = len(docs)
    if total == 0:
        return {"total_documents": 0}

    with_fields = [d for d in docs if d.fields]
    fields_extracted = sum(sum(v not in (None, "") for v in d.fields.values()) for d in with_fields)
    corrected_fields = {(c.document_id, c.field) for c in corrections}
    classified = [d for d in docs if d.classification_method not in (None, "none")]
    needs_attention = [
        d for d in docs
        if d.status in ("extraction_failed", "empty") or any(not c["ok"] for c in (d.field_checks or []))
    ]

    # Temps moyen de chaque étape (en secondes)
    reading_ms = [
        (d.processing_time_ms or 0) - (d.classification_time_ms or 0) - (d.extraction_time_ms or 0)
        for d in docs if d.processing_time_ms is not None
    ]
    per_day = Counter(d.created_at.date().isoformat() for d in docs if d.created_at)

    return {
        "total_documents": total,
        "documents_validated": sum(d.status == "validated" for d in docs),
        "documents_with_fields": len(with_fields),
        "documents_needing_attention": len(needs_attention),
        "by_category": dict(Counter(d.category or "non classé" for d in docs)),
        "by_status": dict(Counter(d.status for d in docs)),
        "by_reading_method": dict(Counter(d.extraction_method or "—" for d in docs)),
        "by_classification_method": dict(Counter(d.classification_method or "—" for d in docs)),
        "by_llm_model": dict(Counter(d.llm_model for d in docs if d.llm_model)),
        "ai_fallback_rate": round(
            sum(d.classification_method == "keywords_fallback" for d in classified) / len(classified), 3
        ) if classified else None,
        "fields_extracted": fields_extracted,
        "fields_corrected": len(corrected_fields),
        "correction_rate": round(len(corrected_fields) / fields_extracted, 3) if fields_extracted else None,
        "corrections_total": len(corrections),
        "avg_ocr_confidence": _avg([d.ocr_confidence for d in docs if d.extraction_method == "ocr"]),
        "avg_time_s": {
            "lecture": _avg([ms / 1000 for ms in reading_ms]),
            "classification": _avg([(d.classification_time_ms or 0) / 1000 for d in classified]),
            "extraction": _avg([d.extraction_time_ms / 1000 for d in with_fields if d.extraction_time_ms]),
            "total": _avg([d.processing_time_ms / 1000 for d in docs if d.processing_time_ms]),
        },
        "median_total_time_s": _median([d.processing_time_ms / 1000 for d in docs if d.processing_time_ms]),
        "documents_per_day": dict(sorted(per_day.items())),
    }
