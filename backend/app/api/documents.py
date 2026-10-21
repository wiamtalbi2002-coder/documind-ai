import shutil
import uuid
from datetime import datetime
from pathlib import Path

from fastapi import APIRouter, Depends, File, HTTPException, UploadFile
from pydantic import BaseModel, ConfigDict
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.db import get_db
from app.models.document import Document
from app.services.classifier import classify
from app.services.text_extractor import IMAGE_EXTENSIONS, extract_text

# Dossier de stockage des fichiers : documind-ai/uploads (ignoré par Git)
UPLOAD_DIR = Path(__file__).resolve().parents[3] / "uploads"
UPLOAD_DIR.mkdir(exist_ok=True)

ALLOWED_EXTENSIONS = {".pdf"} | IMAGE_EXTENSIONS

router = APIRouter(prefix="/documents", tags=["documents"])


class DocumentOut(BaseModel):
    """Ce que l'API renvoie pour un document."""
    model_config = ConfigDict(from_attributes=True)

    id: int
    filename: str
    content_type: str | None
    page_count: int | None
    extraction_method: str | None
    ocr_confidence: float | None
    category: str | None
    category_confidence: float | None
    category_reason: str | None
    classification_method: str | None
    classification_time_ms: int | None
    status: str
    processing_time_ms: int | None
    created_at: datetime
    extracted_text: str | None


@router.post("", response_model=DocumentOut, status_code=201)
def upload_document(file: UploadFile = File(...), db: Session = Depends(get_db)):
    """Importe un document (PDF ou image), extrait son texte, le classe et l'enregistre."""
    ext = Path(file.filename).suffix.lower()
    if ext not in ALLOWED_EXTENSIONS:
        accepted = ", ".join(sorted(ALLOWED_EXTENSIONS))
        raise HTTPException(400, f"Format non supporté : {ext}. Formats acceptés : {accepted}")

    # Nom unique pour éviter d'écraser un fichier existant
    stored_path = UPLOAD_DIR / f"{uuid.uuid4().hex}{ext}"
    with stored_path.open("wb") as f:
        shutil.copyfileobj(file.file, f)

    # 1. Extraction du texte (natif ou OCR)
    try:
        extraction = extract_text(str(stored_path))
    except Exception as exc:
        stored_path.unlink(missing_ok=True)
        raise HTTPException(422, f"Impossible de lire ce fichier : {exc}")

    # 2. Classification (LLM, avec secours par mots-clés)
    classification = classify(extraction["text"])

    doc = Document(
        filename=file.filename,
        file_path=str(stored_path),
        content_type=file.content_type,
        page_count=extraction["page_count"],
        extracted_text=extraction["text"],
        extraction_method=extraction["method"],
        ocr_confidence=extraction["ocr_confidence"],
        category=classification["category"],
        category_confidence=classification["confidence"],
        category_reason=classification["reason"],
        classification_method=classification["method"],
        classification_time_ms=classification["duration_ms"],
        status="classified" if extraction["text"] else "empty",
        processing_time_ms=extraction["duration_ms"] + classification["duration_ms"],
    )
    db.add(doc)
    db.commit()
    db.refresh(doc)
    return doc


@router.get("", response_model=list[DocumentOut])
def list_documents(db: Session = Depends(get_db)):
    """Historique des documents traités, du plus récent au plus ancien."""
    return db.scalars(select(Document).order_by(Document.created_at.desc())).all()


@router.get("/{document_id}", response_model=DocumentOut)
def get_document(document_id: int, db: Session = Depends(get_db)):
    """Renvoie un document par son identifiant."""
    doc = db.get(Document, document_id)
    if doc is None:
        raise HTTPException(404, "Document introuvable")
    return doc
