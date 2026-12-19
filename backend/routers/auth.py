from datetime import timedelta
import logging
import math

from fastapi import APIRouter, Depends, HTTPException, Request, status
from fastapi.security import OAuth2PasswordRequestForm
from sqlalchemy import func, select, update
from sqlalchemy.exc import IntegrityError

import models, schemas
from auth_utils import (
    LOGIN_LOCK_MINUTES,
    LOGIN_MAX_FAILURES,
    RESET_CODE_MAX_ATTEMPTS,
    RefreshError,
    end_session_by_refresh_token,
    get_current_user,
    refresh_session,
    revoke_user_sessions,
    start_session,
    get_password_hash,
    inactive_account_message,
    is_bcrypt_hash,
    reset_code_matches,
    verify_password,
)
from database import (
    DB,
    audit_logs,
    count,
    find_all,
    find_one,
    insert_row,
    patients,
    sessions,
    update_returning,
    update_rows,
    users,
    utcnow,
)
from real_email import is_real_email
from services.hospital import write_audit_log

logger = logging.getLogger(__name__)
from services.schedule import doctors_with_availability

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

    # Roles are stored lowercase; schemas.UserCreate already restricts the values.
    role = user_in.role.lower()
    if role == models.UserRoleEnum.ADMIN:
        # Admins are created with backend/create_admin.py, never by self sign-up.
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Admin accounts can't be created from the sign-up page.",
        )

    if _find_user_by_email(db, user_in.email):
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="Email already registered")

    if role not in [
        models.UserRoleEnum.PATIENT,
        models.UserRoleEnum.DOCTOR,
        models.UserRoleEnum.RECEPTIONIST,
        models.UserRoleEnum.ADMIN,
    ]:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="Invalid role")

    # Doctors and receptionists can see patient data, so an admin approves them first.
    needs_approval = role in models.STAFF_ROLES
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
                    "is_available": not needs_approval,
                    "account_status": (
                        models.AccountStatusEnum.PENDING if needs_approval else models.AccountStatusEnum.ACTIVE
                    ),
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
        "account_status": user["account_status"],
        "message": (
            "Registration received. You can log in once the hospital admin approves your account."
            if needs_approval
            else "Registration successful. You can log in now."
        ),
    }


def _locked_error(remaining: timedelta) -> HTTPException:
    minutes = max(1, math.ceil(remaining.total_seconds() / 60))
    return HTTPException(
        status_code=status.HTTP_429_TOO_MANY_REQUESTS,
        detail=(
            f"Too many wrong passwords. Try again in {minutes} minute{'s' if minutes != 1 else ''}, "
            "or ask reception for a reset code."
        ),
        headers={"Retry-After": str(int(remaining.total_seconds()) + 1)},
    )


def _user_agent(request: Request) -> str | None:
    return request.headers.get("user-agent")


@router.post("/login", response_model=schemas.Token)
def login(request: Request, form_data: OAuth2PasswordRequestForm = Depends(), db=DB):
    now = utcnow()
    user = _find_user_by_email(db, form_data.username)

    # A locked account refuses even the right password until the lock ends.
    if user and user.get("locked_until") and user["locked_until"] > now:
        raise _locked_error(user["locked_until"] - now)

    if not user or not verify_password(form_data.password, user.get("password", "")):
        if user:
            # Atomic +1 so parallel guesses can't slip past the limit.
            failures, locked_until = db.execute(
                update(users)
                .where(users.c.id == user["id"])
                .values(failed_login_count=users.c.failed_login_count + 1)
                .returning(users.c.failed_login_count, users.c.locked_until)
            ).one()
            # A parallel guess may have locked the account after our first check.
            if locked_until and locked_until > now:
                db.rollback()
                raise _locked_error(locked_until - now)
            if failures >= LOGIN_MAX_FAILURES:
                lock = timedelta(minutes=LOGIN_LOCK_MINUTES)
                update_rows(db, users, {"failed_login_count": 0, "locked_until": now + lock}, users.c.id == user["id"])
                write_audit_log(db, user_id=user["id"], action="ACCOUNT_LOCKED")
                db.commit()  # keep the count/lock although this request fails
                raise _locked_error(lock)
            db.commit()
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Incorrect email or password",
        )
    # Re-check the lock with the row locked: a parallel wrong guess may have just set it.
    locked_until = db.execute(
        select(users.c.locked_until).where(users.c.id == user["id"]).with_for_update()
    ).scalar_one()
    if locked_until and locked_until > now:
        raise _locked_error(locked_until - now)

    # Checked only after the password, so this can't be used to probe which emails exist.
    message = inactive_account_message(user)
    if message:
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail=message)

    changes = {}
    if user.get("failed_login_count") or user.get("locked_until"):
        changes.update({"failed_login_count": 0, "locked_until": None})
    if not is_bcrypt_hash(user.get("password", "")):
        changes["password"] = get_password_hash(form_data.password)
    if changes:
        update_rows(db, users, changes, users.c.id == user["id"])
    return start_session(db, user, _user_agent(request))


