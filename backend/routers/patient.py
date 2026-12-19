from fastapi import APIRouter, BackgroundTasks, Depends, HTTPException, status

import models, schemas
from auth_utils import get_current_user, require_role
from database import DB, appointments, find_all, find_one, opd_tokens, patients, users, utcnow
from ml_engine import compute_patient_eta_minutes, compute_queue_estimates, estimate_next_service_minutes
from realtime import emit_queue_update
from sms_notifications import notify_new_appointment_sms
from services.hospital import (
    create_appointment_for_patient,
    create_patient_with_queue,
    map_queue_patient,
)
from services.opd import create_opd_token
from services.visits import find_active_token
from ws_payloads import patient_payload

router = APIRouter(prefix="/patient", tags=["patient"])


def _get_visible_patient(db, patient_id: int, current_user: dict) -> dict:
    """
    Load a patient record the caller may see: a patient only their own bookings,
    a doctor only patients assigned to them, reception/admin anyone.
    Anything else is a 404 so IDs can't be probed.
    """
    patient = find_one(db, patients, patients.c.id == patient_id)
    role = current_user.get("role")
    allowed = patient is not None and (
        role in (models.UserRoleEnum.RECEPTIONIST, models.UserRoleEnum.ADMIN)
        or (role == models.UserRoleEnum.DOCTOR and patient.get("doctor_id") == current_user["id"])
        or (role == models.UserRoleEnum.PATIENT and patient.get("user_id") == current_user["id"])
    )
    if not allowed:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Not found")
    return patient


@router.post("/book", response_model=schemas.PatientOut)
def book_appointment(
    patient_in: schemas.PatientCreate,
    background_tasks: BackgroundTasks,
    db=DB,
    current_user=Depends(require_role(models.UserRoleEnum.PATIENT)),
):
    doctor = find_one(
        db, users, users.c.id == patient_in.doctor_id, users.c.role == models.UserRoleEnum.DOCTOR, users.c.account_status == models.AccountStatusEnum.ACTIVE
    )
    if not doctor:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Doctor not found")
    if not doctor.get("is_available", True):
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Selected doctor is currently unavailable",
        )

    patient = create_patient_with_queue(
        db,
        name=patient_in.name,
        age=patient_in.age,
        gender=patient_in.gender,
        contact_number=patient_in.contact_number,
        symptoms=patient_in.symptoms,
        priority=patient_in.priority,
        doctor_id=patient_in.doctor_id,
        user_id=current_user["id"],
    )
    create_appointment_for_patient(db, patient_id=patient["id"], doctor_id=patient_in.doctor_id)
    create_opd_token(db, patient_id=patient["id"], doctor_id=patient_in.doctor_id)

    emit_queue_update(
        background_tasks,
        event_type="NEW_APPOINTMENT",
        data=patient_payload(patient),
    )
    eta = compute_patient_eta_minutes(db, patient)
    background_tasks.add_task(
        notify_new_appointment_sms,
        patient.get("contact_number"),
        queue_number=patient.get("queue_number"),
        eta_minutes=eta,
        doctor_name=doctor.get("name"),
    )

    return patient


@router.get("/current", response_model=schemas.CurrentVisit)
def get_current_visit(db=DB, current_user=Depends(require_role(models.UserRoleEnum.PATIENT))):
    """
    The visit this patient account should be watching: the latest booking still
    waiting, otherwise the latest booking made today. Lets the dashboard find
    the patient's place in the queue again after a reload or on another device.
    """
    waiting = find_one(
        db,
        patients,
        patients.c.user_id == current_user["id"],
        patients.c.status == models.StatusEnum.WAITING,
        order_by=[patients.c.created_at.desc(), patients.c.id.desc()],
    )
    if waiting:
        return schemas.CurrentVisit(patient_id=waiting["id"])
    start_of_day = utcnow().replace(hour=0, minute=0, second=0, microsecond=0)
    today = find_one(
        db,
        patients,
        patients.c.user_id == current_user["id"],
        patients.c.created_at >= start_of_day,
        order_by=[patients.c.created_at.desc(), patients.c.id.desc()],
    )
    return schemas.CurrentVisit(patient_id=today["id"] if today else None)


@router.get("/status/{id}", response_model=schemas.QueuePatient)
def get_status(id: int, db=DB, current_user: dict = Depends(get_current_user)):
    patient = _get_visible_patient(db, id, current_user)
    estimates = compute_queue_estimates(db, patient["doctor_id"])
    token_number = next(
        (idx + 1 for idx, e in enumerate(estimates) if e.patient.get("id") == patient["id"]),
        patient.get("queue_number", 0),
    )
    estimated_wait = compute_patient_eta_minutes(db, patient)
    return map_queue_patient(db, patient, queue_number=token_number, estimated_wait_minutes=estimated_wait)


@router.get("/live-status/{id}", response_model=schemas.LiveQueueStatus)
def get_live_status(id: int, db=DB, current_user: dict = Depends(get_current_user)):
    patient = _get_visible_patient(db, id, current_user)

    estimates = compute_queue_estimates(db, patient["doctor_id"])
    now_serving = estimates[0].patient if estimates else None
    token_number = next(
        (idx + 1 for idx, e in enumerate(estimates) if e.patient.get("id") == patient["id"]),
        patient.get("queue_number", 0),
    )
    eta = compute_patient_eta_minutes(db, patient)
    avg_service = int(round(estimate_next_service_minutes(db, patient["doctor_id"])))
    own_token = find_active_token(db, patient["id"]) or find_one(
        db, opd_tokens, opd_tokens.c.patient_id == patient["id"], order_by=[opd_tokens.c.id.desc()]
    )
    serving_token = find_one(
        db,
        opd_tokens,
        opd_tokens.c.doctor_id == patient["doctor_id"],
        opd_tokens.c.status == models.OpdTokenStatusEnum.IN_PROGRESS,
        order_by=[opd_tokens.c.called_at.desc(), opd_tokens.c.id.desc()],
    )
    doctor = find_one(db, users, users.c.id == patient["doctor_id"])
    return schemas.LiveQueueStatus(
        patient=map_queue_patient(
            db,
            patient,
            queue_number=token_number,
            estimated_wait_minutes=eta,
        ),
        current_token_id=now_serving.get("id") if now_serving else None,
        current_token_queue_number=1 if now_serving else None,
        waiting_count=len(estimates),
        doctor_average_service_minutes=avg_service,
        token_number=own_token["token_number"] if own_token else None,
        token_status=own_token["status"] if own_token else None,
        now_serving_token_number=serving_token["token_number"] if serving_token else None,
        doctor_name=doctor["name"] if doctor else None,
    )


@router.get("/appointments/{id}", response_model=list[schemas.AppointmentOut])
def get_appointments(id: int, db=DB, current_user: dict = Depends(get_current_user)):
    _get_visible_patient(db, id, current_user)
    return find_all(
        db,
        appointments,
        appointments.c.patient_id == id,
        order_by=appointments.c.appointment_date.desc(),
    )
