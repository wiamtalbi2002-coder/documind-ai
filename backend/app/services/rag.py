"""Assistant de questions-réponses sur les documents (RAG).

1. Indexation : chaque document est découpé en morceaux ; une « fiche » résume en plus
   sa catégorie et ses champs extraits. Chaque morceau est transformé en vecteur
   (embedding Gemini) et stocké dans PostgreSQL avec pgvector.
2. Question : la question est transformée en vecteur, on retrouve les morceaux les plus
   proches (distance cosinus), puis Gemini rédige la réponse à partir de ces seuls extraits
   en citant les documents utilisés.
"""
import os
import re
import time

from google.genai import types
from pydantic import BaseModel
from sqlalchemy import delete, select
from sqlalchemy.orm import Session

from app.categories import BY_KEY
from app.models.chunk import EMBEDDING_DIM, DocumentChunk
from app.models.document import Document
from app.services import llm
from app.services.llm import generate_json

EMBEDDING_MODEL = os.getenv("GEMINI_EMBEDDING_MODEL", "gemini-embedding-001")
CHUNK_SIZE = 900        # caractères par morceau
CHUNK_OVERLAP = 150     # chevauchement pour ne pas couper une information en deux
TOP_K = 6               # nombre de morceaux donnés à l'IA pour répondre
BATCH = 50              # morceaux envoyés par appel d'embedding


# ---------- Découpage ----------
def split_text(text: str | None) -> list[str]:
    """Découpe un texte en morceaux d'environ CHUNK_SIZE caractères, en coupant sur une fin de ligne si possible."""
    text = re.sub(r"[ \t]+", " ", text or "").strip()
    chunks, start = [], 0
    while start < len(text):
        end = min(start + CHUNK_SIZE, len(text))
        if end < len(text):
            cut = text.rfind("\n", start + CHUNK_SIZE // 2, end)
            if cut == -1:
                cut = text.rfind(" ", start + CHUNK_SIZE // 2, end)
            if cut != -1:
                end = cut
        chunks.append(text[start:end].strip())
        if end >= len(text):
            break
        start = max(end - CHUNK_OVERLAP, start + 1)
    return [c for c in chunks if c]


def describe(doc: Document) -> str:
    """Fiche du document : nom, catégorie et champs extraits (ou corrigés) avec leurs libellés."""
    cat = BY_KEY.get(doc.category)
    lines = [f"Document n°{doc.id} : {doc.filename}", f"Catégorie : {cat.label if cat else doc.category}"]
    if cat and doc.fields:
        for field in cat.fields:
            value = doc.fields.get(field.name)
            if value not in (None, ""):
                lines.append(f"{field.label} : {value}")
    return "\n".join(lines)


# ---------- Embeddings ----------
def embed_texts(texts: list[str], task_type: str) -> list[list[float]]:
    """Transforme des textes en vecteurs avec le modèle d'embedding de Gemini."""
    if llm._client is None:
        raise llm.LLMUnavailable("GEMINI_API_KEY manquante dans .env")
    response = llm._client.models.embed_content(
        model=EMBEDDING_MODEL,
        contents=texts,
        config=types.EmbedContentConfig(task_type=task_type, output_dimensionality=EMBEDDING_DIM),
    )
    return [e.values for e in response.embeddings]


def index_document(db: Session, doc: Document) -> int:
    """(Ré)indexe un document : fiche + morceaux de texte. Renvoie le nombre de morceaux."""
    pieces = [describe(doc)] + split_text(doc.extracted_text)
    vectors = []
    for i in range(0, len(pieces), BATCH):
        vectors += embed_texts(pieces[i:i + BATCH], "RETRIEVAL_DOCUMENT")
    db.execute(delete(DocumentChunk).where(DocumentChunk.document_id == doc.id))
    db.add_all(
        DocumentChunk(document_id=doc.id, chunk_index=i, content=piece, embedding=vector)
        for i, (piece, vector) in enumerate(zip(pieces, vectors))
    )
    db.commit()
    return len(pieces)


# ---------- Recherche et réponse ----------
class ChatAnswer(BaseModel):
    """Format de réponse imposé à Gemini."""
    answer: str
    document_ids: list[int]


PROMPT = """Tu es l'assistant de DocuMind AI. Réponds à la question en t'appuyant UNIQUEMENT sur les extraits de documents ci-dessous.

Règles :
- Réponds en français, de façon courte et précise ; recopie exactement les montants, dates et noms.
- Si les extraits ne permettent pas de répondre, dis-le clairement. N'invente jamais rien.
- document_ids : les numéros des documents réellement utilisés pour répondre (liste vide si aucun).

Extraits :
{context}

Question : {question}
"""


def search(db: Session, question: str, k: int = TOP_K):
    """Les k morceaux les plus proches de la question (distance cosinus)."""
    query = embed_texts([question], "RETRIEVAL_QUERY")[0]
    distance = DocumentChunk.embedding.cosine_distance(query)
    return db.execute(
        select(DocumentChunk, Document, distance.label("distance"))
        .join(Document, Document.id == DocumentChunk.document_id)
        .order_by(distance)
        .limit(k)
    ).all()


def ask(db: Session, question: str) -> dict:
    """Répond à une question sur les documents, avec les sources utilisées."""
    start = time.perf_counter()
    rows = search(db, question)
    if not rows:
        return {"answer": "Aucun document n'est encore indexé : importez des documents ou lancez l'indexation.",
                "sources": [], "model": None, "duration_ms": int((time.perf_counter() - start) * 1000)}

    context = "\n\n".join(f"[Document n°{doc.id} — {doc.filename}]\n{chunk.content}" for chunk, doc, _ in rows)
    result = generate_json(PROMPT.format(context=context, question=question), ChatAnswer)
    data = result["data"]

    best = {}
    for chunk, doc, dist in rows:            # meilleur extrait de chaque document
        best.setdefault(doc.id, (chunk, doc, dist))
    sources = [
        {"document_id": doc.id, "filename": doc.filename, "category": doc.category,
         "excerpt": chunk.content[:300], "score": round(1 - float(dist), 3)}
        for doc_id in dict.fromkeys(data.document_ids) if doc_id in best
        for chunk, doc, dist in [best[doc_id]]
    ]
    return {"answer": data.answer, "sources": sources, "model": result["model"],
            "duration_ms": int((time.perf_counter() - start) * 1000)}