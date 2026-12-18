from fastapi import FastAPI
from sqlalchemy import text

from app.api.auth import router as auth_router
from app.api.categories import router as categories_router
from app.api.chat import router as chat_router
from app.api.documents import router as documents_router
from app.api.stats import router as stats_router
from app.db import Base, SessionLocal, engine
from app.models.chunk import DocumentChunk  # noqa: F401 - enregistre la table
from app.models.correction import Correction  # noqa: F401 - enregistre la table
from app.models.document import Document  # noqa: F401 - enregistre la table
from app.models.user import ApiKey, AuditLog, User  # noqa: F401 - enregistre les tables
from app.services import duplicates

# Crée les tables dans PostgreSQL si elles n'existent pas encore
with engine.begin() as conn:  # recherche vectorielle pour l'assistant (RAG)
    conn.execute(text("CREATE EXTENSION IF NOT EXISTS vector"))
Base.metadata.create_all(bind=engine)
with engine.begin() as conn:  # colonnes ajoutées après la création de la table (détection des doublons)
    conn.execute(text("ALTER TABLE documents ADD COLUMN IF NOT EXISTS file_hash VARCHAR(64)"))
    conn.execute(text("ALTER TABLE documents ADD COLUMN IF NOT EXISTS duplicate_of INTEGER"))
    conn.execute(text("CREATE INDEX IF NOT EXISTS ix_documents_file_hash ON documents (file_hash)"))
    # authentification : propriétaire de chaque document
    conn.execute(text("ALTER TABLE documents ADD COLUMN IF NOT EXISTS owner_id INTEGER REFERENCES users(id) ON DELETE SET NULL"))
    conn.execute(text("CREATE INDEX IF NOT EXISTS ix_documents_owner_id ON documents (owner_id)"))
with SessionLocal() as session:  # documents déjà importés : empreintes et doublons
    duplicates.backfill(session)

app = FastAPI(
    title="DocuMind AI",
    description="Numérisation et analyse intelligente de documents",
    version="0.7.0",
)

app.include_router(auth_router)
app.include_router(categories_router)
app.include_router(documents_router)
app.include_router(stats_router)
app.include_router(chat_router)


@app.get("/health", tags=["system"])
def health():
    """Vérifie que l'API fonctionne."""
    return {"status": "ok"}