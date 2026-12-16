from fastapi import APIRouter, Depends, HTTPException, status
from fastapi.security import OAuth2PasswordRequestForm
from sqlalchemy import func
from sqlalchemy.exc import IntegrityError
import logging

import models, schemas
from auth_utils import (
    RESET_CODE_MAX_ATTEMPTS,
    create_access_token,
    get_current_user,
    get_password_hash,
    is_bcrypt_hash,
    reset_code_matches,
    verify_password,
)
from database import DB, find_all, find_one, insert_row, update_rows, users, utcnow
from real_email import is_real_email
from services.hospital import write_audit_log

logger = logging.getLogger(__name__)
router = APIRouter(prefix="/auth", tags=["auth"])

_CLEAR_RESET = {"reset_code_hash": None, "reset_expires_at": None, "reset_attempts": 0, "reset_issued_by": None}


def _find_user_by_email(db, email: str) -> dict | None:
    # Case-insensitive so "Jane@Clinic.com" and "jane@clinic.com" are the same account.
    return find_one(db, users, func.lower(users.c.email) == email.lower())


@router.post("/register", response_model=schemas.RegistrationResponse)
def register_user(user_in: schemas.UserCreate, db=DB):
    # Reject obviously fake or disposable emails before they reach the DB.
    # Real emails can log in immediately; no verification email is sent.
    ok, reason = is_real_email(user_in.email)
    if not ok:
        logger.info("Rejected registration for %s: %s", user_in.email, reason)
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=(
                "Please use a real, deliverable email address. "
                "Disposable and typo'd domains are not accepted."
            ),
        )

    if _find_user_by_email(db, user_in.email):
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="Email already registered")

    # Roles are stored lowercase; schemas.UserCreate already restricts the values.
    role = user_in.role.lower()
    if role not in [
        models.UserRoleEnum.PATIENT,
        models.UserRoleEnum.DOCTOR,
        models.UserRoleEnum.RECEPTIONIST,
        models.UserRoleEnum.ADMIN,
    ]:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="Invalid role")

    try:
        with db.begin_nested():
            user = insert_row(
                db,
                users,
                {
                    "name": user_in.name,
                    "email": user_in.email,
                    "password": get_password_hash(user_in.password),
                    "role": role,
                    "is_available": True,
                    "created_at": utcnow(),
                },
            )
    except IntegrityError:
        # Lost a race with a simultaneous sign-up for the same email.
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="Email already registered")

    return {
        "id": user["id"],
        "name": user["name"],
        "email": user["email"],
        "role": user["role"],
        "message": "Registration successful. You can log in now.",
    }


@router.post("/login", response_model=schemas.Token)
def login(form_data: OAuth2PasswordRequestForm = Depends(), db=DB):
    user = _find_user_by_email(db, form_data.username)
    if not user or not verify_password(form_data.password, user.get("password", "")):
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Incorrect email or password",
        )

    if not is_bcrypt_hash(user.get("password", "")):
        update_rows(db, users, {"password": get_password_hash(form_data.password)}, users.c.id == user["id"])
    access_token = create_access_token({"sub": user["id"], "role": user["role"]})
    return schemas.Token(
        access_token=access_token,
        user_id=user["id"],
        role=user["role"],
        name=user["name"],
    )


@router.get("/doctors", response_model=list[schemas.DoctorOut])
def list_doctors(db=DB):
    return find_all(
        db,
        users,
        users.c.role == models.UserRoleEnum.DOCTOR,
        users.c.is_available.is_(True),
        order_by=users.c.name,
    )


_RESET_FAILED = "Invalid or expired reset code. Ask reception for a new one."


@router.post("/reset-password")
def reset_password(payload: schemas.CodePasswordReset, db=DB):
    """
    Reset a password with a one-time code. There is no email delivery in this
    build, so a receptionist/admin issues the code (POST /reception/password-reset-code)
    and hands it to the user in person or by phone.
    """
    user = _find_user_by_email(db, payload.email)
    if (
        not user
        or not user.get("reset_code_hash")
        or not user.get("reset_expires_at")
        or user["reset_expires_at"] < utcnow()
    ):
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=_RESET_FAILED)

    if not reset_code_matches(payload.code, user.get("reset_code_hash")):
        attempts = int(user.get("reset_attempts") or 0) + 1
        if attempts >= RESET_CODE_MAX_ATTEMPTS:
            update_rows(db, users, _CLEAR_RESET, users.c.id == user["id"])  # too many guesses: burn the code
        else:
            update_rows(db, users, {"reset_attempts": attempts}, users.c.id == user["id"])
        # Keep the attempt count even though this request fails (the request
        # transaction would otherwise roll it back on the error below).
        db.commit()
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=_RESET_FAILED)

    update_rows(
        db,
        users,
        {"password": get_password_hash(payload.new_password), **_CLEAR_RESET},
        users.c.id == user["id"],
    )
    write_audit_log(db, user_id=user["id"], action="PASSWORD_RESET_WITH_CODE")
    logger.info("Password reset with code for user id=%s", user["id"])
    return {"message": "Password reset. You can sign in now."}


@router.post("/change-password")
def change_password(
    payload: schemas.ChangePasswordRequest,
    db=DB,
    current_user: dict = Depends(get_current_user),
):
    if not verify_password(payload.current_password, current_user.get("password", "")):
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="Current password is incorrect")
    update_rows(
        db,
        users,
        {"password": get_password_hash(payload.new_password), **_CLEAR_RESET},
        users.c.id == current_user["id"],
    )
    write_audit_log(db, user_id=current_user["id"], action="PASSWORD_CHANGED")
    return {"message": "Password changed."}
