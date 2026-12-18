"""Tests de l'authentification, des rôles et de l'isolation des documents entre utilisateurs."""
from datetime import datetime, timedelta, timezone

import jwt

from app.security import JWT_ALGORITHM, JWT_SECRET
from app.services import rag
from test_api import DEVIS_FIELDS, DEVIS_LINES
from test_chat_plus import constant_vectors, script


def up(client, path, headers):
    with open(path, "rb") as f:
        return client.post("/documents", files={"file": (path.name, f, "application/pdf")}, headers=headers)


def login(client, username, password):
    return client.post("/auth/token", data={"username": username, "password": password},
                       headers={"Authorization": ""})


# ---------- Connexion ----------
def test_routes_publiques_et_protegees(anonymous):
    assert anonymous.get("/health").status_code == 200
    assert anonymous.get("/categories").status_code == 200          # catalogue public
    for path in ("/documents", "/stats", "/chat/status", "/users", "/audit", "/auth/me", "/documents/1"):
        assert anonymous.get(path).status_code == 401, path
    assert anonymous.post("/chat", json={"question": "Bonjour ?"}).status_code == 401


def test_premier_lancement_deja_fait(client, anonymous):
    assert anonymous.get("/auth/setup-status").json()["needs_setup"] is False
    second = anonymous.post("/auth/setup", json={"username": "pirate", "password": "Pirate-2026"})
    assert second.status_code == 409


def test_connexion_et_profil(client, anonymous):
    client.post("/users", json={"username": "sara.test", "password": "Bonjour-2026", "role": "lecteur",
                                "full_name": "Sara Test"})
    ok = login(anonymous, "Sara.Test", "Bonjour-2026")                # identifiant insensible à la casse
    assert ok.status_code == 200
    token = ok.json()["access_token"]
    me = anonymous.get("/auth/me", headers={"Authorization": f"Bearer {token}"}).json()
    assert me["username"] == "sara.test" and me["role"] == "lecteur"
    assert "password_hash" not in me


def test_message_identique_si_compte_inconnu(anonymous, make_user):
    make_user("utilisateur", username="karim.test")
    bad_password = login(anonymous, "karim.test", "Faux-mot-2026")
    unknown = login(anonymous, "personne.test", "Faux-mot-2026")
    assert bad_password.status_code == unknown.status_code == 401
    assert bad_password.json() == unknown.json()                      # on ne révèle pas si le compte existe


def test_blocage_apres_cinq_echecs(anonymous, make_user):
    make_user("utilisateur", username="bloque.test", password="Correct-2026")
    for _ in range(5):
        assert login(anonymous, "bloque.test", "Mauvais-2026").status_code == 401
    assert login(anonymous, "bloque.test", "Correct-2026").status_code == 423   # même le bon mot de passe


def test_jeton_falsifie_ou_expire(anonymous, client):
    me = client.get("/auth/me").json()
    forged = jwt.encode({"sub": str(me["id"]), "tv": 0}, "mauvais-secret-mauvais-secret-mauvais", algorithm="HS256")
    assert anonymous.get("/auth/me", headers={"Authorization": f"Bearer {forged}"}).status_code == 401
    past = datetime.now(timezone.utc) - timedelta(hours=3)
    expired = jwt.encode({"sub": str(me["id"]), "tv": 0, "iat": past, "exp": past + timedelta(minutes=5)},
                         JWT_SECRET, algorithm=JWT_ALGORITHM)
    assert anonymous.get("/auth/me", headers={"Authorization": f"Bearer {expired}"}).status_code == 401
    assert anonymous.get("/auth/me", headers={"Authorization": "Bearer n.importe.quoi"}).status_code == 401


def test_mot_de_passe_faible_refuse(client):
    for weak in ("court1", "uniquementdeslettres", "12345678901"):
        r = client.post("/users", json={"username": f"faible{len(weak)}", "password": weak, "role": "lecteur"})
        assert r.status_code == 400


def test_changer_son_mot_de_passe_deconnecte_les_sessions(anonymous, make_user):
    headers = make_user("utilisateur", username="change.test", password="Ancien-2026")
    assert anonymous.post("/auth/password", json={"current_password": "Faux-2026", "new_password": "Nouveau-2026"},
                          headers=headers).status_code == 400
    assert anonymous.post("/auth/password", json={"current_password": "Ancien-2026", "new_password": "Nouveau-2026"},
                          headers=headers).status_code == 204
    assert anonymous.get("/auth/me", headers=headers).status_code == 401           # ancien jeton révoqué
    assert login(anonymous, "change.test", "Nouveau-2026").status_code == 200


