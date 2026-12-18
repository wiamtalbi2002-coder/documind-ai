"""Configuration commune des tests DocuMind.

- Les tests utilisent une base PostgreSQL SÉPARÉE (documind_test) : l'historique réel n'est jamais touché.
- Gemini n'est JAMAIS appelé : la clé est vidée et les réponses de l'IA sont simulées.
"""
import os
import sys
import uuid
from pathlib import Path

import psycopg
import pymupdf
import pytest
from dotenv import load_dotenv

BACKEND = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(BACKEND))

# 1. Variables d'environnement AVANT d'importer l'application
load_dotenv(BACKEND.parent / ".env")
os.environ["POSTGRES_DB"] = os.getenv("TEST_POSTGRES_DB", "documind_test")
os.environ["GEMINI_API_KEY"] = ""          # aucun appel réel à Gemini pendant les tests
os.environ.setdefault("JWT_SECRET", "secret-de-test-uniquement-0123456789-abcdefghij")

TEST_DB = os.environ["POSTGRES_DB"]
assert TEST_DB.endswith("_test"), "Les tests doivent tourner sur une base dont le nom finit par _test"


def _ensure_test_database() -> None:
    """Crée la base de test si elle n'existe pas encore."""
    params = dict(host="localhost", port=os.getenv("POSTGRES_PORT", "5432"),
                  user=os.getenv("POSTGRES_USER"), password=os.getenv("POSTGRES_PASSWORD"))
    with psycopg.connect(dbname="postgres", autocommit=True, **params) as conn:
        exists = conn.execute("SELECT 1 FROM pg_database WHERE datname = %s", (TEST_DB,)).fetchone()
        if not exists:
            conn.execute(f'CREATE DATABASE "{TEST_DB}"')


_ensure_test_database()


# 2. Réponses de l'IA simulées
@pytest.fixture
def fake_llm(monkeypatch):
    """Simule Gemini. Usage : fake_llm(category="devis", fields={...})."""
    from app.services import classifier, extractor

    def configure(category="autre", fields=None, confidence=0.95, fail=False):
        def fake_generate_json(prompt, schema):
            if fail:
                raise RuntimeError("503 UNAVAILABLE (simulé)")
            if schema is classifier.ClassificationResult:
                data = schema(category=category, confidence=confidence, reason="Réponse simulée pour les tests")
            else:
                values = {name: None for name in schema.model_fields}
                values.update(fields or {})
                data = schema(**values)
            return {"data": data, "model": "fake-gemini", "attempts": []}

        monkeypatch.setattr(classifier, "generate_json", fake_generate_json)
        monkeypatch.setattr(extractor, "generate_json", fake_generate_json)

    return configure


# 3. Client HTTP de l'API, sur une base de test vidée, connecté en administrateur
ADMIN = {"username": "admin_test", "password": "Admin-Test-2026", "full_name": "Admin Test"}


@pytest.fixture(scope="session")
def client():
    from fastapi.testclient import TestClient
    from sqlalchemy import text

    from app.db import engine
    from app.main import app

    with engine.begin() as conn:
        conn.execute(text("TRUNCATE audit_logs, api_keys, corrections, documents, users RESTART IDENTITY CASCADE"))
    with TestClient(app) as test_client:
        token = test_client.post("/auth/setup", json=ADMIN).json()["access_token"]
        test_client.headers["Authorization"] = f"Bearer {token}"
        yield test_client


@pytest.fixture
def anonymous(client):
    """Client sans aucun jeton (même application, même base)."""
    from fastapi.testclient import TestClient

    from app.main import app

    return TestClient(app)


@pytest.fixture
def make_user(client):
    """Crée un compte et renvoie les en-têtes HTTP pour agir en son nom. Usage : make_user("utilisateur")."""
    def build(role="utilisateur", username=None, password="Motdepasse-2026"):
        username = username or f"{role}_{uuid.uuid4().hex[:8]}"
        created = client.post("/users", json={"username": username, "password": password, "role": role})
        assert created.status_code == 201, created.text
        if role == "service":
            key = client.post(f"/users/{created.json()['id']}/api-key", json={"name": "test"}).json()["api_key"]
            return {"X-API-Key": key, "Authorization": ""}
        token = client.post("/auth/token", data={"username": username, "password": password},
                            headers={"Authorization": ""}).json()["access_token"]
        return {"Authorization": f"Bearer {token}"}

    return build


# 4. Fabrique de PDF fictifs
@pytest.fixture
def make_pdf(tmp_path):
    def build(lines, name="document.pdf"):
        path = tmp_path / name
        doc = pymupdf.open()
        page = doc.new_page()
        y = 72
        for line in lines:
            page.insert_text((60, y), line, fontsize=12)
            y += 22
        doc.set_metadata({"subject": uuid.uuid4().hex})   # fichier unique (sinon : doublon)
        doc.save(path)
        doc.close()
        return path

    return build