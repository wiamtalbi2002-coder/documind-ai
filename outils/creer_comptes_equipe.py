"""Crée les comptes de l'équipe DocuMind AI (rôle « utilisateur ») avec des mots de passe provisoires.

Usage (depuis le dossier backend) :  python ..\outils\creer_comptes_equipe.py
Les mots de passe sont écrits dans comptes_documind.txt (à la racine, ignoré par git),
jamais affichés ailleurs. Un compte qui existe déjà n'est pas modifié.
"""
import secrets
import string
import sys
from datetime import datetime
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "backend"))

from sqlalchemy import select  # noqa: E402

from app.db import SessionLocal  # noqa: E402
from app.models.user import AuditLog, User  # noqa: E402
from app.security import check_password_strength, hash_password  # noqa: E402

EQUIPE = [
    ("mohammed.manour", "Mohammed Manour"),
    ("youssef.ouldbouya", "Youssef Ould Bouya"),
    ("othmane.elkiassi", "Othmane El Kiassi"),
    ("kenza.galmani", "Kenza Galmani"),
    ("salma.elfataoui", "Salma Elfataoui"),
]
FICHIER = Path(__file__).resolve().parents[1] / "comptes_documind.txt"


def mot_de_passe() -> str:
    """12 caractères : lettres + chiffres, sans caractères ambigus (0/O, 1/l/I)."""
    alphabet = [c for c in string.ascii_letters + string.digits if c not in "0O1lI"]
    while True:
        mdp = "".join(secrets.choice(alphabet) for _ in range(12))
        if any(c.isdigit() for c in mdp) and any(c.isalpha() for c in mdp):
            check_password_strength(mdp)
            return mdp


def main() -> None:
    lignes = []
    with SessionLocal() as db:
        for username, nom in EQUIPE:
            if db.scalar(select(User).where(User.username == username)):
                print(f"  - {username} : existe deja (inchange)")
                continue
            mdp = mot_de_passe()
            db.add(User(username=username, full_name=nom, password_hash=hash_password(mdp), role="utilisateur"))
            db.add(AuditLog(username="script-equipe", action="creation_compte", details={"username": username,
                                                                                     "role": "utilisateur"}))
            lignes.append(f"{nom:<22} identifiant : {username:<20} mot de passe provisoire : {mdp}")
            print(f"  + {username} : cree")
        db.commit()
    if lignes:
        with FICHIER.open("a", encoding="utf-8") as f:
            f.write(f"DocuMind AI - comptes crees le {datetime.now():%d/%m/%Y %H:%M}\n")
            f.write("A envoyer a chaque membre EN PRIVE. Chacun change son mot de passe a la 1re connexion\n")
            f.write("(barre laterale > Changer mon mot de passe). Supprimez ce fichier ensuite.\n\n")
            f.write("\n".join(lignes) + "\n\n")
        print(f"\nMots de passe provisoires enregistres dans : {FICHIER}")


if __name__ == "__main__":
    main()
