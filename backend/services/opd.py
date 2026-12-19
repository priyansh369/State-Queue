from __future__ import annotations

from datetime import datetime

from sqlalchemy import case, func, select

import models
from database import (
    LOCK_TOKEN_NUMBER,
    find_all,
    find_one,
    insert_row,
    lock_numbering,
    opd_tokens,
    patients,
    update_returning,
    users,
    utcnow,
)

CLOSED_TOKEN_STATUSES = [
    models.OpdTokenStatusEnum.COMPLETED,
    models.OpdTokenStatusEnum.CANCELLED,
]

# Queue order shared by the doctor queue, "call next" and the waiting screen:
# emergencies first, then by when the patient joined (not when the token was
# printed, so a transferred patient keeps their place).
_PRIORITY_RANK = case((patients.c.priority == models.PriorityEnum.EMERGENCY, 0), else_=1)
_QUEUE_ORDER = (_PRIORITY_RANK, patients.c.created_at, opd_tokens.c.id)


def _token_day(value: datetime | None = None) -> str:
    dt = value or utcnow()
    return dt.strftime("%Y-%m-%d")


def create_opd_token(
    db,
    *,
    patient_id: int,
    doctor_id: int,
) -> dict:
    now = utcnow()
    day = _token_day(now)
    # Token numbers restart each day per doctor. Hold the doctor's numbering
    # lock so concurrent requests can't both take "max + 1".
    lock_numbering(db, LOCK_TOKEN_NUMBER, doctor_id)
    current = db.execute(
        select(func.max(opd_tokens.c.token_number)).where(
            opd_tokens.c.doctor_id == doctor_id, opd_tokens.c.token_day == day
        )
    ).scalar()
    return insert_row(
        db,
        opd_tokens,
        {
            "token_number": int(current or 0) + 1,
            "patient_id": patient_id,
            "doctor_id": doctor_id,
            "status": models.OpdTokenStatusEnum.WAITING,
            "created_at": now,
            "called_at": None,
            "completed_at": None,
            "token_day": day,
        },
    )


def list_doctor_tokens(
    db,
    *,
    doctor_id: int,
    include_completed: bool = True,
) -> list[dict]:
    where = [opd_tokens.c.doctor_id == doctor_id]
    if not include_completed:
        where.append(opd_tokens.c.status.not_in(CLOSED_TOKEN_STATUSES))
    return find_all(db, opd_tokens, *where, order_by=[opd_tokens.c.created_at, opd_tokens.c.id])


def waiting_tokens_in_queue_order(db, *, doctor_id: int, limit: int | None = None) -> list[dict]:
    stmt = (
        select(opd_tokens)
        .join(patients, patients.c.id == opd_tokens.c.patient_id)
        .where(
            opd_tokens.c.doctor_id == doctor_id,
            opd_tokens.c.status == models.OpdTokenStatusEnum.WAITING,
        )
        .order_by(*_QUEUE_ORDER)
    )
    if limit is not None:
        stmt = stmt.limit(limit)
    return [dict(r._mapping) for r in db.execute(stmt)]


def call_next_waiting_token(db, *, doctor_id: int) -> dict | None:
    """
    Atomically claim the first waiting token in queue order. FOR UPDATE SKIP
    LOCKED means two desks pressing "call next" at once get different patients.
    """
    next_id = (
        select(opd_tokens.c.id)
        .join(patients, patients.c.id == opd_tokens.c.patient_id)
        .where(
            opd_tokens.c.doctor_id == doctor_id,
            opd_tokens.c.status == models.OpdTokenStatusEnum.WAITING,
        )
        .order_by(*_QUEUE_ORDER)
        .limit(1)
        .with_for_update(of=opd_tokens, skip_locked=True)
        .scalar_subquery()
    )
    return update_returning(
        db,
        opd_tokens,
        {"status": models.OpdTokenStatusEnum.IN_PROGRESS, "called_at": utcnow()},
        opd_tokens.c.id == next_id,
    )


def complete_token(db, *, token: dict) -> dict:
    return update_returning(
        db,
        opd_tokens,
        {"status": models.OpdTokenStatusEnum.COMPLETED, "completed_at": utcnow()},
        opd_tokens.c.id == token["id"],
    ) or token


def waiting_screen_summary(
    db,
    *,
    doctor_id: int,
    limit_upcoming: int = 10,
) -> tuple[dict, dict | None, dict | None, list[dict]]:
    doctor = find_one(
        db,
        users,
        users.c.id == doctor_id,
        users.c.role == models.UserRoleEnum.DOCTOR,
        users.c.account_status == models.AccountStatusEnum.ACTIVE,
    )
    if not doctor:
        raise ValueError("Doctor not found")

    now_serving = find_one(
        db,
        opd_tokens,
        opd_tokens.c.doctor_id == doctor_id,
        opd_tokens.c.status == models.OpdTokenStatusEnum.IN_PROGRESS,
        order_by=[opd_tokens.c.called_at.desc(), opd_tokens.c.id.desc()],
    )
    waiting_tokens = waiting_tokens_in_queue_order(db, doctor_id=doctor_id, limit=max(1, limit_upcoming))
    next_token = waiting_tokens[0] if waiting_tokens else None
    return doctor, now_serving, next_token, waiting_tokens


def count_waiting_tokens(db, *, doctor_id: int) -> int:
    return int(
        db.execute(
            select(func.count())
            .select_from(opd_tokens)
            .where(
                opd_tokens.c.doctor_id == doctor_id,
                opd_tokens.c.status == models.OpdTokenStatusEnum.WAITING,
            )
        ).scalar_one()
    )


def public_display_name(name: str | None) -> str:
    """'Asha Mehta' -> 'Asha M.' so a public screen never shows full names."""
    parts = (name or "").split()
    if not parts:
        return "Patient"
    first = parts[0][:14]
    return f"{first} {parts[-1][0].upper()}." if len(parts) > 1 else first
