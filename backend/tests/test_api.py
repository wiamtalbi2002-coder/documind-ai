"""Tests de bout en bout de l'API (base documind_test, Gemini simulé)."""

DEVIS_LINES = [
    "Sahara Informatique SARL",
    "DEVIS N° DV-2026-418",
    "Date : 12/10/2026",
    "Offre valable jusqu'au : 12/11/2026",
    "Client : EMSI Marrakech",
    "Montant HT : 15 400,00 DH",
    "TVA 20 % : 3 080,00 DH",
    "Total TTC : 18 480,00 DH",
    "Ce devis ne vaut pas facture. Bon pour accord.",
]
DEVIS_FIELDS = {
    "numero_devis": "DV-2026-418", "date": "12/10/2026", "date_validite": "12/11/2026",
    "fournisseur": "Sahara Informatique SARL", "client": "EMSI Marrakech",
    "montant_ht": 15400.0, "tva": 3080.0, "montant_ttc": 18480.0,
}


def upload(client, path):
    with open(path, "rb") as f:
        return client.post("/documents", files={"file": (path.name, f, "application/pdf")})


def test_health(client):
    assert client.get("/health").json() == {"status": "ok"}


def test_route_categories(client):
    catalogue = client.get("/categories").json()
    assert len(catalogue) == 32
    devis = next(c for c in catalogue if c["key"] == "devis")
    assert {"name": "date_validite", "label": "Valable jusqu'au", "type": "date"} in devis["fields"]


def test_format_refuse(client, tmp_path):
    path = tmp_path / "notes.txt"
    path.write_text("bonjour")
    with open(path, "rb") as f:
        response = client.post("/documents", files={"file": ("notes.txt", f, "text/plain")})
    assert response.status_code == 400


def test_import_complet_d_un_devis(client, make_pdf, fake_llm):
    fake_llm(category="devis", fields=DEVIS_FIELDS)
    response = upload(client, make_pdf(DEVIS_LINES, "devis.pdf"))
    assert response.status_code == 201
    doc = response.json()
    assert doc["category"] == "devis"
    assert doc["classification_method"] == "llm"
    assert doc["status"] == "extracted"
    assert doc["fields"]["montant_ttc"] == 18480.0
    assert all(check["ok"] for check in doc["field_checks"])


def test_import_sans_ia_bascule_sur_les_mots_cles(client, make_pdf, fake_llm):
    fake_llm(fail=True)
    doc = upload(client, make_pdf(DEVIS_LINES, "devis_sans_ia.pdf")).json()
    assert doc["category"] == "devis"
    assert doc["classification_method"] == "keywords_fallback"
    assert doc["status"] == "extraction_failed"


def test_validation_refusee_si_controle_en_echec(client, make_pdf, fake_llm):
    fake_llm(category="devis", fields=DEVIS_FIELDS)
    doc = upload(client, make_pdf(DEVIS_LINES, "devis_a_valider.pdf")).json()

    refused = client.patch(f"/documents/{doc['id']}/fields",
                           json={"fields": {"montant_ttc": 99999.0}, "validate_document": True})
    assert refused.status_code == 409
    assert client.get(f"/documents/{doc['id']}").json()["fields"]["montant_ttc"] == 18480.0  # rien enregistré

    accepted = client.patch(f"/documents/{doc['id']}/fields",
                            json={"fields": {"client": "EMSI Casablanca"}, "validate_document": True})
    assert accepted.status_code == 200
    assert accepted.json()["status"] == "validated"
    corrections = client.get(f"/documents/{doc['id']}/corrections").json()
    assert corrections[-1]["field"] == "client" and corrections[-1]["new_value"] == "EMSI Casablanca"


def test_export_csv_par_categorie(client):
    response = client.get("/documents/export", params={"category": "devis", "format": "csv"})
    assert response.status_code == 200
    header = response.text.lstrip("\ufeff").splitlines()[0]
    assert header.startswith("id;fichier;statut;numero_devis")


def test_export_categorie_sans_champs(client):
    assert client.get("/documents/export", params={"category": "autre"}).status_code == 400


def test_statistiques(client):
    stats = client.get("/stats")
    assert stats.status_code == 200


def test_apercu_png(client):
    response = client.get("/documents/1/preview")
    assert response.status_code == 200
    assert response.headers["content-type"] == "image/png"
    assert response.content[:8] == b"\x89PNG\r\n\x1a\n"
    assert response.headers["x-page-count"] == "1"


def test_apercu_document_inconnu(client):
    assert client.get("/documents/999999/preview").status_code == 404


def test_relance_des_extractions_en_echec(client, make_pdf, fake_llm):
    fake_llm(fail=True)
    failed = upload(client, make_pdf(DEVIS_LINES, "devis_en_echec.pdf")).json()
    assert failed["status"] == "extraction_failed"

    fake_llm(category="devis", fields=DEVIS_FIELDS)          # l'IA est revenue
    report = client.post("/documents/retry-failed").json()
    assert failed["id"] in report["recovered"]
    assert report["still_failed"] == []
    assert client.get(f"/documents/{failed['id']}").json()["status"] == "extracted"

    assert client.post("/documents/retry-failed").json()["tried"] == 0   # plus rien a relancer


def test_apercu_surligne_les_valeurs(client, make_pdf, fake_llm):
    fake_llm(category="devis", fields=DEVIS_FIELDS)
    doc = upload(client, make_pdf(DEVIS_LINES, "devis_surligne.pdf")).json()
    response = client.get(f"/documents/{doc['id']}/preview", params={"highlight": "all"})
    assert response.status_code == 200
    assert set(response.headers["x-found-fields"].split(",")) == set(DEVIS_FIELDS)
    assert response.headers["x-missing-fields"] == ""
