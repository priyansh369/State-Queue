from datetime import datetime, timedelta
import hashlib
import hmac
import os
import secrets
from typing import Optional

import bcrypt
from fastapi import Depends, HTTPException, status
from fastapi.security import OAuth2PasswordBearer
from jose import JWTError, jwt
from passlib.hash import pbkdf2_sha256

import models, schemas
from database import DB, find_one, users

SECRET_KEY = "Secret"
SECRET_KEY = os.getenv("JWT_SECRET_KEY", SECRET_KEY)
ALGORITHM = "HS256"
ACCESS_TOKEN_EXPIRE_MINUTES = 60 * 8

oauth2_scheme = OAuth2PasswordBearer(tokenUrl="/auth/login")

# One-time password reset codes, issued by reception/admin (there is no email delivery).
RESET_CODE_TTL_MINUTES = 15
RESET_CODE_MAX_ATTEMPTS = 5
# No 0/O/1/I so codes are easy to read out over the phone.
_RESET_CODE_ALPHABET = "ABCDEFGHJKLMNPQRSTUVWXYZ23456789"


def generate_reset_code(length: int = 8) -> str:
    return "".join(secrets.choice(_RESET_CODE_ALPHABET) for _ in range(length))


def normalize_reset_code(code: str) -> str:
    return "".join(code.split()).replace("-", "").upper()


def hash_reset_code(code: str) -> str:
    return hmac.new(
        SECRET_KEY.encode("utf-8"),
        normalize_reset_code(code).encode("utf-8"),
        hashlib.sha256,
    ).hexdigest()


def reset_code_matches(code: str, stored_hash: str | None) -> bool:
    if not stored_hash:
        return False
    return hmac.compare_digest(hash_reset_code(code), stored_hash)

def verify_password(plain_password: str, hashed_password: str) -> bool:
    if not hashed_password:
        return False
    if hashed_password.startswith("$2"):
        try:
            return bcrypt.checkpw(plain_password.encode("utf-8"), hashed_password.encode("utf-8"))
        except ValueError:
            return False
    try:
        return pbkdf2_sha256.verify(plain_password, hashed_password)
    except Exception:
        return False


def get_password_hash(password: str) -> str:
    salt = bcrypt.gensalt(rounds=12)
    return bcrypt.hashpw(password.encode("utf-8"), salt).decode("utf-8")


def is_bcrypt_hash(hashed_password: str) -> bool:
    return bool(hashed_password) and hashed_password.startswith("$2")


def create_access_token(data: dict, expires_delta: Optional[timedelta] = None) -> str:
    to_encode = data.copy()
    # Ensure subject is a string as required by JWT spec
    if "sub" in to_encode:
        to_encode["sub"] = str(to_encode["sub"])
    expire = datetime.utcnow() + (expires_delta or timedelta(minutes=ACCESS_TOKEN_EXPIRE_MINUTES))
    to_encode.update({"exp": expire})
    encoded_jwt = jwt.encode(to_encode, SECRET_KEY, algorithm=ALGORITHM)
    return encoded_jwt


def decode_access_token(token: str) -> dict | None:
    """Return {"user_id", "role"} for a valid token, else None."""
    try:
        payload = jwt.decode(token, SECRET_KEY, algorithms=[ALGORITHM])
        return {"user_id": int(payload["sub"]), "role": payload.get("role")}
    except (JWTError, KeyError, TypeError, ValueError):
        return None


def get_current_user(
    token: str = Depends(oauth2_scheme), db=DB
) -> dict:
    credentials_exception = HTTPException(
        status_code=status.HTTP_401_UNAUTHORIZED,
        detail="Could not validate credentials",
        headers={"WWW-Authenticate": "Bearer"},
    )
    try:
        payload = jwt.decode(token, SECRET_KEY, algorithms=[ALGORITHM])
        user_id_raw = payload.get("sub")
        if user_id_raw is None:
            raise HTTPException(
                status_code=status.HTTP_401_UNAUTHORIZED,
                detail="Token missing subject",
                headers={"WWW-Authenticate": "Bearer"},
            )
        # jose may return all claims as strings; ensure we compare using integer ID
        user_id = int(user_id_raw)
    except (JWTError, ValueError):
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Invalid token",
            headers={"WWW-Authenticate": "Bearer"},
        )
    user = find_one(db, users, users.c.id == user_id)
    if user is None:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="User not found for token",
            headers={"WWW-Authenticate": "Bearer"},
        )
    # A disabled (or not yet approved) account loses access at once, even with a valid token.
    message = inactive_account_message(user)
    if message:
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail=message)
    return user


def inactive_account_message(user: dict) -> str | None:
    account_status = user.get("account_status") or models.AccountStatusEnum.ACTIVE
    if account_status == models.AccountStatusEnum.PENDING:
        return "Your account is waiting for approval by the hospital admin."
    if account_status == models.AccountStatusEnum.DISABLED:
        return "This account has been disabled. Please contact the hospital admin."
    return None


def require_role(*roles: str):
    async def role_dependency(current_user: dict = Depends(get_current_user)) -> dict:
        role = current_user.get("role")
        if role not in roles:
            raise HTTPException(
                status_code=status.HTTP_403_FORBIDDEN,
                detail="Insufficient permissions",
            )
        return current_user

    return role_dependency
