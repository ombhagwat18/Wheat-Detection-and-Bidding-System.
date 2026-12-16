from typing import List

from fastapi import APIRouter, Depends, HTTPException, Request
from sqlalchemy.orm import Session

from ... import repositories as repo
from ... import schemas as S
from ...core.security import hash_password
from ...database.session import get_db
from ...models import User
from ..deps import client_ip, get_current_user, require_admin

router = APIRouter(tags=["users"])


@router.get("/users/me", response_model=S.UserOut)
def me(user: User = Depends(get_current_user)):
    return user


@router.patch("/users/me", response_model=S.UserOut)
def update_me(body: S.UserUpdate, request: Request, user: User = Depends(get_current_user),
              db: Session = Depends(get_db)):
    changed = []
    if body.full_name is not None:
        user.full_name = body.full_name.strip()
        changed.append("full_name")
    if body.password is not None:
        user.hashed_password = hash_password(body.password)
        changed.append("password")
    repo.audit(db, "user.update_self", user.id, "user", user.id, {"fields": changed}, client_ip(request))
    db.commit()
    db.refresh(user)
    return user


@router.get("/admin/users", response_model=List[S.UserOut])
def list_users(_: User = Depends(require_admin), db: Session = Depends(get_db)):
    return repo.list_users(db)


@router.patch("/admin/users/{user_id}", response_model=S.UserOut)
def admin_update_user(user_id: int, body: S.AdminUserUpdate, request: Request,
                      admin: User = Depends(require_admin), db: Session = Depends(get_db)):
    target = repo.get_user(db, user_id)
    if target is None:
        raise HTTPException(404, "User not found.")
    if target.id == admin.id and (body.role not in (None, "admin") or body.is_active is False):
        raise HTTPException(400, "You cannot remove your own admin role or disable your own account.")
    changes = body.model_dump(exclude_none=True)
    for k, v in changes.items():
        setattr(target, k, v)
    repo.audit(db, "admin.user_update", admin.id, "user", target.id, changes, client_ip(request))
    db.commit()
    db.refresh(target)
    return target


@router.get("/admin/audit-logs", response_model=List[S.AuditLogOut])
def audit_logs(limit: int = 200, _: User = Depends(require_admin), db: Session = Depends(get_db)):
    return repo.list_audit(db, max(1, min(limit, 1000)))
