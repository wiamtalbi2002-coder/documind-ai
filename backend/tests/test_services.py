"""Tests de la classification et de l'extraction (Gemini simulé)."""
from app.services.classifier import classify, classify_with_keywords
from app.services.extractor import extract_fields


# ---------- Classification ----------
def test_mots_cles_bulletin_de_paie():
    assert classify_with_keywords("BULLETIN DE PAIE - salaire brut 9000 - CNSS - net a payer")["category"] == "bulletin_paie"


def test_mots_cles_devis():
    assert classify_with_keywords("DEVIS N° 12 - offre de prix - bon pour accord")["category"] == "devis"


def test_mots_cles_texte_sans_indice():
    result = classify_with_keywords("Le ciel est bleu aujourd'hui.")
    assert result["category"] == "autre" and result["confidence"] == 0.0


def test_classification_par_l_ia(fake_llm):
    fake_llm(category="contrat")
    result = classify("Entre les soussignés... il a été convenu ce qui suit")
    assert result["category"] == "contrat"
    assert result["method"] == "llm"


def test_secours_par_mots_cles_si_ia_indisponible(fake_llm):
    fake_llm(fail=True)
    result = classify("FACTURE N° 42 - net à payer : 1 200 DH")
    assert result["category"] == "facture"
    assert result["method"] == "keywords_fallback"
    assert "IA indisponible" in result["reason"]


def test_document_vide():
    result = classify("   ")
    assert result["category"] == "autre" and result["method"] == "none"


# ---------- Extraction ----------
def test_extraction_et_controles(fake_llm):
    fake_llm(fields={"salaire_brut": 9000.0, "total_retenues": 1000.0, "salaire_net": 7500.0})
    result = extract_fields("Bulletin de paie ...", "bulletin_paie")
    assert result["method"] == "llm"
    assert result["fields"]["salaire_brut"] == 9000.0
    assert "employeur" in result["missing"]
    assert any(c["rule"] == "Brut - retenues = net" and not c["ok"] for c in result["checks"])


def test_categorie_autre_sans_extraction():
    result = extract_fields("Un cours de statistiques", "autre")
    assert result["method"] == "none" and result["fields"] == {}


def test_erreur_de_l_ia_signalee(fake_llm):
    fake_llm(fail=True)
    result = extract_fields("Facture ...", "facture")
    assert result["method"] == "error"
    assert "503" in result["error"]