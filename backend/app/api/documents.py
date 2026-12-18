import csv
import io
import json
import shutil
import time
import uuid
from datetime import datetime
from pathlib import Path
from typing import Any, Literal

from fastapi import APIRouter, Depends, File, HTTPException, Request, UploadFile
from fastapi.responses import Response
import pymupdf
from pydantic import BaseModel, ConfigDict
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.db import get_db
from app.models.correction import Correction
from app.models.document import Document
from app.models.user import User
from app.security import any_user, audit, can_edit, can_upload, get_document_for, require_roles, visible
from app.services import duplicates, feedback, rag
from app.categories import BY_KEY
from app.services.locate import render_with_highlights
from app.services.classifier import classify
from app.services.extractor import SCHEMAS, extract_fields, validate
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
    fields: dict | None
    field_checks: list | None
    extraction_status: str | None
    extraction_error: str | None
    extraction_time_ms: int | None
    llm_model: str | None
    status: str
    processing_time_ms: int | None
    created_at: datetime
    extracted_text: str | None
    duplicate_of: int | None = None
    owner_id: int | None = None


class FieldsUpdate(BaseModel):
    """Corrections envoyées par l'utilisateur."""
    fields: dict[str, Any]
    validate_document: bool = False   # True = l'utilisateur a tout vérifié


def _apply_extraction(doc: Document, db: Session | None = None) -> None:
    """Lance (ou relance) l'extraction des champs et met le document à jour."""
    if doc.category not in SCHEMAS or not doc.extracted_text:
        doc.extraction_status = "none"
        return
    guidance = feedback.build_guidance(db, doc.category, exclude_id=doc.id)[0] if db is not None else ""
    result = extract_fields(doc.extracted_text, doc.category, guidance)
    doc.fields = result["fields"] or None
    doc.field_checks = result["checks"] or None
    doc.extraction_status = result["method"]
    doc.extraction_error = result["error"] or None
    doc.extraction_time_ms = result["duration_ms"]
    doc.llm_model = result.get("model")
    doc.status = "extracted" if result["method"] == "llm" else "extraction_failed"



def _index_for_chat(db: Session, doc: Document) -> None:
    """Indexe le document pour l'assistant ; un échec n'empêche jamais l'import."""
    if not doc.extracted_text:
        return
    try:
        rag.index_document(db, doc)
    except Exception:
        db.rollback()


@router.post("", response_model=DocumentOut, status_code=201)
def upload_document(request: Request, file: UploadFile = File(...), user: User = Depends(can_upload),
                    db: Session = Depends(get_db)):
    """Importe un document : lecture du texte, classification, puis extraction des champs."""
    ext = Path(file.filename).suffix.lower()
    if ext not in ALLOWED_EXTENSIONS:
        accepted = ", ".join(sorted(ALLOWED_EXTENSIONS))
        raise HTTPException(400, f"Format non supporté : {ext}. Formats acceptés : {accepted}")

    start = time.perf_counter()
    content = file.file.read()
    stored_path = UPLOAD_DIR / f"{uuid.uuid4().hex}{ext}"
    stored_path.write_bytes(content)
    file_hash = duplicates.sha256_bytes(content)

    # 0. Fichier déjà importé : on réutilise son analyse, sans appeler l'IA
    original = duplicates.find_original(db, file_hash, owner_id=user.id)
    if original is not None:
        doc = Document(filename=file.filename, file_path=str(stored_path), content_type=file.content_type,
                       file_hash=file_hash, owner_id=user.id)
        duplicates.copy_analysis(original, doc)
        doc.processing_time_ms = int((time.perf_counter() - start) * 1000)
        db.add(doc)
        db.flush()
        audit(db, user, "import", doc.id, {"fichier": file.filename, "doublon_de": original.id}, request)
        db.commit()
        db.refresh(doc)
        return doc

    # 1. Lecture du texte (natif ou OCR)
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
        file_hash=file_hash,
        owner_id=user.id,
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
    )

    # 3. Extraction des champs selon la catégorie
    _apply_extraction(doc, db)
    doc.processing_time_ms = (
        extraction["duration_ms"] + classification["duration_ms"] + (doc.extraction_time_ms or 0)
    )

    db.add(doc)
    db.flush()
    audit(db, user, "import", doc.id, {"fichier": file.filename, "categorie": doc.category}, request)
    db.commit()
    db.refresh(doc)
    _index_for_chat(db, doc)
    return doc


@router.get("", response_model=list[DocumentOut])
def list_documents(user: User = Depends(any_user), db: Session = Depends(get_db)):
    """Historique des documents traités (les siens, ou tous pour l'administrateur et le lecteur)."""
    return db.scalars(visible(select(Document), user).order_by(Document.created_at.desc())).all()


