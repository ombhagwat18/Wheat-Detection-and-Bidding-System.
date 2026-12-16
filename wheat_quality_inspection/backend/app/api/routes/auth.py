from datetime import datetime, timezone

from fastapi import APIRouter, Depends, HTTPException, Request, status
from fastapi.security import OAuth2PasswordRequestForm
from pydantic import BaseModel, EmailStr
from sqlalchemy.orm import Session

from ... import repositories as repo
from ... import schemas as S
from ...core.config import get_settings
from ...core.security import create_access_token, hash_password, verify_password
from ...database.session import get_db
from ...models import User
from ..deps import client_ip

router = APIRouter(prefix="/auth", tags=["auth"])

# Same work for unknown e-mails as for wrong passwords, so response time does not reveal accounts.
_DUMMY_HASH = hash_password("timing-equaliser-not-a-password")


class LoginIn(BaseModel):
    email: EmailStr
    password: str


@router.post("/register", response_model=S.UserOut, status_code=201)
def register(body: S.UserCreate, request: Request, db: Session = Depends(get_db)):
    if repo.get_user_by_email(db, body.email):
        raise HTTPException(status.HTTP_409_CONFLICT, "An account with this e-mail already exists.")
    # The first account becomes admin so a fresh install can be administered; later ones get the default role.
    role = "admin" if repo.count_users(db) == 0 else get_settings().registration_default_role
    user = User(email=body.email.lower(), full_name=body.full_name.strip(),
                hashed_password=hash_password(body.password), role=role, is_active=True)
    db.add(user)
    db.flush()
    repo.audit(db, "user.register", user.id, "user", user.id, {"role": role}, client_ip(request))
    db.commit()
    db.refresh(user)
    return user


def _login(db: Session, email: str, password: str, ip) -> S.Token:
    user = repo.get_user_by_email(db, email)
    ok = verify_password(password, user.hashed_password if user else _DUMMY_HASH)
    if not user or not ok:
        repo.audit(db, "auth.login_failed", user.id if user else None, details={"email": email[:255]}, ip=ip)
        db.commit()
        raise HTTPException(status.HTTP_401_UNAUTHORIZED, "Incorrect e-mail or password.",
                            headers={"WWW-Authenticate": "Bearer"})
    if not user.is_active:
        raise HTTPException(status.HTTP_403_FORBIDDEN, "This account is disabled.")
    user.last_login_at = datetime.now(timezone.utc)
    repo.audit(db, "auth.login", user.id, "user", user.id, ip=ip)
    db.commit()
    db.refresh(user)
    s = get_settings()
    return S.Token(access_token=create_access_token(user.id, user.role), expires_in=s.jwt_expire_minutes * 60,
                   user=S.UserOut.model_validate(user))


@router.post("/login", response_model=S.Token)
def login(body: LoginIn, request: Request, db: Session = Depends(get_db)):
    """JSON login used by the React frontend."""
    return _login(db, body.email, body.password, client_ip(request))


@router.post("/token", response_model=S.Token, include_in_schema=True)
def token(request: Request, form: OAuth2PasswordRequestForm = Depends(), db: Session = Depends(get_db)):
    """OAuth2 password form (used by the Swagger 'Authorize' button). `username` is the e-mail."""
    return _login(db, form.username, form.password, client_ip(request))
