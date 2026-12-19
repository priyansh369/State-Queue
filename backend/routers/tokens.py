from __future__ import annotations

from datetime import datetime

from fastapi import APIRouter, BackgroundTasks, Depends, HTTPException, Query, status

import models, schemas
from auth_utils import require_role
from sqlalchemy import exists, select

from database import DB, find_all, find_one, opd_tokens, patients, users
from realtime import emit_queue_update
from services.opd import (
    CLOSED_TOKEN_STATUSES,
    call_next_waiting_token,
    complete_token,
    create_opd_token,
    count_waiting_tokens,
    list_doctor_tokens,
    public_display_name,
    waiting_screen_summary,
)
from services.visits import complete_visit, start_visit
from ml_engine import compute_queue_estimates, estimate_next_service_minutes
from services.schedule import doctor_availability

router = APIRouter(prefix="/tokens", tags=["tokens"])


def _tokens_out(db, tokens: list[dict]) -> list[schemas.OpdTokenOut]:
    """Attach patient/doctor names with one query each, not one per token."""
    if not tokens:
        return []
    patient_names = dict(
        db.execute(
            select(patients.c.id, patients.c.name).where(patients.c.id.in_({t["patient_id"] for t in tokens}))
        ).all()
    )
    doctor_names = dict(
        db.execute(select(users.c.id, users.c.name).where(users.c.id.in_({t["doctor_id"] for t in tokens}))).all()
    )
    return [
        schemas.OpdTokenOut(
            id=t["id"],
            token_number=t["token_number"],
            patient_id=t["patient_id"],
            doctor_id=t["doctor_id"],
            status=t["status"],
            created_at=t["created_at"],
            called_at=t.get("called_at"),
            completed_at=t.get("completed_at"),
            patient_name=patient_names.get(t["patient_id"]),
            doctor_name=doctor_names.get(t["doctor_id"]),
        )
        for t in tokens
    ]


def _to_token_out(db, token: dict) -> schemas.OpdTokenOut:
    return _tokens_out(db, [token])[0]


@router.post("/generate", response_model=schemas.OpdTokenOut)
def generate_token(
    body: schemas.CreateTokenRequest,
    background_tasks: BackgroundTasks,
    db=DB,
    current_user=Depends(require_role(models.UserRoleEnum.RECEPTIONIST, models.UserRoleEnum.ADMIN)),
):
    patient = find_one(db, patients, patients.c.id == body.patient_id)
    if not patient:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Patient not found")
    if patient.get("status") != models.StatusEnum.WAITING:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="Patient is not waiting")
    if patient.get("doctor_id") != body.doctor_id:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Patient is assigned to a different doctor; transfer them first",
        )
    doctor = find_one(db, users, users.c.id == body.doctor_id, users.c.role == models.UserRoleEnum.DOCTOR)
    if not doctor:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Doctor not found")

    active = find_one(
        db,
        opd_tokens,
        opd_tokens.c.patient_id == patient["id"],
        opd_tokens.c.status.not_in(CLOSED_TOKEN_STATUSES),
    )
    if active:
        return _to_token_out(db, active)

    token = create_opd_token(db, patient_id=patient["id"], doctor_id=doctor["id"])
    emit_queue_update(
        background_tasks,
        event_type="TOKEN_GENERATED",
        data={
            "doctor_id": token["doctor_id"],
            "patient_id": token["patient_id"],
            "token_id": token["id"],
            "token_number": token["token_number"],
            "status": token["status"],
        },
    )
    return _to_token_out(db, token)


@router.get("", response_model=list[schemas.OpdTokenOut])
def get_tokens(
    doctor_id: int | None = Query(default=None, gt=0),
    include_completed: bool = True,
    db=DB,
    current_user=Depends(require_role(models.UserRoleEnum.RECEPTIONIST, models.UserRoleEnum.DOCTOR, models.UserRoleEnum.ADMIN)),
):
    effective_doctor_id = doctor_id
    if current_user.get("role") == models.UserRoleEnum.DOCTOR:
        effective_doctor_id = current_user["id"]
    if not effective_doctor_id:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="doctor_id is required")
    tokens = list_doctor_tokens(db, doctor_id=effective_doctor_id, include_completed=include_completed)
    return _tokens_out(db, tokens)


