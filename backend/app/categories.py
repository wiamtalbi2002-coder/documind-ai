"""Catalogue des catégories de documents gérées par DocuMind.

Tout est décrit ici : description pour l'IA, champs à extraire, mots-clés de secours
et contrôles métier. La classification, l'extraction, l'API et l'interface lisent ce
catalogue : ajouter une catégorie = ajouter une entrée dans CATEGORIES.
"""
import re
from dataclasses import dataclass, field
from datetime import datetime
from typing import Callable, Literal, Optional

from pydantic import BaseModel, create_model

PY_TYPES = {"text": str, "date": str, "amount": float, "int": int}


@dataclass
class Field:
    name: str
    label: str
    type: str          # text, date, amount ou int
    hint: str          # consigne donnée à l'IA


@dataclass
class Category:
    key: str
    label: str
    family: str
    icon: str          # icône Material affichée dans l'interface
    description: str   # définition donnée à l'IA pour la classification
    fields: list[Field] = field(default_factory=list)
    keywords: list[str] = field(default_factory=list)
    checks: list[Callable[[dict], Optional[dict]]] = field(default_factory=list)
    sensitive: bool = False


# ---------- Contrôles métier réutilisables ----------
def _num(value):
    try:
        return float(value)
    except (TypeError, ValueError):
        return None


def _date(value):
    try:
        return datetime.strptime(str(value), "%d/%m/%Y")
    except (TypeError, ValueError):
        return None


def _result(rule, ok, message, fields):
    return {"rule": rule, "ok": bool(ok), "message": message, "fields": fields}


def sum_check(a: str, b: str, total: str, rule: str):
    """a + b = total (ex. HT + TVA = TTC)."""
    def check(f):
        x, y, z = _num(f.get(a)), _num(f.get(b)), _num(f.get(total))
        if None in (x, y, z):
            return None
        ok = abs(x + y - z) <= 0.05
        return _result(rule, ok, "Montants cohérents" if ok else f"{x} + {y} = {round(x + y, 2)} ≠ {z}", [a, b, total])
    return check


def diff_check(a: str, b: str, result: str, rule: str):
    """a - b = result (ex. brut - retenues = net)."""
    def check(f):
        x, y, z = _num(f.get(a)), _num(f.get(b)), _num(f.get(result))
        if None in (x, y, z):
            return None
        ok = abs(x - y - z) <= 0.05
        return _result(rule, ok, "Montants cohérents" if ok else f"{x} - {y} = {round(x - y, 2)} ≠ {z}", [a, b, result])
    return check


def balance_check(start: str, credits: str, debits: str, end: str):
    """solde initial + crédits - débits = solde final."""
    def check(f):
        s, c, d, e = (_num(f.get(k)) for k in (start, credits, debits, end))
        if None in (s, c, d, e):
            return None
        ok = abs(s + c - d - e) <= 0.05
        msg = "Solde cohérent" if ok else f"{s} + {c} - {d} = {round(s + c - d, 2)} ≠ {e}"
        return _result("Solde initial + crédits - débits = solde final", ok, msg, [start, credits, debits, end])
    return check


def range_check(name: str, low: float, high: float, rule: str):
    def check(f):
        x = _num(f.get(name))
        if x is None:
            return None
        ok = low <= x <= high
        return _result(rule, ok, "Valeur plausible" if ok else f"{x} hors de l'intervalle [{low} ; {high}]", [name])
    return check


def date_order_check(first: str, second: str, rule: str):
    def check(f):
        d1, d2 = _date(f.get(first)), _date(f.get(second))
        if not d1 or not d2:
            return None
        ok = d1 <= d2
        return _result(rule, ok, "Dates cohérentes" if ok else f"{f.get(first)} est après {f.get(second)}", [first, second])
    return check


def digits_check(name: str, length: int, rule: str):
    def check(f):
        if not f.get(name):
            return None
        digits = re.sub(r"\D", "", str(f[name]))
        ok = len(digits) == length
        return _result(rule, ok, "Format valide" if ok else f"{len(digits)} chiffres au lieu de {length}", [name])
    return check


def regex_check(name: str, pattern: str, rule: str, cleanup: str = ""):
    compiled = re.compile(pattern)

    def check(f):
        if not f.get(name):
            return None
        value = re.sub(cleanup, "", str(f[name])) if cleanup else str(f[name])
        ok = bool(compiled.match(value))
        return _result(rule, ok, "Format valide" if ok else "Format invalide", [name])
    return check


