import re
import time
from datetime import datetime

from pydantic import BaseModel

from app.services.llm import generate_json

MAX_CHARS = 8000


# ---------- Schéma des champs, propre à chaque catégorie ----------
class FactureFields(BaseModel):
    numero_facture: str | None
    date: str | None
    fournisseur: str | None
    ice: str | None
    client: str | None
    montant_ht: float | None
    tva: float | None
    montant_ttc: float | None
    devise: str | None


class AttestationFields(BaseModel):
    type_attestation: str | None
    beneficiaire: str | None
    organisme: str | None
    date: str | None
    signataire: str | None


class FormulaireFields(BaseModel):
    type_formulaire: str | None
    organisme: str | None
    nom: str | None
    prenom: str | None
    date_naissance: str | None
    email: str | None
    telephone: str | None
    date: str | None


SCHEMAS = {"facture": FactureFields, "attestation": AttestationFields, "formulaire": FormulaireFields}

FIELD_GUIDE = {
    "facture": """- numero_facture : le numéro de la facture
- date : la date d'émission de la facture
- fournisseur : l'entreprise qui émet la facture
- ice : l'Identifiant Commun de l'Entreprise du fournisseur (15 chiffres)
- client : le destinataire de la facture
- montant_ht : le montant hors taxes
- tva : le montant de la TVA (en argent, pas le taux)
- montant_ttc : le montant toutes taxes comprises (total à payer)
- devise : la devise (DH, EUR, USD...)""",
    "attestation": """- type_attestation : le type (attestation de travail, de scolarité, de stage, de salaire...)
- beneficiaire : le nom complet de la personne concernée, sans civilité (M., Mme)
- organisme : l'organisme qui délivre l'attestation
- date : la date à laquelle l'attestation est délivrée
- signataire : la fonction de la personne qui signe (ex. Le Directeur)""",
    "formulaire": """- type_formulaire : le titre ou l'objet du formulaire
- organisme : l'organisme concerné
- nom : le nom de famille rempli
- prenom : le prénom rempli
- date_naissance : la date de naissance remplie
- email : l'adresse e-mail remplie
- telephone : le numéro de téléphone rempli
- date : la date de la demande""",
}

PROMPT = """Tu extrais des informations d'un document de type « {category} » (contexte marocain et francophone).

Règles :
- Recopie les valeurs telles qu'elles apparaissent dans le document. N'invente jamais rien.
- Si une information est absente ou illisible, mets null.
- Dates au format JJ/MM/AAAA.
- Montants : nombres décimaux, sans devise ni espace (exemple : 1574.0).
- Le texte peut contenir des erreurs d'OCR : corrige seulement les erreurs évidentes.

Champs à extraire :
{guide}

Texte du document entre les balises :
<<<DEBUT>>>
{text}
<<<FIN>>>
"""


# ---------- Contrôles métier ----------
DATE_FIELDS = {"date", "date_naissance"}
EMAIL_RE = re.compile(r"^[\w.+-]+@[\w-]+(\.[\w-]+)+$")
PHONE_RE = re.compile(r"^(\+212|0)[5-7]\d{8}$")


def _valid_date(value: str) -> bool:
    try:
        datetime.strptime(value, "%d/%m/%Y")
        return True
    except (TypeError, ValueError):
        return False


def validate(category: str, fields: dict) -> list[dict]:
    """Vérifie la cohérence des champs extraits. Chaque contrôle renvoie ok=True/False."""
    checks = []

    def add(rule, ok, message, concerned):
        checks.append({"rule": rule, "ok": bool(ok), "message": message, "fields": concerned})

    for name in DATE_FIELDS & fields.keys():
        if fields[name]:
            add(f"Format de date ({name})", _valid_date(fields[name]),
                "Date valide" if _valid_date(fields[name]) else f"Date invalide : {fields[name]}", [name])

    if category == "facture":
        ht, tva, ttc = fields.get("montant_ht"), fields.get("tva"), fields.get("montant_ttc")
        if None not in (ht, tva, ttc):
            ok = abs(ht + tva - ttc) <= 0.05
            add("HT + TVA = TTC", ok,
                "Montants cohérents" if ok else f"{ht} + {tva} = {round(ht + tva, 2)} ≠ {ttc}",
                ["montant_ht", "tva", "montant_ttc"])
        if fields.get("ice"):
            digits = re.sub(r"\D", "", fields["ice"])
            ok = len(digits) == 15
            add("ICE à 15 chiffres", ok, "ICE valide" if ok else f"ICE de {len(digits)} chiffres", ["ice"])

    if category == "formulaire":
        if fields.get("email"):
            ok = bool(EMAIL_RE.match(fields["email"]))
            add("Format de l'e-mail", ok, "E-mail valide" if ok else "E-mail invalide", ["email"])
        if fields.get("telephone"):
            phone = re.sub(r"[\s.-]", "", fields["telephone"])
            ok = bool(PHONE_RE.match(phone))
            add("Téléphone marocain", ok, "Numéro valide" if ok else "Numéro invalide", ["telephone"])

    return checks


# ---------- Point d'entrée ----------
def extract_fields(text: str, category: str) -> dict:
    """Extrait les champs importants selon la catégorie du document."""
    start = time.perf_counter()
    result = {"category": category, "fields": {}, "checks": [], "missing": [], "method": "none", "error": ""}

    schema = SCHEMAS.get(category)
    if schema is None or not text or not text.strip():
        result["duration_ms"] = 0
        return result  # « autre » ou document vide : rien à extraire

    try:
        answer = generate_json(
            PROMPT.format(category=category, guide=FIELD_GUIDE[category], text=text[:MAX_CHARS]), schema
        )
        fields = answer["data"].model_dump()
        result["fields"] = fields
        result["missing"] = [k for k, v in fields.items() if v in (None, "")]
        result["checks"] = validate(category, fields)
        result["method"] = "llm"
        result["model"] = answer["model"]
    except Exception as exc:
        result.update(method="error", error=str(exc)[:300])

    result["duration_ms"] = int((time.perf_counter() - start) * 1000)
    return result
