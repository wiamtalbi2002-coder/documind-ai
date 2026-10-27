"""Tests de la détection des doublons et du reclassement des documents « Autre »."""
from test_api import DEVIS_FIELDS, DEVIS_LINES, upload
from test_chat_plus import script


def test_doublon_reutilise_l_analyse_sans_appel_ia(client, make_pdf, fake_llm):
    fake_llm(category="devis", fields=DEVIS_FIELDS)
    path = make_pdf(DEVIS_LINES, "devis_double.pdf")
    first = upload(client, path).json()
    fake_llm(fail=True)                     # IA en panne : une vraie nouvelle analyse échouerait
    second = upload(client, path).json()
    assert first.get("duplicate_of") is None
    assert second["duplicate_of"] == first["id"]
    assert second["category"] == "devis" and second["fields"] == first["fields"]
    assert second["status"] == "extracted"
    entry = next(d for d in client.get("/documents/duplicates").json() if d["document_id"] == second["id"])
    assert entry["duplicate_of"] == first["id"] and entry["original_filename"] == "devis_double.pdf"


def test_les_doublons_sont_ignores_par_l_assistant(client, make_pdf, fake_llm, monkeypatch):
    fake_llm(category="devis", fields=DEVIS_FIELDS)
    path = make_pdf(DEVIS_LINES, "devis_compte_une_fois.pdf")
    first, second = upload(client, path).json(), upload(client, path).json()
    script(monkeypatch, {"intent": "liste", "search_text": "devis_compte_une_fois"})
    body = client.post("/chat", json={"question": "Quels documents devis_compte_une_fois ?"}).json()
    assert [s["document_id"] for s in body["sources"]] == [first["id"]]
    assert second["duplicate_of"] == first["id"]


def test_supprimer_l_original_promeut_le_premier_doublon(client, make_pdf, fake_llm):
    fake_llm(category="devis", fields=DEVIS_FIELDS)
    path = make_pdf(DEVIS_LINES, "devis_triple.pdf")
    a, b, c = (upload(client, path).json() for _ in range(3))
    assert b["duplicate_of"] == a["id"] and c["duplicate_of"] == a["id"]
    assert client.delete(f"/documents/{a['id']}").status_code == 204
    assert client.get(f"/documents/{a['id']}").status_code == 404
    assert client.get(f"/documents/{b['id']}").json()["duplicate_of"] is None
    assert client.get(f"/documents/{c['id']}").json()["duplicate_of"] == b["id"]
    assert client.delete("/documents/999999").status_code == 404


def test_reclasser_les_documents_autre(client, make_pdf, fake_llm):
    fake_llm(category="autre")
    one = upload(client, make_pdf(["Wiam Exemple", "Compétences : Python, SQL"], "cv_ancien_1.pdf")).json()
    two = upload(client, make_pdf(["Sara Exemple", "Langues : français, anglais"], "cv_ancien_2.pdf")).json()
    assert one["category"] == "autre" and two["category"] == "autre"

    fake_llm(category="cv", fields={"nom_complet": "Wiam Exemple"})
    single = client.post(f"/documents/{one['id']}/reclassify").json()
    assert single["category"] == "cv" and single["fields"]["nom_complet"] == "Wiam Exemple"

    report = client.post("/documents/reclassify-others", params={"limit": 500}).json()
    assert two["id"] in [d["document_id"] for d in report["changed"]]
    assert client.get(f"/documents/{two['id']}").json()["category"] == "cv"
