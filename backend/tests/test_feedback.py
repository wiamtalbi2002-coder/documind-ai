"""Tests de l'apprentissage à partir des corrections humaines (few-shot)."""
from app.services import extractor, feedback
from test_api import upload

BAIL_LINES = [
    "CONTRAT DE BAIL",
    "Entre les soussignés : Omar Tazi, bailleur, et Sara Alaoui, locataire.",
    "Article 1 - Le loyer mensuel est fixé à 3 500,00 DH.",
]


def capture_prompts(monkeypatch, fields):
    """Simule l'extraction de Gemini et garde les prompts envoyés."""
    prompts = []

    def fake_generate_json(prompt, schema):
        prompts.append(prompt)
        values = {name: None for name in schema.model_fields}
        values.update(fields)
        return {"data": schema(**values), "model": "fake-gemini", "attempts": []}

    monkeypatch.setattr(extractor, "generate_json", fake_generate_json)
    return prompts


def test_rien_a_apprendre_sans_historique():
    assert feedback.guidance_text("devis", [], []) == ""


def test_categorie_sensible_jamais_reutilisee():
    example = [{"text": "Bulletin de paie de Sara", "fields": {"salaire_net": 8000.0}}]
    assert feedback.guidance_text("bulletin_paie", example, [("salaire_net", 7500.0, 8000.0)]) == ""
    assert feedback.is_allowed("bulletin_paie") is False


def test_les_corrections_validees_guident_les_extractions_suivantes(client, make_pdf, fake_llm, monkeypatch):
    fake_llm(category="contrat")
    prompts = capture_prompts(monkeypatch, {"type_contrat": "bail", "partie_1": "Omar Tazi"})

    first = upload(client, make_pdf(BAIL_LINES, "bail_1.pdf")).json()
    assert "Apprentissage" not in prompts[-1]                      # rien appris pour l'instant

    response = client.patch(f"/documents/{first['id']}/fields",
                            json={"fields": {"type_contrat": "Contrat de bail"}, "validate_document": True})
    assert response.status_code == 200

    upload(client, make_pdf(BAIL_LINES, "bail_2.pdf"))
    assert "« bail » corrigé en « Contrat de bail »" in prompts[-1]   # la correction est transmise
    assert "Exemple validé n°1" in prompts[-1]                      # le document validé sert d'exemple

    learning = client.get("/documents/learning/contrat").json()
    assert learning == {"category": "contrat", "enabled": True, "examples": 1, "corrections": 1}


def test_apprentissage_desactive_pour_les_categories_sensibles(client):
    learning = client.get("/documents/learning/piece_identite").json()
    assert learning["enabled"] is False and learning["examples"] == 0
