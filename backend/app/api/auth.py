from datetime import datetime, timedelta, timezone

from fastapi import APIRouter, Depends, HTTPException, Request
from fastapi.security import OAuth2PasswordRequestForm
from pydantic import BaseModel, ConfigDict, Field
from sqlalchemy import func, select, update
from sqlalchemy.orm import Session

from app.db import get_db
from app.models.document import Document
from app.models.user import ROLE_LABELS, ROLES, ApiKey, AuditLog, User
from app.security import (LOCK_MINUTES, MAX_FAILED_LOGINS, ACCESS_TOKEN_MINUTES, admin_only, any_user, audit,
                          check_password_strength, create_access_token, hash_password, new_api_key,
                          verify_password)

router = APIRouter(tags=["authentification"])

USERNAME_PATTERN = r"^[a-zA-Z0-9._-]{3,50}$"


class UserOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    username: str
    full_name: str | None
    role: str
    is_active: bool
    last_login_at: datetime | None
    created_at: datetime


class TokenOut(BaseModel):
    access_token: str
    token_type: str = "bearer"
    expires_in: int
    user: UserOut


class SetupIn(BaseModel):
    username: str = Field(pattern=USERNAME_PATTERN)
    full_name: str | None = Field(default=None, max_length=120)
    password: str = Field(max_length=128)


class UserCreate(SetupIn):
    role: str = "utilisateur"


class UserUpdate(BaseModel):
    full_name: str | None = Field(default=None, max_length=120)
    role: str | None = None
    is_active: bool | None = None
    password: str | None = Field(default=None, max_length=128)


class PasswordChange(BaseModel):
    current_password: str = Field(max_length=128)
    new_password: str = Field(max_length=128)


class ApiKeyIn(BaseModel):
    name: str = Field(default="n8n", min_length=2, max_length=80)


def _check_role(role: str) -> None:
    if role not in ROLES:
        raise HTTPException(400, f"Rôle inconnu : {role}. Rôles possibles : {', '.join(ROLES)}")


def _active_admins(db: Session) -> int:
    return db.scalar(select(func.count(User.id)).where(User.role == "admin", User.is_active.is_(True)))


# ---------- Premier lancement ----------
@router.get("/auth/setup-status")
def setup_status(db: Session = Depends(get_db)):
    """Indique si aucun compte n'existe encore (l'interface propose alors de créer l'administrateur)."""
    return {"needs_setup": db.scalar(select(func.count(User.id))) == 0, "roles": ROLE_LABELS}


@router.post("/auth/setup", response_model=TokenOut, status_code=201)
def first_admin(payload: SetupIn, request: Request, db: Session = Depends(get_db)):
    """Crée le tout premier compte (administrateur). Refusé dès qu'un compte existe."""
    if db.scalar(select(func.count(User.id))) > 0:
        raise HTTPException(409, "L'application est déjà configurée")
    check_password_strength(payload.password)
    user = User(username=payload.username.lower(), full_name=payload.full_name,
                password_hash=hash_password(payload.password), role="admin", is_active=True,
                token_version=0, failed_attempts=0, last_login_at=datetime.now(timezone.utc))
    db.add(user)
    db.flush()
    # les documents importés avant l'authentification reviennent à l'administrateur
    adopted = db.execute(update(Document).where(Document.owner_id.is_(None)).values(owner_id=user.id)).rowcount
    audit(db, user, "setup", details={"documents_adoptes": adopted}, request=request)
    db.commit()
    db.refresh(user)
    return TokenOut(access_token=create_access_token(user), expires_in=ACCESS_TOKEN_MINUTES * 60,
                    user=UserOut.model_validate(user))


