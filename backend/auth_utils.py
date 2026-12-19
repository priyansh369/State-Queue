from datetime import datetime, timedelta
import hashlib
import hmac
import os
import secrets
import uuid
from typing import Optional

import bcrypt
from fastapi import Depends, HTTPException, status
from fastapi.security import OAuth2PasswordBearer
from jose import JWTError, jwt
from passlib.hash import pbkdf2_sha256

import models, schemas
from database import DB, engine, find_one, insert_row, sessions, users, utcnow
from sqlalchemy import delete, update

SECRET_KEY = "Secret"
SECRET_KEY = os.getenv("JWT_SECRET_KEY", SECRET_KEY)
ALGORITHM = "HS256"
# Short-lived access token; the app renews it with the refresh token (POST /auth/refresh).
ACCESS_TOKEN_EXPIRE_MINUTES = int(os.getenv("ACCESS_TOKEN_MINUTES", "15"))
# A session ends after this many days without use (each renewal restarts the clock).
REFRESH_TOKEN_DAYS = int(os.getenv("REFRESH_TOKEN_DAYS", "7"))
# Two tabs renewing at the same moment both send the same refresh token; the
# second one within this window is not treated as theft.
REFRESH_REUSE_GRACE_SECONDS = 30

# Wrong-password lockout.
LOGIN_MAX_FAILURES = 5
LOGIN_LOCK_MINUTES = 15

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
    """Return {"user_id", "role", "sid"} for a well-formed, unexpired token, else None."""
    try:
        payload = jwt.decode(token, SECRET_KEY, algorithms=[ALGORITHM])
        return {"user_id": int(payload["sub"]), "role": payload.get("role"), "sid": int(payload["sid"])}
    except (JWTError, KeyError, TypeError, ValueError):
        return None


# ---------------------------------------------------------------------------
# Sessions and refresh tokens
# ---------------------------------------------------------------------------
class RefreshError(Exception):
    def __init__(self, status_code: int, detail: str):
        super().__init__(detail)
        self.status_code = status_code
        self.detail = detail


def _hash_secret(secret: str) -> str:
    return hashlib.sha256(secret.encode("utf-8")).hexdigest()


def _issue_tokens(db, user: dict, session: dict, secret: str) -> dict:
    access = create_access_token({"sub": user["id"], "role": user["role"], "sid": session["id"]})
    return {
        "access_token": access,
        "refresh_token": f"{session['id']}.{secret}",
        "expires_in": ACCESS_TOKEN_EXPIRE_MINUTES * 60,
        "user_id": user["id"],
        "role": user["role"],
        "name": user["name"],
    }


def _new_session(db, user_id: int, family_id: str, user_agent: str | None) -> tuple[dict, str]:
    now = utcnow()
    secret = secrets.token_urlsafe(32)
    row = insert_row(
        db,
        sessions,
        {
            "user_id": user_id,
            "family_id": family_id,
            "secret_hash": _hash_secret(secret),
            "user_agent": (user_agent or "")[:200] or None,
            "created_at": now,
            "last_used_at": now,
            "expires_at": now + timedelta(days=REFRESH_TOKEN_DAYS),
        },
    )
    return row, secret


def start_session(db, user: dict, user_agent: str | None = None) -> dict:
    """Sign-in: create a session and return the access + refresh tokens."""
    # Housekeeping: forget this user's sessions that ended over a day ago.
    db.execute(
        delete(sessions).where(
            sessions.c.user_id == user["id"],
            sessions.c.expires_at < utcnow() - timedelta(days=1),
        )
    )
    session, secret = _new_session(db, user["id"], str(uuid.uuid4()), user_agent)
    return _issue_tokens(db, user, session, secret)


def _parse_refresh_token(token: str) -> tuple[int, str] | None:
    sid, _, secret = (token or "").partition(".")
    if not sid.isdigit() or not secret:
        return None
    return int(sid), secret


