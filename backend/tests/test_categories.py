"""Tests du catalogue des catégories et des contrôles métier."""
import pytest

from app.categories import BY_KEY, CATEGORIES, CATEGORY_KEYS, SCHEMAS, validate


def failed_rules(key, fields):
    return {c["rule"] for c in validate(key, fields) if not c["ok"]}


def test_catalogue_complet():
    assert len(CATEGORIES) == 32
    assert len(set(CATEGORY_KEYS)) == 32, "chaque catégorie doit avoir une clé unique"
    assert "autre" in BY_KEY and not BY_KEY["autre"].fields


@pytest.mark.parametrize("category", [c for c in CATEGORIES if c.fields], ids=lambda c: c.key)
def test_chaque_categorie_est_bien_definie(category):
    names = [f.name for f in category.fields]
    assert len(names) == len(set(names)), "pas de champ en double"
    assert all(f.type in {"text", "date", "amount", "int"} for f in category.fields)
    assert category.keywords, "des mots-clés sont nécessaires pour le mode secours"
    assert set(SCHEMAS[category.key].model_fields) == set(names)


def test_facture_coherente_passe_tous_les_controles():
    fields = {"date": "04/01/2026", "ice": "001234567000089", "montant_ht": 1000.0, "tva": 200.0, "montant_ttc": 1200.0}
    assert failed_rules("facture", fields) == set()


def test_facture_ht_tva_ttc_incoherents():
    assert "HT + TVA = TTC" in failed_rules("facture", {"montant_ht": 1000.0, "tva": 200.0, "montant_ttc": 1300.0})


def test_ice_doit_avoir_15_chiffres():
    assert "ICE à 15 chiffres" in failed_rules("facture", {"ice": "12345"})


def test_date_invalide_detectee():
    assert "Format de date (Date)" in failed_rules("facture", {"date": "2026-01-04"})


def test_bulletin_de_paie_brut_moins_retenues():
    ok = {"salaire_brut": 9000.0, "total_retenues": 1000.0, "salaire_net": 8000.0}
    ko = {"salaire_brut": 9000.0, "total_retenues": 1000.0, "salaire_net": 7500.0}
    assert failed_rules("bulletin_paie", ok) == set()
    assert "Brut - retenues = net" in failed_rules("bulletin_paie", ko)


def test_releve_bancaire_solde():
    fields = {"solde_initial": 1000.0, "total_credits": 500.0, "total_debits": 200.0, "solde_final": 1300.0}
    assert failed_rules("releve_bancaire", fields) == set()
    fields["solde_final"] = 1400.0
    assert "Solde initial + crédits - débits = solde final" in failed_rules("releve_bancaire", fields)


def test_releve_bancaire_numero_de_compte_partiel_seulement():
    assert "4 derniers chiffres seulement" in failed_rules("releve_bancaire", {"compte_fin": "1234567890123456"})


def test_devis_validite_apres_la_date():
    assert failed_rules("devis", {"date": "01/10/2026", "date_validite": "01/11/2026"}) == set()
    assert "Validité postérieure à la date du devis" in failed_rules(
        "devis", {"date": "01/10/2026", "date_validite": "01/09/2026"})


def test_piece_identite_expiree():
    assert "Document en cours de validité" in failed_rules("piece_identite", {"date_expiration": "01/01/2020"})


def test_moyenne_entre_0_et_20():
    assert "Moyenne entre 0 et 20" in failed_rules("releve_notes", {"moyenne": 24})


def test_formulaire_email_et_telephone():
    assert failed_rules("formulaire", {"email": "sara@exemple.ma", "telephone": "06 12 34 56 78"}) == set()
    assert {"Format de l'e-mail", "Téléphone marocain"} <= failed_rules(
        "formulaire", {"email": "pas-un-email", "telephone": "123"})


def test_champs_vides_ne_declenchent_aucun_controle():
    assert validate("facture", {}) == []


def test_quittance_loyer_plus_charges():
    assert failed_rules("quittance_loyer", {"loyer": 3000.0, "charges": 200.0, "montant_total": 3200.0}) == set()
    assert "Loyer + charges = total" in failed_rules(
        "quittance_loyer", {"loyer": 3000.0, "charges": 200.0, "montant_total": 3500.0})


def test_assurance_fin_apres_debut():
    assert "Fin de garantie après le début" in failed_rules(
        "assurance", {"date_debut": "01/09/2026", "date_fin": "01/09/2025"})


def test_virement_numero_de_compte_partiel():
    assert "4 derniers chiffres seulement" in failed_rules("virement", {"compte_fin": "011780000012345678901234"})
