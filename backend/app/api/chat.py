from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, Field
from sqlalchemy import exists, func, select
from sqlalchemy.orm import Session

from app.db import get_db
from app.models.chunk import DocumentChunk
from app.models.document import Document
from app.services import rag

router = APIRouter(prefix="/chat", tags=["assistant"])


class Message(BaseModel):
    role: str = Field(pattern="^(user|assistant)$")
    content: str = Field(max_length=4000)


class Question(BaseModel):
    question: str = Field(min_length=2, max_length=500)
    history: list[Message] = Field(default_factory=list, max_length=12)   # derniers échanges


def _not_indexed():
    has_chunks = exists(select(DocumentChunk.id).where(DocumentChunk.document_id == Document.id))
    return select(Document).where(Document.extracted_text.isnot(None), Document.extracted_text != "", ~has_chunks,
                                 Document.duplicate_of.is_(None))


@router.post("")
def ask_question(payload: Question, db: Session = Depends(get_db)):
    """Répond à une question sur les documents, en citant les documents utilisés."""
    try:
        return rag.ask(db, payload.question, [m.model_dump() for m in payload.history])
    except Exception as exc:
        raise HTTPException(503, f"Assistant indisponible : {str(exc)[:200]}")


@router.get("/status")
def index_status(db: Session = Depends(get_db)):
    """Nombre de documents lisibles et nombre de documents indexés pour l'assistant."""
    readable = db.scalar(select(func.count(Document.id)).where(Document.duplicate_of.is_(None), Document.extracted_text.isnot(None),
                                                               Document.extracted_text != ""))
    indexed = db.scalar(select(func.count(func.distinct(DocumentChunk.document_id))))
    return {"documents": readable, "indexed": indexed}


@router.post("/reindex")
def reindex(limit: int = 50, force: bool = False, db: Session = Depends(get_db)):
    """Indexe les documents qui ne le sont pas encore (ou tous si force=true)."""
    query = (select(Document).where(Document.extracted_text.isnot(None), Document.extracted_text != "",
                                Document.duplicate_of.is_(None))
             if force else _not_indexed())
    docs = db.scalars(query.order_by(Document.id).limit(limit)).all()
    indexed, failed = [], []
    for doc in docs:
        try:
            rag.index_document(db, doc)
            indexed.append(doc.id)
        except Exception as exc:
            db.rollback()
            failed.append({"document_id": doc.id, "error": str(exc)[:150]})
            if "RESOURCE_EXHAUSTED" in str(exc) or "API_KEY" in str(exc):
                break   # quota épuisé ou clé absente : inutile d'insister
    remaining = db.scalar(select(func.count()).select_from(_not_indexed().subquery()))
    return {"indexed": indexed, "failed": failed, "remaining": remaining}