@router.get("/export")
def export_documents(
    category: str,
    format: Literal["csv", "json"] = "csv",
    user: User = Depends(any_user),
    db: Session = Depends(get_db),
):
    """Exporte les champs de tous les documents d'une catégorie (un document par ligne)."""
    if category not in SCHEMAS:
        raise HTTPException(400, f"Catégorie sans champs à exporter : {category}")
    docs = db.scalars(
        visible(select(Document).where(Document.category == category), user).order_by(Document.id)
    ).all()
    columns = list(SCHEMAS[category].model_fields)
    rows = [
        {"id": d.id, "fichier": d.filename, "statut": d.status, **{c: (d.fields or {}).get(c) for c in columns}}
        for d in docs
    ]
    filename = f"documind_{category}s.{format}"
    if format == "json":
        content = json.dumps(rows, ensure_ascii=False, indent=2)
        media = "application/json"
    else:
        buffer = io.StringIO()
        writer = csv.DictWriter(buffer, fieldnames=["id", "fichier", "statut", *columns], delimiter=";")
        writer.writeheader()
        writer.writerows(rows)
        content = "\ufeff" + buffer.getvalue()   # BOM : Excel affiche correctement les accents
        media = "text/csv"
    return Response(content, media_type=f"{media}; charset=utf-8",
                    headers={"Content-Disposition": f'attachment; filename="{filename}"'})


@router.get("/duplicates")
def list_duplicates(user: User = Depends(any_user), db: Session = Depends(get_db)):
    """Doublons détectés : fichiers identiques à un document déjà importé."""
    docs = db.scalars(visible(select(Document).where(Document.duplicate_of.isnot(None)), user)
                      .order_by(Document.id)).all()
    originals = {d.id: d.filename for d in db.scalars(
        select(Document).where(Document.id.in_({d.duplicate_of for d in docs})))} if docs else {}
    return [{"document_id": d.id, "filename": d.filename, "duplicate_of": d.duplicate_of,
             "original_filename": originals.get(d.duplicate_of)} for d in docs]


def _reclassify(db: Session, doc: Document) -> None:
    """Refait la classification puis l'extraction ; les doublons du document suivent."""
    classification = classify(doc.extracted_text or "")
    doc.category = classification["category"]
    doc.category_confidence = classification["confidence"]
    doc.category_reason = classification["reason"]
    doc.classification_method = classification["method"]
    doc.classification_time_ms = classification["duration_ms"]
    doc.fields, doc.field_checks = None, None
    doc.status = "classified" if doc.extracted_text else "empty"
    _apply_extraction(doc, db)
    for copy in db.scalars(select(Document).where(Document.duplicate_of == doc.id)).all():
        duplicates.copy_analysis(doc, copy)
    db.commit()
    db.refresh(doc)
    _index_for_chat(db, doc)


@router.post("/reclassify-others")
def reclassify_others(limit: int = 20, user: User = Depends(can_edit), db: Session = Depends(get_db)):
    """Reclasse les documents « Autre » non validés (importés avant l'ajout des 32 catégories)."""
    docs = db.scalars(visible(select(Document).where(
        Document.category == "autre", Document.status != "validated", Document.duplicate_of.is_(None),
        Document.extracted_text.isnot(None)), user).order_by(Document.id).limit(limit)).all()
    changed, unchanged = [], []
    for doc in docs:
        _reclassify(db, doc)
        entry = {"document_id": doc.id, "filename": doc.filename, "category": doc.category}
        (changed if doc.category != "autre" else unchanged).append(entry)
    return {"tried": len(docs), "changed": changed, "unchanged": unchanged}


@router.get("/{document_id}", response_model=DocumentOut)
def get_document(document_id: int, user: User = Depends(any_user), db: Session = Depends(get_db)):
    """Renvoie un document par son identifiant."""
    return get_document_for(db, document_id, user)


@router.post("/{document_id}/extract", response_model=DocumentOut)
def rerun_extraction(document_id: int, user: User = Depends(can_edit), db: Session = Depends(get_db)):
    """Relance l'extraction des champs (utile si l'IA était indisponible)."""
    doc = get_document_for(db, document_id, user)
    _apply_extraction(doc, db)
    db.commit()
    db.refresh(doc)
    return doc


@router.patch("/{document_id}/fields", response_model=DocumentOut)
def update_fields(document_id: int, payload: FieldsUpdate, request: Request, user: User = Depends(can_edit),
                  db: Session = Depends(get_db)):
    """Enregistre les corrections de l'utilisateur, refait les contrôles métier et valide si demandé."""
    doc = get_document_for(db, document_id, user)
    if doc.category not in SCHEMAS:
        raise HTTPException(400, "Ce type de document n'a pas de champs à corriger")

    allowed = set(SCHEMAS[doc.category].model_fields)
    unknown = set(payload.fields) - allowed
    if unknown:
        raise HTTPException(400, f"Champs inconnus : {', '.join(sorted(unknown))}")

    current = dict(doc.fields or {})
    changes = []
    for name, new_value in payload.fields.items():
        if new_value == "":
            new_value = None
        if current.get(name) != new_value:
            changes.append((name, current.get(name), new_value))
            current[name] = new_value

    checks = validate(doc.category, current)
    failed = [c for c in checks if not c["ok"]]
    if payload.validate_document and failed:
        # on refuse de valider un document incohérent : rien n'est enregistré
        details = " ; ".join(f"{c['rule']} ({c['message']})" for c in failed)
        raise HTTPException(409, f"Validation impossible, contrôles en échec : {details}")

    for name, old_value, new_value in changes:
        db.add(Correction(document_id=doc.id, field=name, old_value=old_value, new_value=new_value))
    doc.fields = current                       # nouveau dict : SQLAlchemy détecte le changement
    doc.field_checks = checks or None
    if payload.validate_document:
        doc.status = "validated"
    elif changes:
        doc.status = "extracted"               # modifié après coup : il faudra le revalider
    if changes or payload.validate_document:
        audit(db, user, "validation" if payload.validate_document else "correction", doc.id,
              {"champs_corriges": [name for name, _, _ in changes]}, request)
    db.commit()
    db.refresh(doc)
    return doc


