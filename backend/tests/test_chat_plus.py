"""Tests de l'assistant amélioré : routage, réponses SQL, recherche hybride, mémoire de conversation."""
from app.models.chunk import EMBEDDING_DIM
from app.services import rag
from test_api import DEVIS_FIELDS, DEVIS_LINES, upload

PLAN = dict(intent="question", category=None, search_text=None, amount_field=None, standalone_question="")


def script(monkeypatch, plan, answer="", ids=()):
    """Simule Gemini : d'abord l'analyse de la question, puis la réponse rédigée. Garde les prompts."""
    prompts = []

    def fake_generate_json(prompt, schema):
        prompts.append((schema.__name__, prompt))
        if schema is rag.QueryPlan:
            return {"data": schema(**{**PLAN, **plan}), "model": "fake", "attempts": []}
        return {"data": schema(answer=answer, document_ids=list(ids)), "model": "fake", "attempts": []}

    monkeypatch.setattr(rag, "generate_json", fake_generate_json)
    return prompts


def constant_vectors(monkeypatch):
    """Embeddings inutiles (tous identiques) : seule la recherche par mots peut retrouver le bon texte."""
    vector = [1.0] + [0.0] * (EMBEDDING_DIM - 1)
    monkeypatch.setattr(rag, "embed_texts", lambda texts, task_type: [vector for _ in texts])


def test_recherche_hybride_retrouve_un_nom_propre(client, make_pdf, fake_llm, monkeypatch):
    constant_vectors(monkeypatch)
    fake_llm(category="courrier")
    doc = upload(client, make_pdf(["Objet : livraison à Zanzibar", "Madame, Monsieur, veuillez agréer..."],
                                  "courrier_zanzibar.pdf")).json()
    prompts = script(monkeypatch, {"standalone_question": "Que dit le courrier sur Zanzibar ?"},
                     answer="Il parle d'une livraison à Zanzibar.", ids=[doc["id"]])
    body = client.post("/chat", json={"question": "Que dit le courrier sur Zanzibar ?"}).json()
    assert body["mode"] == "rag"
    assert "Zanzibar" in prompts[-1][1]                    # retrouvé grâce à la recherche plein texte
    assert body["sources"][0]["document_id"] == doc["id"]


def test_somme_calculee_sur_toute_la_base(client, make_pdf, fake_llm, monkeypatch):
    fake_llm(category="devis", fields=DEVIS_FIELDS)
    upload(client, make_pdf(DEVIS_LINES, "devis_somme.pdf"))
    expected = sum(float(d["fields"]["montant_ttc"]) for d in client.get("/documents").json()
                   if d["category"] == "devis" and d["fields"] and d["fields"].get("montant_ttc") is not None
                   and d.get("duplicate_of") is None)
    script(monkeypatch, {"intent": "somme", "category": "devis", "amount_field": "montant_ttc"})
    body = client.post("/chat", json={"question": "Quel est le total TTC de tous les devis ?"}).json()
    assert body["mode"] == "sql" and body["intent"] == "somme"
    assert rag._fmt(expected) in body["answer"]


def test_liste_et_comptage_filtres_par_nom(client, make_pdf, fake_llm, monkeypatch):
    fake_llm(category="devis", fields=DEVIS_FIELDS)
    doc = upload(client, make_pdf(DEVIS_LINES, "devis_atlas.pdf")).json()
    client.patch(f"/documents/{doc['id']}/fields", json={"fields": {"client": "Société Atlas Test"}})

    script(monkeypatch, {"intent": "liste", "search_text": "Atlas Test"})
    listing = client.post("/chat", json={"question": "Quels documents concernent Atlas Test ?"}).json()
    assert [s["document_id"] for s in listing["sources"]] == [doc["id"]]

    script(monkeypatch, {"intent": "comptage", "search_text": "Atlas Test"})
    count = client.post("/chat", json={"question": "Combien de documents pour Atlas Test ?"}).json()
    assert "1 document(s)" in count["answer"]


def test_memoire_de_conversation(client, monkeypatch):
    prompts = script(monkeypatch, {"intent": "comptage", "category": "devis"})
    history = [{"role": "user", "content": "Parle-moi du devis DV-2026-418"},
               {"role": "assistant", "content": "Il s'élève à 18 480,00 DH."}]
    client.post("/chat", json={"question": "Et combien y a-t-il de devis ?", "history": history})
    router_prompt = next(p for name, p in prompts if name == "QueryPlan")
    assert "DV-2026-418" in router_prompt and "18 480,00 DH" in router_prompt


def test_historique_invalide_refuse(client):
    bad = {"question": "Bonjour ?", "history": [{"role": "pirate", "content": "x"}]}
    assert client.post("/chat", json=bad).status_code == 422
