"""Prépare le compte de service « n8n » de DocuMind AI et sa clé d'API.

Usage (depuis le dossier backend) :  python ..\outils\creer_compte_n8n.py <fichier_sortie.json>
- crée le compte « n8n » (rôle service) s'il n'existe pas ;
- génère une NOUVELLE clé d'API (les anciennes clés de ce compte sont révoquées) ;
- écrit dans <fichier_sortie.json> l'identifiant n8n « DocuMind API (X-API-Key) » au format
  de « n8n import:credentials ». Ce fichier contient la clé en clair : il doit être supprimé
  juste après l'import (le script demarrer/n8n s'en charge). La clé n'est jamais affichée.
"""
import json
import secrets
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "backend"))

from sqlalchemy import select, update  # noqa: E402

from app.db import SessionLocal  # noqa: E402
from app.models.user import ApiKey, AuditLog, User  # noqa: E402
from app.security import hash_password, new_api_key  # noqa: E402

CREDENTIAL_ID = "documindApiKey"            # identifiant utilisé par les nœuds HTTP des workflows
CREDENTIAL_NAME = "DocuMind API (X-API-Key)"


def main() -> None:
    sortie = Path(sys.argv[1])
    with SessionLocal() as db:
        user = db.scalar(select(User).where(User.username == "n8n"))
        if user is None:
            # mot de passe aléatoire jamais utilisé : un compte de service ne se connecte qu'avec sa clé
            user = User(username="n8n", full_name="Automatisation n8n", role="service",
                        password_hash=hash_password(secrets.token_urlsafe(32)))
            db.add(user)
            db.flush()
            print("  + compte de service n8n : cree")
        elif user.role != "service":
            sys.exit("ERREUR : un compte « n8n » existe deja avec un autre role que service.")
        else:
            print("  - compte de service n8n : existe deja")
        db.execute(update(ApiKey).where(ApiKey.user_id == user.id).values(is_active=False))
        key, prefix, key_hash = new_api_key()
        db.add(ApiKey(user_id=user.id, name="n8n (docker)", prefix=prefix, key_hash=key_hash, is_active=True))
        db.add(AuditLog(username="script-n8n", action="cle_api_creee", details={"compte": "n8n", "prefixe": prefix}))
        db.commit()
    sortie.write_text(json.dumps([{
        "id": CREDENTIAL_ID, "name": CREDENTIAL_NAME, "type": "httpHeaderAuth",
        "data": {"name": "X-API-Key", "value": key},
    }]), encoding="utf-8")
    print(f"  + cle d'API generee (prefixe {prefix}), anciennes cles revoquees")


if __name__ == "__main__":
    main()
