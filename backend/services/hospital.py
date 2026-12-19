from __future__ import annotations

from datetime import datetime, timezone

from sqlalchemy import func, select

import models, schemas
from database import (
    LOCK_QUEUE_NUMBER,
    appointments,
    audit_logs,
    count,
    find_all,
    insert_row,
    lock_numbering,
    patients,
    utcnow,
)


def _utc_today_start() -> datetime:
    now = datetime.now(timezone.utc)
    return datetime(now.year, now.month, now.day, tzinfo=timezone.utc).replace(tzinfo=None)


def waiting_minutes(patient: dict) -> int:
    return waiting_seconds(patient) // 60


def waiting_seconds(patient: dict) -> int:
    created_at = patient.get("created_at") or utcnow()
    delta = utcnow() - created_at
    return max(int(delta.total_seconds()), 0)


def escalation_required(patient: dict) -> bool:
    return (
        patient.get("status") == models.StatusEnum.WAITING
        and patient.get("priority") == models.PriorityEnum.EMERGENCY
        and waiting_seconds(patient) > 10 * 60
    )


def has_arrived(patient: dict) -> bool:
    """Checked in at the clinic. Walk-ins (no patient account) were registered in person."""
    return bool(patient.get("arrived_at")) or not patient.get("user_id")


def map_queue_patient(
    _db,
    patient: dict,
    queue_number: int,
    estimated_wait_minutes: int | None = None,
) -> schemas.QueuePatient:
    estimated = int(max(estimated_wait_minutes or 0, 0))
    priority = patient.get("priority", models.PriorityEnum.NORMAL)
    return schemas.QueuePatient(
        id=patient["id"],
        name=patient["name"],
        doctor_id=patient["doctor_id"],
        priority=priority,
        priority_rank=0 if priority == models.PriorityEnum.EMERGENCY else 1,
        status=patient.get("status", models.StatusEnum.WAITING),
        queue_number=queue_number,
        symptoms=patient.get("symptoms", ""),
        estimated_wait_minutes=estimated,
        estimated_time=f"{estimated} min",
        waiting_minutes=waiting_minutes(patient),
        waiting_seconds=waiting_seconds(patient),
        escalation_required=escalation_required(patient),
        arrived=has_arrived(patient),
    )


def next_queue_number(db, doctor_id: int) -> int:
    """Next queue number for a doctor. Takes the doctor's numbering lock first."""
    lock_numbering(db, LOCK_QUEUE_NUMBER, doctor_id)
    current = db.execute(
        select(func.max(patients.c.queue_number)).where(patients.c.doctor_id == doctor_id)
    ).scalar()
    return int(current or 0) + 1


def create_patient_with_queue(
    db,
    *,
    name: str,
    age: int,
    gender: str,
    contact_number: str,
    symptoms: str,
    priority: str,
    doctor_id: int,
    user_id: int | None = None,
    arrived: bool = False,
) -> dict:
    return insert_row(
        db,
        patients,
        {
            "name": name,
            "age": age,
            "gender": gender,
            "contact_number": contact_number,
            "symptoms": symptoms,
            "priority": priority,
            "status": models.StatusEnum.WAITING,
            "queue_number": next_queue_number(db, doctor_id),
            "doctor_id": doctor_id,
            "user_id": user_id,
            "created_at": utcnow(),
            "started_serving_at": None,
            "completed_at": None,
            "arrived_at": utcnow() if arrived else None,
        },
    )


def create_appointment_for_patient(db, *, patient_id: int, doctor_id: int) -> dict:
    now = utcnow()
    return insert_row(
        db,
        appointments,
        {
            "patient_id": patient_id,
            "doctor_id": doctor_id,
            "appointment_date": now,
            "status": models.StatusEnum.WAITING,
            "created_at": now,
            "started_at": None,
            "completed_at": None,
        },
    )


def write_audit_log(db, *, user_id: int, action: str, patient_id: int | None = None) -> None:
    insert_row(
        db,
        audit_logs,
        {"user_id": user_id, "action": action, "patient_id": patient_id, "timestamp": utcnow()},
    )


def dashboard_analytics(db, *, doctor_id: int | None = None) -> dict[str, float | int]:
    today_start = _utc_today_start()
    base = [patients.c.doctor_id == doctor_id] if doctor_id is not None else []
    today = [*base, patients.c.created_at >= today_start]

    total_today = count(db, patients, *today)
    emergency_today = count(db, patients, *today, patients.c.priority == models.PriorityEnum.EMERGENCY)
    completed_today = count(db, patients, *today, patients.c.status == models.StatusEnum.COMPLETED)

    waiting_emergencies = find_all(
        db,
        patients,
        *base,
        patients.c.status == models.StatusEnum.WAITING,
        patients.c.priority == models.PriorityEnum.EMERGENCY,
    )
    overdue_count = sum(1 for p in waiting_emergencies if escalation_required(p))

    # Average minutes from joining the queue to completion, for today's completed visits.
    avg_seconds = db.execute(
        select(func.avg(func.extract("epoch", patients.c.completed_at - patients.c.created_at))).where(
            *today,
            patients.c.status == models.StatusEnum.COMPLETED,
            patients.c.completed_at.is_not(None),
            patients.c.completed_at >= patients.c.created_at,
        )
    ).scalar()
    avg_wait = int(round(float(avg_seconds) / 60)) if avg_seconds is not None else 0

    emergency_percentage = round((emergency_today / total_today) * 100, 2) if total_today else 0.0
    completion_rate = round((completed_today / total_today) * 100, 2) if total_today else 0.0

    return {
        "total_patients_today": total_today,
        "average_wait_minutes": avg_wait,
        "emergency_percentage": emergency_percentage,
        "completion_rate": completion_rate,
        "overdue_emergencies": overdue_count,
    }