@router.post("/refresh", response_model=schemas.Token)
def refresh(payload: schemas.RefreshRequest, request: Request, db=DB):
    """Swap a refresh token for a new access + refresh token (the old refresh token stops working)."""
    try:
        return refresh_session(db, payload.refresh_token, _user_agent(request))
    except RefreshError as exc:
        raise HTTPException(status_code=exc.status_code, detail=exc.detail)


@router.post("/logout")
def logout(payload: schemas.RefreshRequest, db=DB):
    """End this device's session. Works even after the access token has expired."""
    end_session_by_refresh_token(db, payload.refresh_token)
    return {"message": "Signed out."}


@router.post("/logout-all")
def logout_all(db=DB, current_user: dict = Depends(get_current_user)):
    ended = revoke_user_sessions(db, current_user["id"])
    write_audit_log(db, user_id=current_user["id"], action="SIGNED_OUT_EVERYWHERE")
    return {"message": "Signed out on all devices.", "sessions_ended": ended}


def _profile(db, user: dict) -> dict:
    role = user["role"]
    if role == models.UserRoleEnum.PATIENT:
        activity = count(db, patients, patients.c.user_id == user["id"])
        label = "Visits booked"
    elif role == models.UserRoleEnum.DOCTOR:
        activity = count(
            db,
            patients,
            patients.c.doctor_id == user["id"],
            patients.c.status == models.StatusEnum.COMPLETED,
        )
        label = "Patients seen"
    else:
        activity = count(db, audit_logs, audit_logs.c.user_id == user["id"])
        label = "Actions recorded"
    return {
        "id": user["id"],
        "name": user["name"],
        "email": user["email"],
        "role": role,
        "is_available": bool(user.get("is_available", True)),
        "account_status": user.get("account_status") or models.AccountStatusEnum.ACTIVE,
        "created_at": user["created_at"],
        "activity_count": activity,
        "activity_label": label,
        "active_sessions": count(
            db,
            sessions,
            sessions.c.user_id == user["id"],
            sessions.c.revoked_at.is_(None),
            sessions.c.expires_at > utcnow(),
        ),
    }


@router.get("/me", response_model=schemas.ProfileOut)
def read_profile(db=DB, current_user: dict = Depends(get_current_user)):
    return _profile(db, current_user)


@router.put("/me", response_model=schemas.ProfileOut)
def update_profile(
    payload: schemas.ProfileUpdate,
    db=DB,
    current_user: dict = Depends(get_current_user),
):
    changes: dict = {}
    if payload.name != current_user["name"]:
        changes["name"] = payload.name

    if payload.email.lower() != current_user["email"].lower():
        # Changing the login email needs the password, like changing the password does.
        if not payload.current_password or not verify_password(
            payload.current_password, current_user.get("password", "")
        ):
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail="Enter your current password to change your email",
            )
        ok, reason = is_real_email(payload.email)
        if not ok:
            logger.info("Rejected email change for user id=%s: %s", current_user["id"], reason)
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail=(
                    "Please use a real, deliverable email address. "
                    "Disposable and typo'd domains are not accepted."
                ),
            )
        existing = _find_user_by_email(db, payload.email)
        if existing and existing["id"] != current_user["id"]:
            raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="Email already registered")
        changes["email"] = payload.email
    elif payload.email != current_user["email"]:
        changes["email"] = payload.email  # same address, different letter case: no checks needed

    if not changes:
        return _profile(db, current_user)

    try:
        with db.begin_nested():
            updated = update_returning(db, users, changes, users.c.id == current_user["id"])
    except IntegrityError:
        # Lost a race with someone registering the same email.
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="Email already registered")

    write_audit_log(db, user_id=current_user["id"], action="PROFILE_UPDATED")
    return _profile(db, updated)


@router.get("/doctors", response_model=list[schemas.DoctorOut])
def list_doctors(db=DB):
    """Public: every active doctor, with whether they can take a booking right now."""
    doctors = find_all(
        db,
        users,
        users.c.role == models.UserRoleEnum.DOCTOR,
        users.c.account_status == models.AccountStatusEnum.ACTIVE,
        order_by=users.c.name,
    )
    return doctors_with_availability(db, doctors, with_queue=True)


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
        {
            "password": get_password_hash(payload.new_password),
            "failed_login_count": 0,
            "locked_until": None,
            **_CLEAR_RESET,
        },
        users.c.id == user["id"],
    )
    # Whoever knew the old password is signed out everywhere.
    revoke_user_sessions(db, user["id"])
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
    # Keep this device signed in; sign out every other one.
    revoke_user_sessions(db, current_user["id"], keep_session_id=current_user.get("session_id"))
    write_audit_log(db, user_id=current_user["id"], action="PASSWORD_CHANGED")
    return {"message": "Password changed."}
