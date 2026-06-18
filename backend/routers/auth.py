from fastapi import APIRouter, Depends, HTTPException, status
from fastapi.security import OAuth2PasswordRequestForm
import logging

import models, schemas
from auth_utils import (
    create_access_token,
    get_password_hash,
    is_bcrypt_hash,
    verify_password,
)
from database import get_db
from mongo import next_id, safe_insert_one, utcnow
from email_validator import is_real_email

logger = logging.getLogger(__name__)
router = APIRouter(prefix="/auth", tags=["auth"])


@router.post("/register", response_model=schemas.RegistrationResponse)
def register_user(user_in: schemas.UserCreate, db=Depends(get_db)):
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

    existing = db.users.find_one({"email": user_in.email})
    if existing:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Email already registered",
        )

    # Convert role to uppercase and validate
    role = user_in.role.upper() if isinstance(user_in.role, str) else user_in.role

    if role not in [
        models.UserRoleEnum.PATIENT,
        models.UserRoleEnum.DOCTOR,
        models.UserRoleEnum.RECEPTIONIST,
        models.UserRoleEnum.ADMIN,
    ]:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Invalid role",
        )

    user = {
        "id": next_id("users"),
        "name": user_in.name,
        "email": user_in.email,
        "password": get_password_hash(user_in.password),
        "role": user_in.role,
        "is_available": True,
        "created_at": utcnow(),
    }
    try:
        safe_insert_one(db.users, user)
    except ValueError:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Email already registered",
        )

    return {
        "id": user["id"],
        "name": user["name"],
        "email": user["email"],
        "role": user["role"],
        "message": "Registration successful. You can log in now."
    }


@router.post("/login", response_model=schemas.Token)
def login(
    form_data: OAuth2PasswordRequestForm = Depends(), db=Depends(get_db)
):
    user = db.users.find_one({"email": form_data.username})
    if not user or not verify_password(form_data.password, user.get("password", "")):
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Incorrect email or password",
        )

    if not is_bcrypt_hash(user.get("password", "")):
        new_hash = get_password_hash(form_data.password)
        db.users.update_one({"id": user["id"]}, {"$set": {"password": new_hash}})
    access_token = create_access_token({"sub": user["id"], "role": user["role"]})
    return schemas.Token(
        access_token=access_token,
        user_id=user["id"],
        role=user["role"],
        name=user["name"],
    )


@router.get("/doctors", response_model=list[schemas.DoctorOut])
def list_doctors(db=Depends(get_db)):
    doctors = list(
        db.users.find(
            {"role": models.UserRoleEnum.DOCTOR, "is_available": True},
            {"_id": 0, "id": 1, "name": 1, "is_available": 1},
        ).sort("name", 1)
    )
    return doctors


@router.post("/reset-password")
def reset_password(payload: schemas.DirectPasswordReset, db=Depends(get_db)):
    """
    Reset password by email + new password. No email token is used because
    we don't have email delivery in this build. The response is intentionally
    generic so a stranger cannot use this endpoint to enumerate accounts.
    """
    user = db.users.find_one({"email": payload.email})
    if not user:
        # Don't reveal whether the email exists.
        return {"message": "If the email exists, the password has been reset."}

    new_hash = get_password_hash(payload.new_password)
    db.users.update_one(
        {"id": user["id"]},
        {"$set": {"password": new_hash}},
    )
    logger.info("Password reset via direct email flow for user id=%s", user["id"])
    return {"message": "If the email exists, the password has been reset."}
