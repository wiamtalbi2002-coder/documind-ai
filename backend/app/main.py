from fastapi import FastAPI

from app.db import Base, engine
from app.models.document import Document  # noqa: F401 - enregistre la table

# Crée les tables dans PostgreSQL si elles n'existent pas encore
Base.metadata.create_all(bind=engine)

app = FastAPI(
    title="DocuMind AI",
    description="Numérisation et analyse intelligente de documents",
    version="0.1.0",
)


@app.get("/health")
def health():
    """Vérifie que l'API fonctionne."""
    return {"status": "ok"}