def not_expired_check(name: str):
    def check(f):
        d = _date(f.get(name))
        if not d:
            return None
        ok = d >= datetime.now()
        return _result("Document en cours de validité", ok, "Valide" if ok else f"Expiré depuis le {f.get(name)}", [name])
    return check


EMAIL = regex_check("email", r"^[\w.+-]+@[\w-]+(\.[\w-]+)+$", "Format de l'e-mail")
PHONE = regex_check("telephone", r"^(\+212|0)[5-7]\d{8}$", "Téléphone marocain", cleanup=r"[\s.-]")
ICE = digits_check("ice", 15, "ICE à 15 chiffres")
HT_TVA_TTC = sum_check("montant_ht", "tva", "montant_ttc", "HT + TVA = TTC")

# Champs communs
F = Field
AMOUNTS = [
    F("montant_ht", "Montant HT", "amount", "le montant hors taxes"),
    F("tva", "TVA", "amount", "le montant de la TVA (en argent, pas le taux)"),
    F("montant_ttc", "Montant TTC", "amount", "le montant toutes taxes comprises"),
]


# ---------- Le catalogue ----------
CATEGORIES: list[Category] = [
    # ----- Finance et achats -----
    Category(
        "facture", "Facture", "Finance et achats", ":material/receipt_long:",
        "demande de paiement émise par un fournisseur après une vente (numéro de facture, montants HT, TVA, TTC, ICE). "
        "Une note d'honoraires est aussi une facture.",
        [F("numero_facture", "N° de facture", "text", "le numéro de la facture"),
         F("date", "Date", "date", "la date d'émission"),
         F("fournisseur", "Fournisseur", "text", "l'entreprise qui émet la facture"),
         F("ice", "ICE", "text", "l'Identifiant Commun de l'Entreprise du fournisseur (15 chiffres)"),
         F("client", "Client", "text", "le destinataire de la facture"),
         *AMOUNTS,
         F("devise", "Devise", "text", "la devise (DH, EUR, USD...)")],
        ["facture", "invoice", "net à payer", "total à payer", "note d'honoraires"],
        [HT_TVA_TTC, ICE],
    ),
    Category(
        "devis", "Devis", "Finance et achats", ":material/request_quote:",
        "proposition de prix AVANT une vente, avec une durée de validité ; ne demande pas de paiement.",
        [F("numero_devis", "N° de devis", "text", "le numéro du devis"),
         F("date", "Date", "date", "la date du devis"),
         F("date_validite", "Valable jusqu'au", "date", "la date de fin de validité (calcule-la si une durée est indiquée)"),
         F("fournisseur", "Fournisseur", "text", "l'entreprise qui propose le devis"),
         F("client", "Client", "text", "le destinataire du devis"),
         *AMOUNTS],
        ["devis", "offre de prix", "validité de l'offre", "proposition commerciale", "bon pour accord"],
        [HT_TVA_TTC, date_order_check("date", "date_validite", "Validité postérieure à la date du devis")],
    ),
    Category(
        "bon_commande", "Bon de commande", "Finance et achats", ":material/shopping_cart:",
        "document par lequel un client COMMANDE des produits ou services à un fournisseur.",
        [F("numero_commande", "N° de commande", "text", "le numéro du bon de commande"),
         F("date", "Date", "date", "la date de la commande"),
         F("acheteur", "Acheteur", "text", "l'organisation qui passe la commande"),
         F("fournisseur", "Fournisseur", "text", "le fournisseur à qui l'on commande"),
         F("date_livraison", "Livraison souhaitée", "date", "la date de livraison souhaitée"),
         *AMOUNTS],
        ["bon de commande", "commande n", "purchase order", "veuillez nous livrer", "merci de nous livrer"],
        [HT_TVA_TTC, date_order_check("date", "date_livraison", "Livraison après la commande")],
    ),
    Category(
        "bon_livraison", "Bon de livraison", "Finance et achats", ":material/local_shipping:",
        "document qui accompagne une livraison et liste les articles livrés, sans montant à payer.",
        [F("numero_livraison", "N° de bon de livraison", "text", "le numéro du bon de livraison"),
         F("date", "Date de livraison", "date", "la date de livraison"),
         F("fournisseur", "Fournisseur", "text", "l'entreprise qui livre"),
         F("client", "Client", "text", "le destinataire de la livraison"),
         F("numero_commande", "N° de commande", "text", "le numéro de commande associé"),
         F("nombre_articles", "Nombre d'articles", "int", "le nombre total d'articles livrés")],
        ["bon de livraison", "livraison n", "delivery note", "articles livrés", "reçu conforme"],
        [range_check("nombre_articles", 1, 100000, "Nombre d'articles plausible")],
    ),
    Category(
        "recu", "Reçu / ticket de caisse", "Finance et achats", ":material/receipt:",
        "ticket de caisse ou reçu prouvant un paiement déjà effectué dans un commerce.",
        [F("commercant", "Commerçant", "text", "le magasin ou le commerce"),
         F("date", "Date", "date", "la date de l'achat"),
         F("heure", "Heure", "text", "l'heure de l'achat (HH:MM)"),
         F("montant_total", "Montant total", "amount", "le montant total payé"),
         F("moyen_paiement", "Moyen de paiement", "text", "espèces, carte bancaire, chèque..."),
         F("devise", "Devise", "text", "la devise")],
        ["ticket", "reçu", "caisse", "merci de votre visite", "espèces", "rendu monnaie"],
        [range_check("montant_total", 0, 1_000_000, "Montant plausible")],
    ),
    Category(
        "facture_service", "Facture eau / électricité / télécom", "Finance et achats", ":material/bolt:",
        "facture d'un service à abonnement : eau, électricité, gaz, internet ou téléphone (Lydec, Redal, Amendis, ONEE, IAM, Orange, inwi...).",
        [F("fournisseur", "Fournisseur", "text", "le fournisseur du service"),
         F("type_service", "Service", "text", "eau, électricité, internet, téléphone..."),
         F("numero_contrat", "N° de contrat / client", "text", "le numéro de contrat ou de client"),
         F("titulaire", "Titulaire", "text", "le titulaire de l'abonnement"),
         F("periode", "Période", "text", "la période facturée"),
         F("consommation", "Consommation", "text", "la consommation avec son unité (kWh, m3, Go...)"),
         F("date_echeance", "Date limite de paiement", "date", "la date limite de paiement"),
         F("montant_ttc", "Montant TTC", "amount", "le montant total à payer")],
        ["kwh", "m3", "consommation", "lydec", "redal", "amendis", "onee", "abonnement", "index"],
        [range_check("montant_ttc", 0, 100_000, "Montant plausible")],
    ),
    Category(
        "releve_bancaire", "Relevé bancaire", "Finance et achats", ":material/account_balance:",
        "relevé des opérations d'un compte bancaire sur une période (soldes, crédits, débits).",
        [F("banque", "Banque", "text", "le nom de la banque"),
         F("titulaire", "Titulaire", "text", "le titulaire du compte"),
         F("compte_fin", "Compte (4 derniers chiffres)", "text",
           "UNIQUEMENT les 4 derniers chiffres du numéro de compte, jamais le numéro complet"),
         F("periode_debut", "Début de période", "date", "le premier jour de la période"),
         F("periode_fin", "Fin de période", "date", "le dernier jour de la période"),
         F("solde_initial", "Solde initial", "amount", "le solde au début de la période"),
         F("total_credits", "Total des crédits", "amount", "le total des crédits"),
         F("total_debits", "Total des débits", "amount", "le total des débits"),
         F("solde_final", "Solde final", "amount", "le solde à la fin de la période")],
        ["relevé de compte", "solde", "crédit", "débit", "rib", "agence"],
        [balance_check("solde_initial", "total_credits", "total_debits", "solde_final"),
         date_order_check("periode_debut", "periode_fin", "Période cohérente"),
         digits_check("compte_fin", 4, "4 derniers chiffres seulement")],
        sensitive=True,
    ),
    # ----- RH et administratif -----
    Category(
        "attestation", "Attestation", "RH et administratif", ":material/workspace_premium:",
        "document qui CERTIFIE un fait : attestation de travail, de salaire, de scolarité, de stage, de résidence, de paiement...",
        [F("type_attestation", "Type d'attestation", "text", "le type (travail, scolarité, stage, salaire, résidence...)"),
         F("beneficiaire", "Bénéficiaire", "text", "le nom complet de la personne concernée, sans civilité"),
         F("organisme", "Organisme", "text", "l'organisme qui délivre l'attestation"),
         F("date", "Date", "date", "la date de délivrance"),
         F("signataire", "Signataire", "text", "la fonction de la personne qui signe")],
        ["attestation", "atteste", "certifie", "pour servir et valoir", "soussigné"],
    ),
    Category(
        "bulletin_paie", "Bulletin de paie", "RH et administratif", ":material/payments:",
        "fiche de paie mensuelle d'un salarié : salaire brut, cotisations (CNSS, AMO, IR) et salaire net.",
        [F("employeur", "Employeur", "text", "l'entreprise qui verse le salaire"),
         F("salarie", "Salarié", "text", "le nom complet du salarié"),
         F("matricule", "Matricule", "text", "le matricule du salarié"),
         F("periode", "Période", "text", "le mois de paie (ex. Octobre 2026)"),
         F("salaire_brut", "Salaire brut", "amount", "le salaire brut"),
         F("total_retenues", "Total des retenues", "amount", "le total des cotisations et retenues"),
         F("salaire_net", "Salaire net", "amount", "le net à payer au salarié")],
        ["bulletin de paie", "salaire brut", "net à payer", "cnss", "amo", "ir", "matricule"],
        [diff_check("salaire_brut", "total_retenues", "salaire_net", "Brut - retenues = net")],
        sensitive=True,
    ),
    Category(
        "contrat", "Contrat", "RH et administratif", ":material/handshake:",
        "accord signé entre deux parties : contrat de travail, de bail (location), de prestation, de vente...",
        [F("type_contrat", "Type de contrat", "text", "travail (CDI, CDD), bail, prestation..."),
         F("partie_1", "Première partie", "text", "l'employeur, le bailleur ou le prestataire"),
         F("partie_2", "Seconde partie", "text", "le salarié, le locataire ou le client"),
         F("date_signature", "Date de signature", "date", "la date de signature"),
         F("date_debut", "Date de début", "date", "la date de prise d'effet"),
         F("date_fin", "Date de fin", "date", "la date de fin (null si durée indéterminée)"),
         F("montant", "Montant", "amount", "le loyer, le salaire ou le prix prévu au contrat")],
        ["contrat", "entre les soussignés", "article 1", "il a été convenu", "bailleur", "locataire", "durée"],
        [date_order_check("date_debut", "date_fin", "Fin après le début")],
    ),
    Category(
        "formulaire", "Formulaire", "RH et administratif", ":material/assignment:",
        "document comportant des champs à remplir : demande, inscription, déclaration, candidature...",
        [F("type_formulaire", "Type de formulaire", "text", "le titre ou l'objet du formulaire"),
         F("organisme", "Organisme", "text", "l'organisme concerné"),
         F("nom", "Nom", "text", "le nom de famille rempli"),
         F("prenom", "Prénom", "text", "le prénom rempli"),
         F("date_naissance", "Date de naissance", "date", "la date de naissance remplie"),
         F("email", "E-mail", "text", "l'adresse e-mail remplie"),
         F("telephone", "Téléphone", "text", "le numéro de téléphone rempli"),
         F("date", "Date de la demande", "date", "la date de la demande")],
        ["formulaire", "à remplir", "cochez", "signature du demandeur", "date de naissance", "demande de"],
        [EMAIL, PHONE],
    ),
    Category(
        "courrier", "Courrier / e-mail", "RH et administratif", ":material/mail:",
        "lettre ou e-mail adressé à quelqu'un (relance, réclamation, information, convocation...).",
        [F("expediteur", "Expéditeur", "text", "la personne ou l'organisation qui écrit"),
         F("destinataire", "Destinataire", "text", "la personne ou l'organisation à qui l'on écrit"),
         F("date", "Date", "date", "la date du courrier"),
         F("objet", "Objet", "text", "l'objet du courrier"),
         F("reference", "Référence", "text", "la référence citée (n° de dossier, de facture...)")],
        ["objet :", "madame, monsieur", "cordialement", "veuillez agréer", "de :", "à :"],
    ),
    # ----- Éducation -----
    Category(
        "releve_notes", "Relevé de notes / diplôme", "Éducation", ":material/school:",
        "relevé de notes, bulletin scolaire ou diplôme délivré par un établissement d'enseignement.",
        [F("etablissement", "Établissement", "text", "l'école ou l'université"),
         F("etudiant", "Étudiant", "text", "le nom complet de l'étudiant"),
         F("filiere", "Filière / diplôme", "text", "la filière, le niveau ou l'intitulé du diplôme"),
         F("annee", "Année universitaire", "text", "l'année (ex. 2025-2026)"),
         F("moyenne", "Moyenne générale", "amount", "la moyenne générale sur 20"),
         F("mention", "Mention", "text", "la mention (passable, assez bien, bien, très bien)"),
         F("decision", "Décision", "text", "admis, ajourné, redouble...")],
        ["relevé de notes", "moyenne", "mention", "semestre", "module", "admis", "diplôme"],
        [range_check("moyenne", 0, 20, "Moyenne entre 0 et 20")],
    ),
    # ----- Documents sensibles -----
    Category(
        "piece_identite", "Pièce d'identité", "Documents sensibles", ":material/badge:",
        "carte nationale d'identité (CIN), passeport, carte de séjour ou permis de conduire.",
        [F("type_piece", "Type de pièce", "text", "CIN, passeport, permis..."),
         F("nom", "Nom", "text", "le nom de famille"),
         F("prenom", "Prénom", "text", "le prénom"),
         F("date_naissance", "Date de naissance", "date", "la date de naissance"),
         F("date_expiration", "Date d'expiration", "date", "la date de fin de validité"),
         F("numero_partiel", "N° (3 derniers caractères)", "text",
           "UNIQUEMENT les 3 derniers caractères du numéro du document, jamais le numéro complet")],
        ["carte nationale", "royaume du maroc", "passeport", "valable jusqu'au", "né le", "cin"],
        [not_expired_check("date_expiration"),
         date_order_check("date_naissance", "date_expiration", "Naissance avant expiration")],
        sensitive=True,
    ),
    Category(
        "document_medical", "Document médical", "Documents sensibles", ":material/medical_services:",
        "ordonnance, certificat médical ou arrêt de travail rédigé par un médecin.",
        [F("type_document", "Type de document", "text", "ordonnance, certificat médical, arrêt de travail..."),
         F("medecin", "Médecin", "text", "le nom du médecin"),
         F("patient", "Patient", "text", "le nom du patient"),
         F("date", "Date", "date", "la date du document"),
         F("duree_arret_jours", "Durée d'arrêt (jours)", "int", "le nombre de jours d'arrêt s'il y en a un")],
        ["ordonnance", "docteur", "dr.", "certificat médical", "arrêt de travail", "posologie"],
        [range_check("duree_arret_jours", 0, 365, "Durée d'arrêt plausible")],
        sensitive=True,
    ),
    # ----- Fiscalité, véhicule et juridique -----
    Category(
        "avis_imposition", "Avis d'imposition / document fiscal", "Fiscalité, véhicule et juridique", ":material/account_balance_wallet:",
        "avis d'imposition, déclaration fiscale ou relevé d'impôt (IR, taxe d'habitation, taxe professionnelle, DGI).",
        [F("administration", "Administration", "text", "l'administration fiscale émettrice (ex. DGI)"),
         F("contribuable", "Contribuable", "text", "le nom du contribuable (personne ou entreprise)"),
         F("type_impot", "Type d'impôt", "text", "IR, taxe d'habitation, taxe professionnelle..."),
         F("annee", "Année d'imposition", "text", "l'année concernée (ex. 2025)"),
         F("montant", "Montant à payer", "amount", "le montant de l'impôt à payer"),
         F("date_limite", "Date limite de paiement", "date", "la date limite de paiement")],
        ["avis d'imposition", "impôt", "contribuable", "dgi", "direction générale des impôts", "taxe d'habitation"],
        [range_check("montant", 0, 10_000_000, "Montant plausible")],
        sensitive=True,
    ),
    Category(
        "carte_grise", "Carte grise", "Fiscalité, véhicule et juridique", ":material/directions_car:",
        "certificat d'immatriculation d'un véhicule (carte grise).",
        [F("immatriculation", "Immatriculation", "text", "le numéro d'immatriculation du véhicule"),
         F("marque", "Marque", "text", "la marque du véhicule"),
         F("modele", "Modèle", "text", "le modèle ou type commercial"),
         F("titulaire", "Titulaire", "text", "le propriétaire du véhicule"),
         F("date_mise_circulation", "Première mise en circulation", "date", "la date de première mise en circulation"),
         F("carburant", "Carburant", "text", "essence, diesel, électrique, hybride...")],
        ["certificat d'immatriculation", "carte grise", "immatriculation", "mise en circulation", "carrosserie", "puissance fiscale"],
    ),
    Category(
        "acte_juridique", "Acte juridique", "Fiscalité, véhicule et juridique", ":material/gavel:",
        "jugement, décision de justice, acte notarié, procuration ou mise en demeure.",
        [F("type_acte", "Type d'acte", "text", "jugement, acte notarié, procuration, mise en demeure..."),
         F("autorite", "Autorité", "text", "le tribunal, le notaire ou l'avocat qui établit l'acte"),
         F("partie_1", "Première partie", "text", "le demandeur, le mandant ou le vendeur"),
         F("partie_2", "Seconde partie", "text", "le défendeur, le mandataire ou l'acheteur"),
         F("date", "Date", "date", "la date de l'acte"),
         F("reference", "Référence", "text", "le numéro de dossier, de rôle ou de répertoire")],
        ["tribunal", "jugement", "notaire", "procuration", "mise en demeure", "par ces motifs", "audience"],
    ),
    # ----- Travail et déplacements -----
    Category(
        "note_frais", "Note de frais", "Travail et déplacements", ":material/request_page:",
        "note de frais d'un salarié qui demande le remboursement de dépenses professionnelles.",
        [F("salarie", "Salarié", "text", "le salarié qui demande le remboursement"),
         F("entreprise", "Entreprise", "text", "l'entreprise qui rembourse"),
         F("date", "Date", "date", "la date de la note de frais"),
         F("motif", "Motif", "text", "le motif des dépenses (mission, déplacement...)"),
         F("montant_total", "Montant total", "amount", "le total à rembourser"),
         F("devise", "Devise", "text", "la devise")],
        ["note de frais", "frais de déplacement", "frais de mission", "justificatifs", "à rembourser"],
        [range_check("montant_total", 0, 1_000_000, "Montant plausible")],
    ),
    Category(
        "ordre_mission", "Ordre de mission", "Travail et déplacements", ":material/flight_takeoff:",
        "ordre de mission autorisant un salarié à se déplacer pour son travail.",
        [F("salarie", "Salarié", "text", "le salarié envoyé en mission"),
         F("organisme", "Organisme", "text", "l'organisme qui délivre l'ordre de mission"),
         F("destination", "Destination", "text", "le lieu de la mission"),
         F("objet", "Objet", "text", "l'objet de la mission"),
         F("date_debut", "Date de départ", "date", "la date de début de la mission"),
         F("date_fin", "Date de retour", "date", "la date de fin de la mission"),
         F("moyen_transport", "Moyen de transport", "text", "avion, train, voiture de service...")],
        ["ordre de mission", "est autorisé à se rendre", "mission", "moyen de transport", "frais de séjour"],
        [date_order_check("date_debut", "date_fin", "Retour après le départ")],
    ),
    Category(
        "billet_voyage", "Billet / réservation de voyage", "Travail et déplacements", ":material/confirmation_number:",
        "billet ou confirmation de réservation de transport (avion, train, bus) ou d'hôtel.",
        [F("transporteur", "Transporteur / hôtel", "text", "la compagnie, l'ONCF, CTM, ou l'hôtel"),
         F("passager", "Passager", "text", "le nom du voyageur"),
         F("reference", "Référence", "text", "le numéro de réservation ou de billet"),
         F("depart", "Départ", "text", "la ville ou la gare de départ"),
         F("arrivee", "Arrivée", "text", "la ville ou la gare d'arrivée"),
         F("date_depart", "Date de départ", "date", "la date du voyage"),
         F("heure_depart", "Heure de départ", "text", "l'heure de départ (HH:MM)"),
         F("prix", "Prix", "amount", "le prix payé")],
        ["billet", "embarquement", "réservation", "passager", "voiture", "siège", "vol n", "oncf"],
        [range_check("prix", 0, 200_000, "Prix plausible")],
    ),
    Category(
        "planning", "Planning / emploi du temps", "Travail et déplacements", ":material/calendar_month:",
        "planning, emploi du temps, calendrier ou programme d'événement.",
        [F("titre", "Titre", "text", "le titre du planning"),
         F("organisme", "Organisme", "text", "l'organisme concerné"),
         F("periode", "Période", "text", "la période couverte (semaine, mois, semestre...)"),
         F("nombre_seances", "Nombre de séances", "int", "le nombre de séances ou de créneaux listés")],
        ["emploi du temps", "planning", "lundi", "mardi", "mercredi", "créneau", "séance", "calendrier"],
        [range_check("nombre_seances", 0, 1000, "Nombre de séances plausible")],
    ),
    # ----- Logement, assurance et paiements -----
    Category(
        "quittance_loyer", "Quittance de loyer", "Logement, assurance et paiements", ":material/home:",
        "quittance de loyer : reçu par lequel le bailleur confirme le paiement du loyer d'un mois.",
        [F("bailleur", "Bailleur", "text", "le propriétaire qui reçoit le loyer"),
         F("locataire", "Locataire", "text", "le locataire qui paie"),
         F("adresse", "Adresse du logement", "text", "l'adresse du logement loué"),
         F("periode", "Période", "text", "le mois payé (ex. Septembre 2026)"),
         F("loyer", "Loyer", "amount", "le montant du loyer hors charges"),
         F("charges", "Charges", "amount", "le montant des charges (0 si aucune)"),
         F("montant_total", "Total payé", "amount", "le total payé"),
         F("date", "Date", "date", "la date de la quittance")],
        ["quittance de loyer", "quittance", "loyer du mois", "charges locatives", "pour solde de tout compte"],
        [sum_check("loyer", "charges", "montant_total", "Loyer + charges = total")],
    ),
    Category(
        "assurance", "Assurance", "Logement, assurance et paiements", ":material/shield:",
        "police d'assurance, attestation d'assurance ou carte verte (auto, habitation, santé...).",
        [F("assureur", "Assureur", "text", "la compagnie d'assurance"),
         F("assure", "Assuré", "text", "la personne ou l'entreprise assurée"),
         F("type_assurance", "Type d'assurance", "text", "automobile, habitation, santé, responsabilité civile..."),
         F("numero_police", "N° de police", "text", "le numéro de contrat ou de police"),
         F("date_debut", "Début de validité", "date", "la date de début de la garantie"),
         F("date_fin", "Fin de validité", "date", "la date de fin de la garantie"),
         F("immatriculation", "Immatriculation", "text", "l'immatriculation du véhicule assuré (null si non concerné)")],
        ["assurance", "assuré", "assureur", "police n", "garanties", "carte verte", "prime"],
        [date_order_check("date_debut", "date_fin", "Fin de garantie après le début")],
    ),
    Category(
        "virement", "Virement / avis de paiement", "Logement, assurance et paiements", ":material/swap_horiz:",
        "ordre de virement, avis de virement ou preuve de paiement bancaire.",
        [F("banque", "Banque", "text", "la banque émettrice"),
         F("donneur_ordre", "Donneur d'ordre", "text", "celui qui envoie l'argent"),
         F("beneficiaire", "Bénéficiaire", "text", "celui qui reçoit l'argent"),
         F("compte_fin", "Compte bénéficiaire (4 derniers chiffres)", "text",
           "UNIQUEMENT les 4 derniers chiffres du compte du bénéficiaire, jamais le numéro complet"),
         F("montant", "Montant", "amount", "le montant viré"),
         F("date", "Date d'exécution", "date", "la date du virement"),
         F("reference", "Référence / motif", "text", "la référence ou le motif du virement")],
        ["virement", "donneur d'ordre", "bénéficiaire", "avis de virement", "ordre de virement", "rib"],
        [digits_check("compte_fin", 4, "4 derniers chiffres seulement"),
         range_check("montant", 0, 100_000_000, "Montant plausible")],
        sensitive=True,
    ),
    # ----- Savoirs et communication -----
    Category(
        "cv", "CV / candidature", "Savoirs et communication", ":material/person_search:",
        "curriculum vitae ou lettre de motivation d'un candidat.",
        [F("nom_complet", "Nom complet", "text", "le nom et le prénom du candidat"),
         F("titre", "Titre / poste visé", "text", "le titre du profil ou le poste visé"),
         F("email", "E-mail", "text", "l'adresse e-mail"),
         F("telephone", "Téléphone", "text", "le numéro de téléphone"),
         F("competences", "Compétences", "text", "les principales compétences, séparées par des virgules"),
         F("langues", "Langues", "text", "les langues parlées, séparées par des virgules")],
        ["curriculum vitae", "cv", "compétences", "expérience professionnelle", "lettre de motivation", "centres d'intérêt"],
        [EMAIL, PHONE],
    ),
    Category(
        "compte_rendu", "Compte rendu / PV de réunion", "Savoirs et communication", ":material/groups:",
        "compte rendu ou procès-verbal d'une réunion, d'une assemblée ou d'un conseil.",
        [F("titre", "Titre", "text", "le titre ou l'objet de la réunion"),
         F("date", "Date", "date", "la date de la réunion"),
         F("participants", "Participants", "text", "les participants"),
         F("decisions", "Décisions", "text", "les principales décisions prises"),
         F("prochaine_reunion", "Prochaine réunion", "text", "la date ou le moment de la prochaine réunion")],
        ["compte rendu", "procès-verbal", "ordre du jour", "participants", "prochaine réunion", "décisions"],
    ),
    Category(
        "support_cours", "Cours / guide / formation", "Savoirs et communication", ":material/menu_book:",
        "cours, tutoriel, guide pratique, notice explicative ou support de formation.",
        [F("titre", "Titre", "text", "le titre du cours ou du guide"),
         F("matiere", "Matière / thème", "text", "la matière ou le thème"),
         F("niveau", "Niveau / public", "text", "le niveau ou le public visé"),
         F("auteur", "Auteur / organisme", "text", "l'auteur ou l'organisme"),
         F("chapitres", "Chapitres / étapes", "text", "les principaux chapitres ou étapes")],
        ["cours", "chapitre", "exercice", "tutoriel", "guide pratique", "étape 1", "objectifs pédagogiques"],
    ),
    Category(
        "article", "Article / presse", "Savoirs et communication", ":material/newspaper:",
        "article de presse, de blog ou de magazine.",
        [F("titre", "Titre", "text", "le titre de l'article"),
         F("auteur", "Auteur", "text", "l'auteur ou le journaliste"),
         F("source", "Source", "text", "le journal, le site ou le magazine"),
         F("date", "Date de publication", "date", "la date de publication"),
         F("sujet", "Sujet", "text", "le sujet principal en quelques mots")],
        ["article -", "publié le", "journaliste", "rédaction", "magazine", "par notre correspondant"],
    ),
    Category(
        "rapport", "Rapport / étude / mémoire", "Savoirs et communication", ":material/summarize:",
        "rapport, étude, mémoire, rapport de stage ou rapport d'activité.",
        [F("titre", "Titre", "text", "le titre du rapport"),
         F("auteur", "Auteur", "text", "l'auteur ou l'équipe"),
         F("organisme", "Organisme", "text", "l'organisme ou l'établissement"),
         F("date", "Date", "date", "la date du rapport"),
         F("resume", "Résumé", "text", "le sujet ou la conclusion principale en une phrase")],
        ["rapport", "sommaire", "méthodologie", "conclusion", "annexe", "rapport de stage", "résumé"],
    ),
    Category(
        "notice_produit", "Notice / fiche technique", "Savoirs et communication", ":material/build:",
        "notice d'utilisation, fiche technique ou fiche produit d'un appareil ou d'un produit.",
        [F("produit", "Produit", "text", "le nom du produit"),
         F("marque", "Marque", "text", "la marque"),
         F("reference", "Référence / modèle", "text", "la référence ou le modèle"),
         F("fabricant", "Fabricant", "text", "le fabricant ou le distributeur"),
         F("garantie", "Garantie", "text", "la durée de garantie")],
        ["notice d'utilisation", "fiche technique", "caractéristiques techniques", "mode d'emploi", "consignes de sécurité", "garantie"],
    ),
    # ----- Le reste -----
    Category(
        "autre", "Autre", "Autre", ":material/description:",
        "uniquement si AUCUNE autre catégorie ne convient (recette, poème, publicité, note personnelle...).",
    ),
]

