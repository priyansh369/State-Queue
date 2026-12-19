"""Admin: approve staff sign-ups and enable/disable accounts."""
from typing import Optional

from fastapi import APIRouter, Depends, HTTPException, status

import models, schemas
from auth_utils import require_role
from database import DB, find_all, find_one, users
from services.hospital import write_audit_log
from sqlalchemy import case, delete, update

router = APIRouter(prefix="/admin", tags=["admin"])
ADMIN_ONLY = Depends(require_role(models.UserRoleEnum.ADMIN))
_STATUSES = {models.AccountStatusEnum.ACTIVE, models.AccountStatusEnum.PENDING, models.AccountStatusEnum.DISABLED}


@router.get("/users", response_model=list[schemas.AdminUserOut])
def list_users(
    account_status: Optional[str] = None,
    role: Optional[str] = None,
    db=DB,
    _admin: dict = ADMIN_ONLY,
):
    where = []
    if account_status:
        if account_status not in _STATUSES:
            raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="Unknown account status")
        where.append(users.c.account_status == account_status)
    if role:
        where.append(users.c.role == role.lower())
    # Pending first (they need action), then newest.
    pending_first = case((users.c.account_status == models.AccountStatusEnum.PENDING, 0), else_=1)
    return find_all(db, users, *where, order_by=(pending_first, users.c.created_at.desc()))


def _target(db, user_id: int, admin: dict) -> dict:
    user = find_one(db, users, users.c.id == user_id)
    if not user:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="User not found")
    if user["id"] == admin["id"]:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="You can't change your own account here")
    if user["role"] == models.UserRoleEnum.ADMIN:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="Admin accounts can't be changed here")
    return user


def _set_status(db, user: dict, new_status: str, expected: set[str], values: dict | None = None) -> dict:
    # The status condition makes two admins clicking at once safe: only one update wins.
    row = db.execute(
        update(users)
        .where(users.c.id == user["id"], users.c.account_status.in_(expected))
        .values(account_status=new_status, **(values or {}))
        .returning(*users.c)
    ).first()
    if row is None:
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail="This account has already been changed")
    return dict(row._mapping)


@router.post("/users/{user_id}/approve", response_model=schemas.AdminUserOut)
def approve_user(user_id: int, db=DB, admin: dict = ADMIN_ONLY):
    user = _target(db, user_id, admin)
    updated = _set_status(
        db,
        user,
        models.AccountStatusEnum.ACTIVE,
        {models.AccountStatusEnum.PENDING},
        {"is_available": True},
    )
    write_audit_log(db, user_id=admin["id"], action=f"STAFF_APPROVED:{user['id']}")
    return updated


@router.post("/users/{user_id}/reject")
def reject_user(user_id: int, db=DB, admin: dict = ADMIN_ONLY):
    """Remove a pending sign-up. A pending account has no visits or logs yet, so it is deleted."""
    user = _target(db, user_id, admin)
    deleted = db.execute(
        delete(users).where(
            users.c.id == user["id"], users.c.account_status == models.AccountStatusEnum.PENDING
        )
    ).rowcount
    if not deleted:
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail="Only pending sign-ups can be rejected")
    write_audit_log(db, user_id=admin["id"], action=f"STAFF_REJECTED:{user['email']}"[:120])
    return {"message": "Sign-up rejected and removed."}


@router.post("/users/{user_id}/disable", response_model=schemas.AdminUserOut)
def disable_user(user_id: int, db=DB, admin: dict = ADMIN_ONLY):
    user = _target(db, user_id, admin)
    updated = _set_status(db, user, models.AccountStatusEnum.DISABLED, {models.AccountStatusEnum.ACTIVE})
    write_audit_log(db, user_id=admin["id"], action=f"ACCOUNT_DISABLED:{user['id']}")
    return updated


@router.post("/users/{user_id}/enable", response_model=schemas.AdminUserOut)
def enable_user(user_id: int, db=DB, admin: dict = ADMIN_ONLY):
    user = _target(db, user_id, admin)
    updated = _set_status(db, user, models.AccountStatusEnum.ACTIVE, {models.AccountStatusEnum.DISABLED})
    write_audit_log(db, user_id=admin["id"], action=f"ACCOUNT_ENABLED:{user['id']}")
    return updated