def _find_session_by_token(db, token: str) -> dict | None:
    parsed = _parse_refresh_token(token)
    if not parsed:
        return None
    session = find_one(db, sessions, sessions.c.id == parsed[0])
    if not session or not hmac.compare_digest(session["secret_hash"], _hash_secret(parsed[1])):
        return None
    return session


def revoke_family(db, family_id: str) -> None:
    db.execute(
        update(sessions)
        .where(sessions.c.family_id == family_id, sessions.c.revoked_at.is_(None))
        .values(revoked_at=utcnow())
    )


def revoke_user_sessions(db, user_id: int, keep_session_id: int | None = None) -> int:
    """End every session of a user (optionally keeping the current one)."""
    stmt = update(sessions).where(sessions.c.user_id == user_id, sessions.c.revoked_at.is_(None))
    if keep_session_id is not None:
        stmt = stmt.where(sessions.c.id != keep_session_id)
    return db.execute(stmt.values(revoked_at=utcnow())).rowcount


def refresh_session(db, token: str, user_agent: str | None = None) -> dict:
    """Swap a refresh token for new tokens (rotation). Raises RefreshError."""
    session = _find_session_by_token(db, token)
    if not session:
        raise RefreshError(401, "Your session has ended. Please sign in again.")
    now = utcnow()
    if session["replaced_by"] is not None:
        # Already used. Seconds ago: another tab renewed at the same time.
        # Later: the token was copied and used twice, so end the whole chain.
        if session["revoked_at"] and (now - session["revoked_at"]).total_seconds() <= REFRESH_REUSE_GRACE_SECONDS:
            raise RefreshError(409, "Session was just renewed in another tab.")
        revoke_family(db, session["family_id"])
        db.commit()  # keep the revocation even though this request fails
        raise RefreshError(401, "Your session has ended. Please sign in again.")
    if session["revoked_at"] is not None or session["expires_at"] <= now:
        raise RefreshError(401, "Your session has ended. Please sign in again.")

    user = find_one(db, users, users.c.id == session["user_id"])
    if not user:
        raise RefreshError(401, "Your session has ended. Please sign in again.")
    message = inactive_account_message(user)
    if message:
        revoke_user_sessions(db, user["id"])
        db.commit()
        raise RefreshError(403, message)

    new_session, secret = _new_session(db, user["id"], session["family_id"], user_agent or session["user_agent"])
    db.execute(
        update(sessions)
        .where(sessions.c.id == session["id"], sessions.c.replaced_by.is_(None))
        .values(replaced_by=new_session["id"], revoked_at=now, last_used_at=now)
    )
    return _issue_tokens(db, user, new_session, secret)


def end_session_by_refresh_token(db, token: str) -> bool:
    session = _find_session_by_token(db, token)
    if not session:
        return False
    revoke_family(db, session["family_id"])
    return True


def _session_is_live(session: dict | None, user_id: int) -> bool:
    return bool(
        session
        and session["user_id"] == user_id
        and session["revoked_at"] is None
        and session["expires_at"] > utcnow()
    )


def resolve_socket_identity(token: str) -> dict | None:
    """For the WebSocket: claims of a valid token whose session and account are still active."""
    claims = decode_access_token(token)
    if not claims:
        return None
    with engine.connect() as db:
        session = find_one(db, sessions, sessions.c.id == claims["sid"])
        user = find_one(db, users, users.c.id == claims["user_id"])
    if not _session_is_live(session, claims["user_id"]) or not user or inactive_account_message(user):
        return None
    return {"user_id": user["id"], "role": user["role"]}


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
        session_id = int(payload["sid"])  # tokens from before sessions existed have none
    except (JWTError, ValueError, KeyError, TypeError):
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
    # Logging out (or "sign out everywhere") ends the session, so its tokens stop working at once.
    if not _session_is_live(find_one(db, sessions, sessions.c.id == session_id), user_id):
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Your session has ended. Please sign in again.",
            headers={"WWW-Authenticate": "Bearer"},
        )
    user = {**user, "session_id": session_id}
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
