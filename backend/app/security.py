"""Authentification et autorisations de DocuMind AI.

- Mots de passe : empreinte Argon2 (pwdlib), jamais le mot de passe lui-même.
- Connexion : jeton JWT signé (PyJWT, HS256), envoyé dans l'en-tête « Authorization: Bearer ... ».
- n8n : clé d'API dans l'en-tête « X-API-Key » (seule son empreinte SHA-256 est stockée).
- Chaque requête recharge l'utilisateur : un compte désactivé ou un mot de passe changé coupe l'accès aussitôt.
- Les documents sont filtrés par propriétaire : un utilisateur ne voit jamais ceux des autres.
"""
import hashlib
import logging
import os
import secrets
from datetime import datetime, timedelta, timezone

import jwt
from fastapi import Depends, HTTPException, Request, status
from fastapi.security import APIKeyHeader, OAuth2PasswordBearer
from pwdlib import PasswordHash
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.db import get_db
from app.models.document import Document
from app.models.user import ApiKey, AuditLog, User

log = logging.getLogger("documind.security")

JWT_ALGORITHM = "HS256"
ACCESS_TOKEN_MINUTES = int(os.getenv("ACCESS_TOKEN_MINUTES", "120"))
MAX_FAILED_LOGINS = 5            # après 5 échecs consécutifs...
LOCK_MINUTES = 15                # ...le compte est bloqué 15 minutes
MIN_PASSWORD_LENGTH = 8

_secret = os.getenv("JWT_SECRET", "")
if len(_secret) < 32:
    # Sans secret dans .env, on en génère un à chaque démarrage : les sessions ne survivent pas à un redémarrage.
    log.warning("JWT_SECRET absent ou trop court dans .env : secret temporaire généré.")
    _secret = secrets.token_urlsafe(48)
JWT_SECRET = _secret

password_hash = PasswordHash.recommended()          # Argon2id
_DUMMY_HASH = password_hash.hash("mot-de-passe-factice")

oauth2_scheme = OAuth2PasswordBearer(tokenUrl="/auth/token", auto_error=False)
api_key_scheme = APIKeyHeader(name="X-API-Key", auto_error=False)

# Qui voit tous les documents (les autres ne voient que les leurs)
SEE_ALL = {"admin", "lecteur"}


# ---------- Mots de passe ----------
def hash_password(password: str) -> str:
    return password_hash.hash(password)


def verify_password(password: str, hashed: str | None) -> bool:
    if not hashed:
        password_hash.verify(password, _DUMMY_HASH)     # même durée de calcul : on ne révèle pas si le compte existe
        return False
    try:
        return password_hash.verify(password, hashed)
    except Exception:
        return False


def check_password_strength(password: str) -> None:
    if len(password) < MIN_PASSWORD_LENGTH:
        raise HTTPException(400, f"Le mot de passe doit contenir au moins {MIN_PASSWORD_LENGTH} caractères")
    if password.isdigit() or password.isalpha():
        raise HTTPException(400, "Le mot de passe doit mélanger des lettres et des chiffres ou symboles")


# ---------- Jetons ----------
def create_access_token(user: User) -> str:
    now = datetime.now(timezone.utc)
    payload = {"sub": str(user.id), "role": user.role, "tv": user.token_version,
               "iat": now, "exp": now + timedelta(minutes=ACCESS_TOKEN_MINUTES)}
    return jwt.encode(payload, JWT_SECRET, algorithm=JWT_ALGORITHM)


def new_api_key() -> tuple[str, str, str]:
    """Renvoie (clé en clair, préfixe, empreinte). La clé en clair n'est montrée qu'une seule fois."""
    key = "dm_" + secrets.token_urlsafe(32)
    return key, key[:10], hash_api_key(key)


def hash_api_key(key: str) -> str:
    return hashlib.sha256(key.encode()).hexdigest()


# ---------- Utilisateur courant ----------
_UNAUTHORIZED = HTTPException(status.HTTP_401_UNAUTHORIZED, "Authentification requise",
                              headers={"WWW-Authenticate": "Bearer"})


def get_current_user(token: str | None = Depends(oauth2_scheme), api_key: str | None = Depends(api_key_scheme),
                     db: Session = Depends(get_db)) -> User:
    """Identifie l'appelant : jeton JWT (interface) ou clé d'API (n8n)."""
    if token:
        try:
            payload = jwt.decode(token, JWT_SECRET, algorithms=[JWT_ALGORITHM])
            user = db.get(User, int(payload["sub"]))
        except (jwt.PyJWTError, KeyError, ValueError):
            raise _UNAUTHORIZED
        if user is None or not user.is_active or payload.get("tv") != user.token_version:
            raise _UNAUTHORIZED
        return user
    if api_key:
        key = db.scalar(select(ApiKey).where(ApiKey.key_hash == hash_api_key(api_key), ApiKey.is_active.is_(True)))
        user = db.get(User, key.user_id) if key else None
        if user is None or not user.is_active:
            raise _UNAUTHORIZED
        key.last_used_at = datetime.now(timezone.utc)
        db.commit()
        return user
    raise _UNAUTHORIZED


def require_roles(*roles: str):
    """Dépendance : refuse (403) les rôles qui ne sont pas dans la liste."""
    def checker(user: User = Depends(get_current_user)) -> User:
        if user.role not in roles:
            raise HTTPException(status.HTTP_403_FORBIDDEN, "Action non autorisée pour votre rôle")
        return user
    return checker


# Raccourcis
any_user = get_current_user
can_upload = require_roles("admin", "utilisateur", "service")
can_edit = require_roles("admin", "utilisateur")
admin_only = require_roles("admin")


# ---------- Isolation des documents ----------
def owner_filter(user: User) -> int | None:
    """None = l'utilisateur voit tous les documents ; sinon l'id du propriétaire à imposer."""
    return None if user.role in SEE_ALL else user.id


def visible(query, user: User):
    """Ajoute à une requête sur Document le filtre « seulement mes documents » si nécessaire."""
    owner = owner_filter(user)
    return query if owner is None else query.where(Document.owner_id == owner)


def get_document_for(db: Session, document_id: int, user: User) -> Document:
    """Charge un document visible par l'utilisateur. 404 (et non 403) : on ne révèle pas qu'il existe."""
    doc = db.get(Document, document_id)
    owner = owner_filter(user)
    if doc is None or (owner is not None and doc.owner_id != owner):
        raise HTTPException(404, "Document introuvable")
    return doc


# ---------- Journal d'audit ----------
def audit(db: Session, user: User | None, action: str, document_id: int | None = None,
          details: dict | None = None, request: Request | None = None, username: str | None = None) -> None:
    """Ajoute une ligne au journal d'audit (enregistrée au prochain commit)."""
    db.add(AuditLog(user_id=user.id if user else None, username=username or (user.username if user else None),
                    action=action, document_id=document_id, details=details,
                    ip=request.client.host if request and request.client else None))
