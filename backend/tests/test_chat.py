"""Tests de l'assistant RAG (embeddings et réponses de Gemini simulés)."""
import hashlib
import re

import pytest

from app.models.chunk import EMBEDDING_DIM
from app.services import rag
from test_api import DEVIS_FIELDS, DEVIS_LINES, upload


def fake_vector(text: str) -> list[float]:
    """Vecteur « sac de mots » : deux textes qui partagent des mots sont proches."""
    vector = [0.0] * EMBEDDING_DIM
    for word in re.findall(r"\w+", text.lower()):
        vector[int(hashlib.md5(word.encode()).hexdigest(), 16) % EMBEDDING_DIM] += 1.0
    if not any(vector):
        vector[0] = 1.0
    return vector


@pytest.fixture
def fake_rag(monkeypatch):
    """Simule les embeddings ; renvoie une fonction pour fixer la réponse de l'IA."""
    monkeypatch.setattr(rag, "embed_texts", lambda texts, task_type: [fake_vector(t) for t in texts])
    prompts = []

    def set_answer(text="", document_ids=(), fail=False):
        def fake_generate_json(prompt, schema):
            prompts.append(prompt)
            if fail:
                raise RuntimeError("503 UNAVAILABLE (simulé)")
            return {"data": schema(answer=text, document_ids=list(document_ids)), "model": "fake-gemini",
                    "attempts": []}
        monkeypatch.setattr(rag, "generate_json", fake_generate_json)

    set_answer.prompts = prompts
    return set_answer


def test_decoupage_en_morceaux():
    text = "\n".join(f"Ligne {i} : montant de la ligne {i} en dirhams." for i in range(200))
    chunks = rag.split_text(text)
    assert len(chunks) > 1
    assert all(len(c) <= rag.CHUNK_SIZE for c in chunks)
    assert rag.split_text("") == []


def test_question_trop_courte(client):
    assert client.post("/chat", json={"question": "?"}).status_code == 422


def test_import_indexe_puis_question(client, make_pdf, fake_llm, fake_rag):
    fake_llm(category="devis", fields=DEVIS_FIELDS)
    doc = upload(client, make_pdf(DEVIS_LINES, "devis_assistant.pdf")).json()   # indexé à l'import

    fake_rag("Le montant TTC du devis DV-2026-418 est de 18 480,00 DH.", [doc["id"]])
    response = client.post("/chat", json={"question": "Quel est le montant TTC du devis DV-2026-418 ?"})
    assert response.status_code == 200
    body = response.json()
    assert "18 480,00 DH" in body["answer"]
    assert body["sources"][0]["document_id"] == doc["id"]
    assert body["sources"][0]["filename"] == "devis_assistant.pdf"
    assert "DV-2026-418" in fake_rag.prompts[-1]          # le bon document a été retrouvé


def test_indexation_des_documents_existants(client, make_pdf, fake_llm, monkeypatch):
    fake_llm(category="devis", fields=DEVIS_FIELDS)
    doc = upload(client, make_pdf(DEVIS_LINES, "devis_non_indexe.pdf")).json()   # embeddings indisponibles
    status = client.get("/chat/status").json()
    assert status["indexed"] < status["documents"]

    monkeypatch.setattr(rag, "embed_texts", lambda texts, task_type: [fake_vector(t) for t in texts])
    report = client.post("/chat/reindex").json()
    assert doc["id"] in report["indexed"]
    assert report["remaining"] == 0
    status = client.get("/chat/status").json()
    assert status["indexed"] == status["documents"]


def test_assistant_indisponible(client, fake_rag):
    fake_rag(fail=True)
    response = client.post("/chat", json={"question": "Quel est le montant du devis ?"})
    assert response.status_code == 503