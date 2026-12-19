"""
PostgreSQL data layer (SQLAlchemy Core + psycopg 3).

Rows travel through the app as plain dicts, the same shape the routers and
services already use. Each HTTP request runs in ONE transaction (see get_db):
if anything fails, nothing is written, so a patient, their appointment and
their token can never end up half-updated.

Timestamps are stored as naive UTC (TIMESTAMP WITHOUT TIME ZONE), matching
utcnow() below and the API's existing output.
"""
from __future__ import annotations

import os
from datetime import datetime, timezone
from typing import Any, Iterator

from dotenv import load_dotenv
from fastapi import Depends
from sqlalchemy import (
    Boolean,
    CheckConstraint,
    Column,
    Date,
    DateTime,
    ForeignKey,
    Identity,
    Index,
    Integer,
    MetaData,
    SmallInteger,
    String,
    Table,
    Text,
    Time,
    UniqueConstraint,
    create_engine,
    func,
    insert as sa_insert,
    select,
    text,
    update as sa_update,
)
from sqlalchemy.engine import Connection, Engine

load_dotenv()


def _normalize_url(url: str) -> str:
    # Hosts (Render, Neon, Supabase) hand out postgres:// or postgresql:// URLs;
    # point SQLAlchemy at the psycopg 3 driver explicitly.
    for prefix in ("postgres://", "postgresql://"):
        if url.startswith(prefix):
            return "postgresql+psycopg://" + url[len(prefix):]
    return url


DATABASE_URL = _normalize_url(
    os.getenv("DATABASE_URL", "postgresql://postgres:postgres@127.0.0.1:5432/statq")
)

engine: Engine = create_engine(
    DATABASE_URL,
    pool_pre_ping=True,  # survive idle connections dropped by hosted Postgres
    pool_size=int(os.getenv("DB_POOL_SIZE", "5")),
    max_overflow=int(os.getenv("DB_MAX_OVERFLOW", "5")),
)


def utcnow() -> datetime:
    return datetime.now(timezone.utc).replace(tzinfo=None)


# ---------------------------------------------------------------------------
# Schema
# ---------------------------------------------------------------------------
metadata = MetaData()

users = Table(
    "users",
    metadata,
    Column("id", Integer, Identity(), primary_key=True),
    Column("name", String(120), nullable=False),
    Column("email", String(320), nullable=False, unique=True),
    Column("password", String(255), nullable=False),
    Column("role", String(20), nullable=False, index=True),
    Column("is_available", Boolean, nullable=False, server_default=text("true")),
    Column("created_at", DateTime, nullable=False),
    # One-time password reset code issued by reception (see routers/reception.py).
    Column("reset_code_hash", String(64)),
    Column("reset_expires_at", DateTime),
    Column("reset_attempts", Integer, nullable=False, server_default=text("0")),
    Column("reset_issued_by", Integer),
    # Staff (doctor/receptionist) sign-ups start "pending" until an admin approves them.
    Column("account_status", String(20), nullable=False, server_default=text("'active'")),
    # Wrong-password lockout (see routers/auth.py login).
    Column("failed_login_count", Integer, nullable=False, server_default=text("0")),
    Column("locked_until", DateTime),
    CheckConstraint("role IN ('patient', 'doctor', 'receptionist', 'admin')", name="users_role_check"),
    CheckConstraint(
        "account_status IN ('active', 'pending', 'disabled')", name="users_account_status_check"
    ),
)
# Emails are matched case-insensitively at login/sign-up; enforce that here too.
Index("users_email_lower_key", func.lower(users.c.email), unique=True)

patients = Table(
    "patients",
    metadata,
    Column("id", Integer, Identity(), primary_key=True),
    Column("name", String(120), nullable=False),
    Column("age", Integer, nullable=False),
    Column("gender", String(10), nullable=False),
    Column("contact_number", String(32), nullable=False),
    Column("symptoms", Text, nullable=False),
    Column("priority", String(20), nullable=False),
    Column("status", String(20), nullable=False),
    Column("queue_number", Integer, nullable=False),
    Column("doctor_id", Integer, ForeignKey("users.id"), nullable=False),
    Column("user_id", Integer, ForeignKey("users.id", ondelete="SET NULL")),
    Column("created_at", DateTime, nullable=False),
    Column("started_serving_at", DateTime),
    Column("completed_at", DateTime),
    # When the patient checked in at the clinic. Walk-ins registered at reception are here already.
    Column("arrived_at", DateTime),
    UniqueConstraint("doctor_id", "queue_number", name="patients_doctor_queue_number_key"),
    CheckConstraint("priority IN ('normal', 'emergency')", name="patients_priority_check"),
    CheckConstraint("status IN ('waiting', 'completed', 'cancelled')", name="patients_status_check"),
    Index("ix_patients_doctor_status", "doctor_id", "status"),
    Index("ix_patients_user", "user_id"),
    Index("ix_patients_created_at", "created_at"),
)