def test_compte_desactive_perd_l_acces_immediatement(client, anonymous, make_user):
    headers = make_user("utilisateur", username="parti.test")
    assert anonymous.get("/documents", headers=headers).status_code == 200
    user_id = next(u["id"] for u in client.get("/users").json() if u["username"] == "parti.test")
    client.patch(f"/users/{user_id}", json={"is_active": False})
    assert anonymous.get("/documents", headers=headers).status_code == 401


def test_il_reste_toujours_un_administrateur(client):
    me = client.get("/auth/me").json()
    admins = [u for u in client.get("/users").json() if u["role"] == "admin" and u["is_active"]]
    if len(admins) == 1:
        assert client.patch(f"/users/{me['id']}", json={"role": "lecteur"}).status_code == 409


# ---------- Rôles ----------
def test_administration_reservee_a_l_admin(anonymous, make_user):
    for role in ("utilisateur", "lecteur"):
        headers = make_user(role)
        assert anonymous.get("/users", headers=headers).status_code == 403
        assert anonymous.get("/audit", headers=headers).status_code == 403
        assert anonymous.post("/users", json={"username": "x_hack", "password": "Hack-2026x", "role": "admin"},
                              headers=headers).status_code == 403


def test_lecteur_voit_tout_mais_ne_modifie_rien(anonymous, make_user, make_pdf, fake_llm):
    fake_llm(category="devis", fields=DEVIS_FIELDS)
    owner = make_user("utilisateur")
    reader = make_user("lecteur")
    doc = up(anonymous, make_pdf(DEVIS_LINES, "devis_lecteur.pdf"), owner).json()
    assert anonymous.get(f"/documents/{doc['id']}", headers=reader).status_code == 200
    assert up(anonymous, make_pdf(DEVIS_LINES, "devis_refuse.pdf"), reader).status_code == 403
    assert anonymous.patch(f"/documents/{doc['id']}/fields", json={"fields": {"tva": 1.0}},
                           headers=reader).status_code == 403
    assert anonymous.delete(f"/documents/{doc['id']}", headers=reader).status_code == 403


# ---------- Isolation des documents ----------
def test_un_utilisateur_ne_voit_pas_les_documents_d_un_autre(anonymous, client, make_user, make_pdf, fake_llm):
    fake_llm(category="devis", fields=DEVIS_FIELDS)
    alice, bob = make_user("utilisateur"), make_user("utilisateur")
    doc = up(anonymous, make_pdf(DEVIS_LINES, "devis_alice.pdf"), alice).json()
    doc_id = doc["id"]

    assert doc_id in [d["id"] for d in anonymous.get("/documents", headers=alice).json()]
    assert doc_id not in [d["id"] for d in anonymous.get("/documents", headers=bob).json()]
    for path in (f"/documents/{doc_id}", f"/documents/{doc_id}/preview", f"/documents/{doc_id}/export",
                 f"/documents/{doc_id}/corrections"):
        assert anonymous.get(path, headers=bob).status_code == 404, path     # 404 : on ne révèle rien
    assert anonymous.patch(f"/documents/{doc_id}/fields", json={"fields": {"tva": 1.0}},
                           headers=bob).status_code == 404
    assert anonymous.delete(f"/documents/{doc_id}", headers=bob).status_code == 404
    export = anonymous.get("/documents/export", params={"category": "devis", "format": "json"}, headers=bob).json()
    assert doc_id not in [row["id"] for row in export]
    assert anonymous.get("/stats", headers=bob).json()["total_documents"] == 0
    assert doc_id in [d["id"] for d in client.get("/documents").json()]   # l'administrateur voit tout


def test_doublons_detectes_seulement_chez_le_meme_proprietaire(anonymous, make_user, make_pdf, fake_llm):
    fake_llm(category="devis", fields=DEVIS_FIELDS)
    alice, bob = make_user("utilisateur"), make_user("utilisateur")
    path = make_pdf(DEVIS_LINES, "devis_partage.pdf")
    first = up(anonymous, path, alice).json()
    assert up(anonymous, path, alice).json()["duplicate_of"] == first["id"]
    assert up(anonymous, path, bob).json()["duplicate_of"] is None        # Bob n'apprend rien sur Alice


