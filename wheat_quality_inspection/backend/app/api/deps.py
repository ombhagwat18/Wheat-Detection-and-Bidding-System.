"""Shared API dependencies: database session, current user from the bearer token, role checks."""
from typing import Callable

import jwt
from fastapi import Depends, HTTPException, Request, status
from fastapi.security import OAuth2PasswordBearer
from sqlalchemy.orm import Session

from ..core.config import get_settings
from ..core.security import decode_access_token
from ..database.session import get_db
from ..models import User

oauth2 = OAuth2PasswordBearer(tokenUrl=f"{get_settings().api_prefix}/auth/token")

_UNAUTH = HTTPException(status.HTTP_401_UNAUTHORIZED, "Invalid or expired credentials.",
                        headers={"WWW-Authenticate": "Bearer"})


def get_current_user(token: str = Depends(oauth2), db: Session = Depends(get_db)) -> User:
    try:
        payload = decode_access_token(token)
        user_id = int(payload["sub"])
    except (jwt.InvalidTokenError, KeyError, ValueError):
        raise _UNAUTH
    user = db.get(User, user_id)
    if user is None or not user.is_active:
        raise _UNAUTH
    return user


def require_roles(*roles: str) -> Callable[..., User]:
    def checker(user: User = Depends(get_current_user)) -> User:
        if user.role not in roles:
            raise HTTPException(status.HTTP_403_FORBIDDEN, "Your role does not allow this action.")
        return user
    return checker


require_admin = require_roles("admin")
require_writer = require_roles("admin", "inspector")  # viewers are read-only


def client_ip(request: Request) -> str:
    return request.client.host if request.client else None
