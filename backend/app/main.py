from fastapi import FastAPI
from sqlalchemy import text

from app.api.categories import router as categories_router
from app.api.chat import router as chat_router
from app.api.documents import router as documents_router
from app.api.stats import router as stats_router
from app.db import Base, engine
from app.models.chunk import DocumentChunk  # noqa: F401 - enregistre la table
from app.models.correction import Correction  # noqa: F401 - enregistre la table
from app.models.document import Document  # noqa: F401 - enregistre la table

# Crée les tables dans PostgreSQL si elles n'existent pas encore
with engine.begin() as conn:  # recherche vectorielle pour l'assistant (RAG)
    conn.execute(text("CREATE EXTENSION IF NOT EXISTS vector"))
Base.metadata.create_all(bind=engine)

app = FastAPI(
    title="DocuMind AI",
    description="Numérisation et analyse intelligente de documents",
    version="0.5.0",
)

app.include_router(categories_router)
app.include_router(documents_router)
app.include_router(stats_router)
app.include_router(chat_router)


@app.get("/health", tags=["system"])
def health():
    """Vérifie que l'API fonctionne."""
    return {"status": "ok"}