def test_assistant_calcul_sql_isole(anonymous, make_user, make_pdf, fake_llm, monkeypatch):
    fake_llm(category="devis", fields=DEVIS_FIELDS)
    alice, bob = make_user("utilisateur"), make_user("utilisateur")
    doc = up(anonymous, make_pdf(DEVIS_LINES, "devis_sql_alice.pdf"), alice).json()
    script(monkeypatch, {"intent": "liste", "search_text": "devis_sql_alice"})
    seen_by_alice = anonymous.post("/chat", json={"question": "Quels documents ?"}, headers=alice).json()
    seen_by_bob = anonymous.post("/chat", json={"question": "Quels documents ?"}, headers=bob).json()
    assert [s["document_id"] for s in seen_by_alice["sources"]] == [doc["id"]]
    assert seen_by_bob["sources"] == [] and seen_by_bob["answer"].startswith("Aucun document")


def test_assistant_rag_ne_lit_jamais_les_extraits_d_un_autre(anonymous, make_user, make_pdf, fake_llm, monkeypatch):
    constant_vectors(monkeypatch)
    fake_llm(category="courrier")
    alice, bob = make_user("utilisateur"), make_user("utilisateur")
    up(anonymous, make_pdf(["Objet : code secret Valparaiso 7731", "Cordialement"], "secret_alice.pdf"), alice)
    prompts = script(monkeypatch, {"standalone_question": "Quel est le code secret Valparaiso ?"},
                     answer="Je ne sais pas.", ids=[])
    anonymous.post("/chat", json={"question": "Quel est le code secret Valparaiso ?"}, headers=bob)
    assert not any("7731" in p for _, p in prompts)                       # rien d'Alice dans le prompt de Bob
    prompts.clear()
    anonymous.post("/chat", json={"question": "Quel est le code secret Valparaiso ?"}, headers=alice)
    assert any("7731" in p for _, p in prompts)                           # Alice retrouve bien son document


# ---------- Compte de service (n8n) ----------
def test_cle_api_n8n(anonymous, client, make_user, make_pdf, fake_llm):
    fake_llm(category="devis", fields=DEVIS_FIELDS)
    n8n = make_user("service", username="n8n_test")
    assert up(anonymous, make_pdf(DEVIS_LINES, "devis_n8n.pdf"), n8n).status_code == 201
    assert anonymous.post("/documents/retry-failed", headers=n8n).status_code == 200
    assert anonymous.get("/users", headers=n8n).status_code == 403
    assert anonymous.get("/documents", headers={"X-API-Key": "dm_fausse_cle"}).status_code == 401
    # un compte de service ne peut pas se connecter par mot de passe
    assert login(anonymous, "n8n_test", "Motdepasse-2026").status_code == 401
    # nouvelle clé : l'ancienne est révoquée
    user_id = next(u["id"] for u in client.get("/users").json() if u["username"] == "n8n_test")
    client.post(f"/users/{user_id}/api-key", json={"name": "rotation"})
    assert anonymous.get("/documents", headers=n8n).status_code == 401


def test_cle_api_reservee_aux_comptes_service(client, make_user):
    make_user("utilisateur", username="pas.service")
    user_id = next(u["id"] for u in client.get("/users").json() if u["username"] == "pas.service")
    assert client.post(f"/users/{user_id}/api-key", json={"name": "n8n"}).status_code == 400


def test_relance_reservee_admin_et_service(anonymous, make_user):
    assert anonymous.post("/documents/retry-failed", headers=make_user("utilisateur")).status_code == 403


# ---------- Journal d'audit ----------
def test_journal_d_audit(client, anonymous, make_user, make_pdf, fake_llm):
    fake_llm(category="devis", fields=DEVIS_FIELDS)
    headers = make_user("utilisateur", username="audit.test")
    login(anonymous, "audit.test", "Mauvais-2026")
    doc = up(anonymous, make_pdf(DEVIS_LINES, "devis_audit.pdf"), headers).json()
    anonymous.patch(f"/documents/{doc['id']}/fields", json={"fields": {}, "validate_document": True}, headers=headers)
    anonymous.delete(f"/documents/{doc['id']}", headers=headers)
    actions = {(e["action"], e["utilisateur"]) for e in client.get("/audit").json()}
    for action in ("login", "login_echec", "import", "validation", "suppression"):
        assert (action, "audit.test") in actions, action