BY_KEY = {c.key: c for c in CATEGORIES}
CATEGORY_KEYS = tuple(c.key for c in CATEGORIES)
CategoryKey = Literal[CATEGORY_KEYS]  # type: ignore[valid-type]


def schema_for(key: str) -> type[BaseModel] | None:
    """Modèle Pydantic des champs d'une catégorie (imposé à l'IA comme format de réponse)."""
    cat = BY_KEY.get(key)
    if not cat or not cat.fields:
        return None
    return create_model(
        f"{key.title().replace('_', '')}Fields",
        **{f.name: (Optional[PY_TYPES[f.type]], ...) for f in cat.fields},
    )


SCHEMAS = {c.key: schema_for(c.key) for c in CATEGORIES if c.fields}


def validate(key: str, fields: dict) -> list[dict]:
    """Applique les contrôles métier : format des dates + règles propres à la catégorie."""
    cat = BY_KEY.get(key)
    if not cat:
        return []
    results = []
    for f in cat.fields:
        if f.type == "date" and fields.get(f.name):
            ok = _date(fields[f.name]) is not None
            results.append(_result(f"Format de date ({f.label})", ok,
                                   "Date valide" if ok else f"Date invalide : {fields[f.name]}", [f.name]))
    for check in cat.checks:
        outcome = check(fields)
        if outcome:
            results.append(outcome)
    return results


def as_public_dict() -> list[dict]:
    """Version sérialisable du catalogue, exposée par l'API à l'interface."""
    return [
        {"key": c.key, "label": c.label, "family": c.family, "icon": c.icon, "sensitive": c.sensitive,
         "fields": [{"name": f.name, "label": f.label, "type": f.type} for f in c.fields]}
        for c in CATEGORIES
    ]