@router.post("/call-next", response_model=schemas.OpdTokenOut)
def call_next_token(
    background_tasks: BackgroundTasks,
    doctor_id: int | None = Query(default=None, gt=0),
    db=DB,
    current_user=Depends(require_role(models.UserRoleEnum.RECEPTIONIST, models.UserRoleEnum.DOCTOR, models.UserRoleEnum.ADMIN)),
):
    effective_doctor_id = doctor_id
    if current_user.get("role") == models.UserRoleEnum.DOCTOR:
        effective_doctor_id = current_user["id"]
    if not effective_doctor_id:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="doctor_id is required")

    token = call_next_waiting_token(db, doctor_id=effective_doctor_id)
    if not token:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="No waiting token found")

    patient = find_one(db, patients, patients.c.id == token["patient_id"])
    if patient:
        start_visit(db, patient, now=token.get("called_at"))

    emit_queue_update(
        background_tasks,
        event_type="TOKEN_CALLED",
        data={
            "doctor_id": token["doctor_id"],
            "patient_id": token["patient_id"],
            "token_id": token["id"],
            "token_number": token["token_number"],
            "status": token["status"],
        },
    )
    return _to_token_out(db, token)


@router.post("/{token_id}/complete", response_model=schemas.OpdTokenOut)
def mark_token_complete(
    token_id: int,
    background_tasks: BackgroundTasks,
    db=DB,
    current_user=Depends(require_role(models.UserRoleEnum.RECEPTIONIST, models.UserRoleEnum.DOCTOR, models.UserRoleEnum.ADMIN)),
):
    token = find_one(db, opd_tokens, opd_tokens.c.id == token_id)
    if not token:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Token not found")
    if current_user.get("role") == models.UserRoleEnum.DOCTOR and token["doctor_id"] != current_user["id"]:
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="Not allowed")

    if token["status"] != models.OpdTokenStatusEnum.IN_PROGRESS:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="Only a called token can be completed")

    patient = find_one(db, patients, patients.c.id == token["patient_id"])
    if patient:
        complete_visit(db, patient)
    else:
        complete_token(db, token=token)

    emit_queue_update(
        background_tasks,
        event_type="TOKEN_COMPLETED",
        data={
            "doctor_id": token["doctor_id"],
            "patient_id": token["patient_id"],
            "token_id": token["id"],
            "token_number": token["token_number"],
            "status": models.OpdTokenStatusEnum.COMPLETED,
        },
    )
    latest = find_one(db, opd_tokens, opd_tokens.c.id == token_id)
    return _to_token_out(db, latest)


@router.get("/waiting-screen/{doctor_id}", response_model=schemas.WaitingScreenSummary)
def get_waiting_screen(
    doctor_id: int,
    db=DB,
):
    """Public (no login): feeds the waiting-room TV, so names are shortened and no ids are sent."""
    try:
        doctor, now_serving, next_token, upcoming = waiting_screen_summary(
            db,
            doctor_id=doctor_id,
            limit_upcoming=12,
        )
    except ValueError:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Doctor not found")

    shown = [t for t in [now_serving, *upcoming] if t]
    patient_rows = {}
    if shown:
        patient_rows = {
            r.id: r
            for r in db.execute(
                select(patients.c.id, patients.c.name, patients.c.priority).where(
                    patients.c.id.in_({t["patient_id"] for t in shown})
                )
            )
        }
    eta_by_patient = {e.patient["id"]: e.eta_minutes for e in compute_queue_estimates(db, doctor_id)}
    info = doctor_availability(db, doctor)

    def public(token: dict | None, with_eta: bool = True) -> schemas.PublicToken | None:
        if not token:
            return None
        row = patient_rows.get(token["patient_id"])
        return schemas.PublicToken(
            token_number=token["token_number"],
            display_name=public_display_name(row.name if row else None),
            status=token["status"],
            priority=(row.priority if row else None) or models.PriorityEnum.NORMAL,
            estimated_wait_minutes=eta_by_patient.get(token["patient_id"]) if with_eta else None,
        )

    return schemas.WaitingScreenSummary(
        doctor_id=doctor["id"],
        doctor_name=doctor["name"],
        now_serving=public(now_serving, with_eta=False),
        next_token=public(next_token),
        upcoming_tokens=[public(t) for t in upcoming],
        waiting_count=count_waiting_tokens(db, doctor_id=doctor_id),
        average_service_minutes=int(round(estimate_next_service_minutes(db, doctor_id))),
        accepting_bookings=info.bookable,
        availability_label=info.label,
        closed_message=None if info.bookable else info.message,
        refreshed_at=datetime.utcnow(),
    )


@router.get("/generation-candidates", response_model=list[schemas.PatientOut])
def token_generation_candidates(
    doctor_id: int = Query(gt=0),
    db=DB,
    current_user=Depends(require_role(models.UserRoleEnum.RECEPTIONIST, models.UserRoleEnum.ADMIN)),
):
    # Waiting patients of this doctor who don't hold an active token yet.
    has_active_token = exists().where(
        opd_tokens.c.patient_id == patients.c.id,
        opd_tokens.c.status.not_in(CLOSED_TOKEN_STATUSES),
    )
    return find_all(
        db,
        patients,
        patients.c.doctor_id == doctor_id,
        patients.c.status == models.StatusEnum.WAITING,
        ~has_active_token,
        order_by=patients.c.created_at,
    )