appointments = Table(
    "appointments",
    metadata,
    Column("id", Integer, Identity(), primary_key=True),
    Column("patient_id", Integer, ForeignKey("patients.id", ondelete="CASCADE"), nullable=False),
    Column("doctor_id", Integer, ForeignKey("users.id"), nullable=False),
    Column("appointment_date", DateTime, nullable=False),
    Column("status", String(20), nullable=False),
    Column("created_at", DateTime, nullable=False),
    Column("started_at", DateTime),
    Column("completed_at", DateTime),
    CheckConstraint("status IN ('waiting', 'completed', 'cancelled')", name="appointments_status_check"),
    Index("ix_appointments_patient", "patient_id", "appointment_date"),
    Index("ix_appointments_doctor_status", "doctor_id", "status"),
)

audit_logs = Table(
    "audit_logs",
    metadata,
    Column("id", Integer, Identity(), primary_key=True),
    Column("user_id", Integer, ForeignKey("users.id"), nullable=False),
    Column("action", String(120), nullable=False),
    Column("patient_id", Integer, ForeignKey("patients.id", ondelete="SET NULL")),
    Column("timestamp", DateTime, nullable=False),
    Index("ix_audit_logs_timestamp", "timestamp"),
    Index("ix_audit_logs_patient", "patient_id"),
)

opd_tokens = Table(
    "opd_tokens",
    metadata,
    Column("id", Integer, Identity(), primary_key=True),
    Column("token_number", Integer, nullable=False),
    Column("patient_id", Integer, ForeignKey("patients.id", ondelete="CASCADE"), nullable=False),
    Column("doctor_id", Integer, ForeignKey("users.id"), nullable=False),
    Column("status", String(20), nullable=False),
    Column("created_at", DateTime, nullable=False),
    Column("called_at", DateTime),
    Column("completed_at", DateTime),
    Column("token_day", String(10), nullable=False),  # YYYY-MM-DD (UTC); numbers restart daily
    UniqueConstraint("doctor_id", "token_day", "token_number", name="opd_tokens_doctor_day_number_key"),
    CheckConstraint(
        "status IN ('waiting', 'in_progress', 'completed', 'cancelled')", name="opd_tokens_status_check"
    ),
    Index("ix_opd_tokens_doctor_status", "doctor_id", "status"),
    Index("ix_opd_tokens_patient", "patient_id"),
)


# One row per sign-in. The refresh token is "<id>.<secret>"; only a hash of the
# secret is stored. Renewing replaces the row with a new one in the same family,
# so a stolen, already-used refresh token can be detected (see auth_utils).
sessions = Table(
    "sessions",
    metadata,
    Column("id", Integer, Identity(), primary_key=True),
    Column("user_id", Integer, ForeignKey("users.id", ondelete="CASCADE"), nullable=False, index=True),
    Column("family_id", String(36), nullable=False, index=True),
    Column("secret_hash", String(64), nullable=False),
    Column("user_agent", String(200)),
    Column("created_at", DateTime, nullable=False),
    Column("last_used_at", DateTime, nullable=False),
    Column("expires_at", DateTime, nullable=False),
    Column("revoked_at", DateTime),
    Column("replaced_by", Integer),
)

# Weekly working hours: one row per working day (weekday 0 = Monday).
# A doctor with no rows has no schedule and is bookable whenever available.
doctor_hours = Table(
    "doctor_hours",
    metadata,
    Column("id", Integer, Identity(), primary_key=True),
    Column("doctor_id", Integer, ForeignKey("users.id", ondelete="CASCADE"), nullable=False),
    Column("weekday", SmallInteger, nullable=False),
    Column("start_time", Time, nullable=False),
    Column("end_time", Time, nullable=False),
    UniqueConstraint("doctor_id", "weekday", name="doctor_hours_doctor_weekday_key"),
    CheckConstraint("weekday BETWEEN 0 AND 6", name="doctor_hours_weekday_check"),
    CheckConstraint("start_time < end_time", name="doctor_hours_range_check"),
)

# Days off (leave, holidays) in clinic-local dates.
doctor_leave = Table(
    "doctor_leave",
    metadata,
    Column("id", Integer, Identity(), primary_key=True),
    Column("doctor_id", Integer, ForeignKey("users.id", ondelete="CASCADE"), nullable=False),
    Column("day", Date, nullable=False),
    Column("reason", String(120)),
    Column("created_at", DateTime, nullable=False),
    UniqueConstraint("doctor_id", "day", name="doctor_leave_doctor_day_key"),
)

