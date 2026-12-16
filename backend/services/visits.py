"""
One place that moves a visit through its lifecycle.

A visit is stored in three tables: the patient row (queue entry), its
appointment, and its OPD token. Every state change goes through here so the
three never drift apart, whichever panel (doctor, reception, tokens)
triggered it. All of it runs inside the request's single transaction, so a
failure part-way leaves nothing half-written.

Each booking creates its own patient row, so a patient has exactly one
appointment and at most one active token at a time.
"""
from __future__ import annotations

from datetime import datetime

import models
from database import (
    appointments,
    find_one,
    opd_tokens,
    patients,
    update_rows,
    utcnow,
)
from services.hospital import next_queue_number
from services.opd import create_opd_token

ACTIVE_TOKEN_STATUSES = [
    models.OpdTokenStatusEnum.WAITING,
    models.OpdTokenStatusEnum.IN_PROGRESS,
]


def find_appointment(db, patient_id: int) -> dict | None:
    return find_one(
        db,
        appointments,
        appointments.c.patient_id == patient_id,
        order_by=appointments.c.appointment_date.desc(),
    )


def find_active_token(db, patient_id: int) -> dict | None:
    return find_one(
        db,
        opd_tokens,
        opd_tokens.c.patient_id == patient_id,
        opd_tokens.c.status.in_(ACTIVE_TOKEN_STATUSES),
        order_by=[opd_tokens.c.created_at, opd_tokens.c.id],
    )


def _close_active_tokens(db, patient_id: int, status: str, now: datetime) -> None:
    update_rows(
        db,
        opd_tokens,
        {"status": status, "completed_at": now},
        opd_tokens.c.patient_id == patient_id,
        opd_tokens.c.status.in_(ACTIVE_TOKEN_STATUSES),
    )


def start_visit(db, patient: dict, *, now: datetime | None = None) -> dict | None:
    """Mark the patient as being seen. Returns the (now in-progress) token, if any."""
    now = now or utcnow()
    if not patient.get("started_serving_at"):
        update_rows(db, patients, {"started_serving_at": now}, patients.c.id == patient["id"])
        patient["started_serving_at"] = now

    appointment = find_appointment(db, patient["id"])
    if appointment and not appointment.get("started_at"):
        update_rows(db, appointments, {"started_at": now}, appointments.c.id == appointment["id"])

    token = find_active_token(db, patient["id"])
    if token and token["status"] == models.OpdTokenStatusEnum.WAITING:
        update_rows(
            db,
            opd_tokens,
            {"status": models.OpdTokenStatusEnum.IN_PROGRESS, "called_at": now},
            opd_tokens.c.id == token["id"],
            opd_tokens.c.status == models.OpdTokenStatusEnum.WAITING,
        )
        token["status"] = models.OpdTokenStatusEnum.IN_PROGRESS
        token["called_at"] = now
    return token


def complete_visit(db, patient: dict, *, now: datetime | None = None) -> dict:
    """Mark the patient, their appointment and their active token as completed."""
    now = now or utcnow()
    appointment = find_appointment(db, patient["id"])

    started = patient.get("started_serving_at")
    if not started:
        started = (
            (appointment or {}).get("started_at")
            or (appointment or {}).get("appointment_date")
            or patient.get("created_at")
            or now
        )
        started = min(started, now)

    completed_at = patient.get("completed_at") or now
    update_rows(
        db,
        patients,
        {"status": models.StatusEnum.COMPLETED, "completed_at": completed_at, "started_serving_at": started},
        patients.c.id == patient["id"],
    )
    patient.update(status=models.StatusEnum.COMPLETED, completed_at=completed_at, started_serving_at=started)

    if appointment:
        update_rows(
            db,
            appointments,
            {
                "status": models.StatusEnum.COMPLETED,
                "completed_at": appointment.get("completed_at") or now,
                "started_at": appointment.get("started_at") or started,
            },
            appointments.c.id == appointment["id"],
        )

    _close_active_tokens(db, patient["id"], models.OpdTokenStatusEnum.COMPLETED, now)
    return patient


def cancel_visit(db, patient: dict, *, now: datetime | None = None) -> dict:
    """Cancel the patient, their appointment and their active token."""
    now = now or utcnow()
    update_rows(db, patients, {"status": models.StatusEnum.CANCELLED}, patients.c.id == patient["id"])
    patient["status"] = models.StatusEnum.CANCELLED

    appointment = find_appointment(db, patient["id"])
    if appointment and appointment.get("status") == models.StatusEnum.WAITING:
        update_rows(db, appointments, {"status": models.StatusEnum.CANCELLED}, appointments.c.id == appointment["id"])

    _close_active_tokens(db, patient["id"], models.OpdTokenStatusEnum.CANCELLED, now)
    return patient


def transfer_visit(db, patient: dict, *, doctor_id: int, now: datetime | None = None) -> dict:
    """
    Move a waiting patient to another doctor: new queue number, appointment
    reassigned, and the old doctor's token replaced by one in the new doctor's
    sequence (token numbers are per doctor per day).
    """
    now = now or utcnow()
    queue_number = next_queue_number(db, doctor_id)
    update_rows(
        db,
        patients,
        {"doctor_id": doctor_id, "queue_number": queue_number},
        patients.c.id == patient["id"],
    )
    patient["doctor_id"] = doctor_id
    patient["queue_number"] = queue_number

    appointment = find_appointment(db, patient["id"])
    if appointment and appointment.get("status") == models.StatusEnum.WAITING:
        update_rows(db, appointments, {"doctor_id": doctor_id}, appointments.c.id == appointment["id"])

    _close_active_tokens(db, patient["id"], models.OpdTokenStatusEnum.CANCELLED, now)
    create_opd_token(db, patient_id=patient["id"], doctor_id=doctor_id)
    return patient