@router.get("/{document_id}/export")
def export_document(document_id: int, format: Literal["csv", "json"] = "json", user: User = Depends(any_user),
                    db: Session = Depends(get_db)):
    """Exporte les champs d'un document en JSON ou en CSV."""
    doc = get_document_for(db, document_id, user)
    data = {"id": doc.id, "fichier": doc.filename, "categorie": doc.category, "statut": doc.status,
            **(doc.fields or {})}
    stem = Path(doc.filename).stem
    if format == "json":
        content, media = json.dumps(data, ensure_ascii=False, indent=2), "application/json"
    else:
        buffer = io.StringIO()
        writer = csv.DictWriter(buffer, fieldnames=list(data), delimiter=";")
        writer.writeheader()
        writer.writerow(data)
        content, media = "\ufeff" + buffer.getvalue(), "text/csv"
    return Response(content, media_type=f"{media}; charset=utf-8",
                    headers={"Content-Disposition": f'attachment; filename="{stem}.{format}"'})


@router.get("/{document_id}/corrections")
def list_corrections(document_id: int, user: User = Depends(any_user), db: Session = Depends(get_db)):
    """Historique des corrections faites sur un document."""
    get_document_for(db, document_id, user)
    rows = db.scalars(select(Correction).where(Correction.document_id == document_id).order_by(Correction.id)).all()
    return [{"field": c.field, "old_value": c.old_value, "new_value": c.new_value, "created_at": c.created_at}
            for c in rows]


@router.get("/{document_id}/preview")
def preview_document(document_id: int, page: int = 1, highlight: str = "none", user: User = Depends(any_user),
                     db: Session = Depends(get_db)):
    """Image PNG d'une page ; highlight = all, none ou un nom de champ à surligner."""
    doc = get_document_for(db, document_id, user)
    path = Path(doc.file_path)
    if not path.exists():
        raise HTTPException(404, "Fichier original introuvable")
    cat = BY_KEY.get(doc.category)
    types = {f.name: f.type for f in cat.fields} if cat else {}
    image, count, found, missing = render_with_highlights(
        str(path), page, doc.fields or {}, types, native=doc.extraction_method == "native", selected=highlight)
    return Response(image, media_type="image/png", headers={
        "X-Page-Count": str(count), "X-Found-Fields": ",".join(found), "X-Missing-Fields": ",".join(missing)})


@router.post("/retry-failed")
def retry_failed_extractions(limit: int = 20, _: User = Depends(require_roles("admin", "service")),
                             db: Session = Depends(get_db)):
    """Relance l'extraction des documents en échec (appelé toutes les heures par n8n)."""
    docs = db.scalars(
        select(Document).where(Document.status == "extraction_failed").order_by(Document.id).limit(limit)
    ).all()
    recovered, still_failed = [], []
    for doc in docs:
        _apply_extraction(doc, db)
        (recovered if doc.status == "extracted" else still_failed).append(doc.id)
    db.commit()
    return {"tried": len(docs), "recovered": recovered, "still_failed": still_failed}


@router.get("/learning/{category}")
def learning_status(category: str, _: User = Depends(any_user), db: Session = Depends(get_db)):
    """Ce que l'IA a appris des vérifications humaines pour cette catégorie."""
    _, examples, corrections = feedback.build_guidance(db, category)
    return {"category": category, "enabled": feedback.is_allowed(category),
            "examples": examples, "corrections": corrections}


@router.post("/{document_id}/reclassify", response_model=DocumentOut)
def reclassify_document(document_id: int, user: User = Depends(can_edit), db: Session = Depends(get_db)):
    """Refait la classification et l'extraction d'un document."""
    doc = get_document_for(db, document_id, user)
    _reclassify(db, doc)
    return doc


@router.delete("/{document_id}", status_code=204)
def delete_document(document_id: int, request: Request, user: User = Depends(can_edit),
                    db: Session = Depends(get_db)):
    """Supprime un document (et son fichier) ; si c'était un original, son premier doublon prend sa place."""
    doc = get_document_for(db, document_id, user)
    path = Path(doc.file_path)
    new_original = duplicates.promote_after_delete(db, doc.id)
    audit(db, user, "suppression", doc.id, {"fichier": doc.filename}, request)
    db.delete(doc)
    db.commit()
    path.unlink(missing_ok=True)
    if new_original is not None:
        _index_for_chat(db, new_original)
    return Response(status_code=204)