# The doctor's record of one visit (one patients row). Everything except
# private_notes is shared with the patient.
visit_notes = Table(
    "visit_notes",
    metadata,
    Column("id", Integer, Identity(), primary_key=True),
    Column("patient_id", Integer, ForeignKey("patients.id", ondelete="CASCADE"), nullable=False, unique=True),
    Column("doctor_id", Integer, ForeignKey("users.id"), nullable=False),
    Column("diagnosis", String(200)),
    Column("prescription", Text),
    Column("advice", Text),
    Column("follow_up_date", Date),
    Column("private_notes", Text),
    Column("created_at", DateTime, nullable=False),
    Column("updated_at", DateTime, nullable=False),
)

# Columns added after the first release. create_all() only creates missing
# tables, so existing databases get these through idempotent ALTERs.
_UPGRADES = (
    "ALTER TABLE users ADD COLUMN IF NOT EXISTS account_status VARCHAR(20) NOT NULL DEFAULT 'active'",
    "ALTER TABLE users ADD COLUMN IF NOT EXISTS failed_login_count INTEGER NOT NULL DEFAULT 0",
    "ALTER TABLE users ADD COLUMN IF NOT EXISTS locked_until TIMESTAMP WITHOUT TIME ZONE",
    "ALTER TABLE patients ADD COLUMN IF NOT EXISTS arrived_at TIMESTAMP WITHOUT TIME ZONE",
    """
    DO $$ BEGIN
      IF NOT EXISTS (SELECT 1 FROM pg_constraint WHERE conname = 'users_account_status_check') THEN
        ALTER TABLE users ADD CONSTRAINT users_account_status_check
          CHECK (account_status IN ('active', 'pending', 'disabled'));
      END IF;
    END $$
    """,
)


def ensure_schema() -> None:
    """Create any missing tables, indexes and columns. Safe to run on every startup."""
    metadata.create_all(engine)
    with engine.begin() as conn:
        for statement in _UPGRADES:
            conn.execute(text(statement))


def ping_database() -> dict[str, str]:
    with engine.connect() as conn:
        name = conn.execute(text("select current_database()")).scalar_one()
    return {"status": "ok", "database": name}


# ---------------------------------------------------------------------------
# Request-scoped transaction
# ---------------------------------------------------------------------------
def _db_session() -> Iterator[Connection]:
    """
    One connection + transaction per request. Commits when the endpoint
    returns normally and rolls back if it raises. Code that must keep a
    write even when it then raises (e.g. counting a wrong reset code)
    calls db.commit() itself first.
    """
    with engine.connect() as conn:
        try:
            yield conn
            conn.commit()
        except BaseException:
            conn.rollback()
            raise


# scope="function" runs the commit right after the endpoint returns and
# BEFORE the response is sent, so a client that immediately re-fetches
# always sees its own write.
get_db = _db_session
DB = Depends(_db_session, scope="function")


# ---------------------------------------------------------------------------
# Small query helpers returning dicts
# ---------------------------------------------------------------------------
def _as_dict(row) -> dict[str, Any] | None:
    return dict(row._mapping) if row is not None else None


def find_one(db: Connection, table: Table, *where, order_by=None) -> dict[str, Any] | None:
    stmt = select(table).where(*where)
    if order_by is not None:
        stmt = stmt.order_by(*(order_by if isinstance(order_by, (list, tuple)) else [order_by]))
    return _as_dict(db.execute(stmt.limit(1)).first())


def find_all(db: Connection, table: Table, *where, order_by=None, limit: int | None = None) -> list[dict[str, Any]]:
    stmt = select(table).where(*where)
    if order_by is not None:
        stmt = stmt.order_by(*(order_by if isinstance(order_by, (list, tuple)) else [order_by]))
    if limit is not None:
        stmt = stmt.limit(limit)
    return [dict(r._mapping) for r in db.execute(stmt)]


def count(db: Connection, table: Table, *where) -> int:
    return int(db.execute(select(func.count()).select_from(table).where(*where)).scalar_one())


def insert_row(db: Connection, table: Table, values: dict[str, Any]) -> dict[str, Any]:
    row = db.execute(sa_insert(table).values(**values).returning(*table.c)).first()
    return dict(row._mapping)


def update_rows(db: Connection, table: Table, values: dict[str, Any], *where) -> int:
    return db.execute(sa_update(table).where(*where).values(**values)).rowcount


def update_returning(db: Connection, table: Table, values: dict[str, Any], *where) -> dict[str, Any] | None:
    row = db.execute(sa_update(table).where(*where).values(**values).returning(*table.c)).first()
    return _as_dict(row)


# Advisory-lock namespaces for numbering (first key of pg_advisory_xact_lock).
LOCK_QUEUE_NUMBER = 1
LOCK_TOKEN_NUMBER = 2


def lock_numbering(db: Connection, namespace: int, doctor_id: int) -> None:
    """
    Serialize "max + 1" number allocation for one doctor until this
    transaction ends, so two concurrent bookings can't pick the same number.
    Other doctors are not blocked. The unique constraints remain the backstop.
    """
    db.execute(text("SELECT pg_advisory_xact_lock(:ns, :doctor)"), {"ns": namespace, "doctor": doctor_id})