# ---------- Connexion ----------
@router.post("/auth/token", response_model=TokenOut)
def login(request: Request, form: OAuth2PasswordRequestForm = Depends(), db: Session = Depends(get_db)):
    """Connexion par identifiant et mot de passe ; renvoie un jeton d'accès."""
    username = form.username.strip().lower()
    user = db.scalar(select(User).where(User.username == username))
    now = datetime.now(timezone.utc)
    if user is not None and user.locked_until and user.locked_until > now:
        minutes = int((user.locked_until - now).total_seconds() // 60) + 1
        audit(db, user, "login_bloque", request=request)
        db.commit()
        raise HTTPException(423, f"Compte temporairement bloqué après trop d'échecs. Réessayez dans {minutes} min.")

    ok = verify_password(form.password, user.password_hash if user else None)
    if not ok or user is None or not user.is_active or user.role == "service":
        if user is not None:
            user.failed_attempts = (user.failed_attempts or 0) + 1
            if user.failed_attempts >= MAX_FAILED_LOGINS:
                user.locked_until = now + timedelta(minutes=LOCK_MINUTES)
                user.failed_attempts = 0
        audit(db, user, "login_echec", request=request, username=username[:50])
        db.commit()
        raise HTTPException(401, "Identifiant ou mot de passe incorrect", headers={"WWW-Authenticate": "Bearer"})

    user.failed_attempts, user.locked_until, user.last_login_at = 0, None, now
    audit(db, user, "login", request=request)
    db.commit()
    db.refresh(user)
    return TokenOut(access_token=create_access_token(user), expires_in=ACCESS_TOKEN_MINUTES * 60,
                    user=UserOut.model_validate(user))


@router.get("/auth/me", response_model=UserOut)
def me(user: User = Depends(any_user)):
    """Le compte connecté."""
    return user


@router.post("/auth/password", status_code=204)
def change_password(payload: PasswordChange, request: Request, user: User = Depends(any_user),
                    db: Session = Depends(get_db)):
    """Change son propre mot de passe ; les autres sessions ouvertes sont déconnectées."""
    if not verify_password(payload.current_password, user.password_hash):
        raise HTTPException(400, "Mot de passe actuel incorrect")
    check_password_strength(payload.new_password)
    user.password_hash = hash_password(payload.new_password)
    user.token_version += 1
    audit(db, user, "mot_de_passe_change", request=request)
    db.commit()


# ---------- Gestion des comptes (administrateur) ----------
@router.get("/users", response_model=list[UserOut])
def list_users(_: User = Depends(admin_only), db: Session = Depends(get_db)):
    return db.scalars(select(User).order_by(User.id)).all()


@router.post("/users", response_model=UserOut, status_code=201)
def create_user(payload: UserCreate, request: Request, admin: User = Depends(admin_only),
                db: Session = Depends(get_db)):
    _check_role(payload.role)
    username = payload.username.lower()
    if db.scalar(select(User).where(User.username == username)):
        raise HTTPException(409, "Ce nom d'utilisateur existe déjà")
    check_password_strength(payload.password)
    user = User(username=username, full_name=payload.full_name, password_hash=hash_password(payload.password),
                role=payload.role, is_active=True, token_version=0, failed_attempts=0)
    db.add(user)
    db.flush()
    audit(db, admin, "compte_cree", details={"compte": username, "role": payload.role}, request=request)
    db.commit()
    db.refresh(user)
    return user


@router.patch("/users/{user_id}", response_model=UserOut)
def update_user(user_id: int, payload: UserUpdate, request: Request, admin: User = Depends(admin_only),
                db: Session = Depends(get_db)):
    user = db.get(User, user_id)
    if user is None:
        raise HTTPException(404, "Compte introuvable")
    changes = {}
    removing_admin = user.role == "admin" and (
        (payload.role is not None and payload.role != "admin") or payload.is_active is False)
    if removing_admin and _active_admins(db) <= 1:
        raise HTTPException(409, "Impossible : il doit rester au moins un administrateur actif")
    if payload.full_name is not None:
        user.full_name, changes["full_name"] = payload.full_name, payload.full_name
    if payload.role is not None and payload.role != user.role:
        _check_role(payload.role)
        user.role, changes["role"] = payload.role, payload.role
        user.token_version += 1
    if payload.is_active is not None and payload.is_active != user.is_active:
        user.is_active, changes["is_active"] = payload.is_active, payload.is_active
        user.token_version += 1
    if payload.password:
        check_password_strength(payload.password)
        user.password_hash = hash_password(payload.password)
        user.token_version += 1
        user.failed_attempts, user.locked_until = 0, None
        changes["password"] = "réinitialisé"
    audit(db, admin, "compte_modifie", details={"compte": user.username, **changes}, request=request)
    db.commit()
    db.refresh(user)
    return user


@router.post("/users/{user_id}/api-key", status_code=201)
def create_api_key(user_id: int, payload: ApiKeyIn, request: Request, admin: User = Depends(admin_only),
                   db: Session = Depends(get_db)):
    """Génère une clé d'API pour un compte de service. Les anciennes clés de ce compte sont révoquées.
    La clé n'est affichée qu'une seule fois : seule son empreinte est stockée."""
    user = db.get(User, user_id)
    if user is None:
        raise HTTPException(404, "Compte introuvable")
    if user.role != "service":
        raise HTTPException(400, "Les clés d'API sont réservées aux comptes de rôle « service »")
    db.execute(update(ApiKey).where(ApiKey.user_id == user.id).values(is_active=False))
    key, prefix, key_hash = new_api_key()
    db.add(ApiKey(user_id=user.id, name=payload.name, prefix=prefix, key_hash=key_hash, is_active=True))
    audit(db, admin, "cle_api_creee", details={"compte": user.username, "prefixe": prefix}, request=request)
    db.commit()
    return {"api_key": key, "prefix": prefix, "user": user.username,
            "usage": "En-tête HTTP « X-API-Key: <clé> »"}


@router.get("/audit")
def audit_log(limit: int = 200, action: str | None = None, _: User = Depends(admin_only),
              db: Session = Depends(get_db)):
    """Dernières entrées du journal d'audit."""
    query = select(AuditLog).order_by(AuditLog.id.desc()).limit(min(max(limit, 1), 1000))
    if action:
        query = query.where(AuditLog.action == action)
    return [{"id": a.id, "date": a.created_at, "utilisateur": a.username, "action": a.action,
             "document_id": a.document_id, "details": a.details, "ip": a.ip} for a in db.scalars(query)]
