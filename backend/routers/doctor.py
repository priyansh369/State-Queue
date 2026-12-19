from fastapi import APIRouter, BackgroundTasks, Depends, HTTPException, status

import models, schemas
from auth_utils import require_role
from database import DB, count, find_one, patients, update_rows, users
from ml_engine import compute_queue_estimates, doctor_queue
from realtime import emit_queue_update
from sms_notifications import notify_now_serving_soon_sms, notify_status_updated_sms
from services.hospital import dashboard_analytics, map_queue_patient, write_audit_log
from services.visits import complete_visit, start_visit
from services.schedule import doctors_with_availability
from ws_payloads import patient_payload

router = APIRouter(prefix="/doctor", tags=["doctor"])


@router.get("/availability", response_model=schemas.DoctorOut)
def get_my_availability(
    db=DB,
    current_user=Depends(require_role(models.UserRoleEnum.DOCTOR)),
):
    doctor = find_one(db, users, users.c.id == current_user["id"])
    if not doctor:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Doctor not found")
    return doctors_with_availability(db, [doctor])[0]


@router.put("/availability", response_model=schemas.DoctorOut)
def update_my_availability(
    body: schemas.UpdateDoctorAvailability,
    background_tasks: BackgroundTasks,
    db=DB,
    current_user=Depends(require_role(models.UserRoleEnum.DOCTOR)),
):
    doctor = find_one(db, users, users.c.id == current_user["id"])
    if not doctor:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Doctor not found")

    update_rows(db, users, {"is_available": body.is_available}, users.c.id == doctor["id"])
    write_audit_log(
        db,
        user_id=doctor["id"],
        action="DOCTOR_MARKED_AVAILABLE" if body.is_available else "DOCTOR_MARKED_UNAVAILABLE",
    )
    emit_queue_update(
        background_tasks,
        event_type="DOCTOR_AVAILABILITY_CHANGED",
        data={"doctor_id": doctor["id"], "is_available": body.is_available},
    )
    return doctors_with_availability(db, [{**doctor, "is_available": body.is_available}])[0]


@router.get("/queue", response_model=list[schemas.QueuePatient])
def get_doctor_queue(
    db=DB,
    current_user=Depends(require_role(models.UserRoleEnum.DOCTOR)),
):
    estimates = compute_queue_estimates(db, current_user["id"])
    return [
        map_queue_patient(
            db,
            e.patient,
            queue_number=idx + 1,
            estimated_wait_minutes=e.eta_minutes,
        )
        for idx, e in enumerate(estimates)
    ]


@router.get("/patient/{id}", response_model=schemas.PatientOut)
def get_patient_details(
    id: int,
    db=DB,
    current_user=Depends(require_role(models.UserRoleEnum.DOCTOR)),
):
    patient = find_one(db, patients, patients.c.id == id, patients.c.doctor_id == current_user["id"])
    if not patient:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Not found")
    return patient


@router.put("/complete/{id}", response_model=schemas.PatientOut)
def complete_patient(
    id: int,
    background_tasks: BackgroundTasks,
    db=DB,
    current_user=Depends(require_role(models.UserRoleEnum.DOCTOR)),
):
    patient = find_one(db, patients, patients.c.id == id, patients.c.doctor_id == current_user["id"])
    if not patient:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Not found")
    if patient.get("status") != models.StatusEnum.WAITING:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="Not waiting")

    complete_visit(db, patient)

    write_audit_log(
        db,
        user_id=current_user["id"],
        action="MARK_PATIENT_COMPLETED",
        patient_id=patient["id"],
    )
    emit_queue_update(
        background_tasks,
        event_type="STATUS_UPDATED",
        data=patient_payload(patient),
    )
    background_tasks.add_task(
        notify_status_updated_sms,
        patient.get("contact_number"),
        status="COMPLETED",
        doctor_name=current_user.get("name"),
    )
    estimates = compute_queue_estimates(db, current_user["id"])
    soon_items = [(e.patient["id"], e.patient.get("contact_number"), e.eta_minutes) for e in estimates]
    background_tasks.add_task(
        notify_now_serving_soon_sms,
        soon_items,
        doctor_name=current_user.get("name"),
    )
    return patient


@router.put("/start/{id}", response_model=schemas.PatientOut)
def start_serving_patient(
    id: int,
    background_tasks: BackgroundTasks,
    db=DB,
    current_user=Depends(require_role(models.UserRoleEnum.DOCTOR)),
):
    patient = find_one(db, patients, patients.c.id == id, patients.c.doctor_id == current_user["id"])
    if not patient:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Not found")
    if patient.get("status") != models.StatusEnum.WAITING:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="Not waiting")

    top = doctor_queue(db, current_user["id"])
    if top and top[0]["id"] != patient["id"]:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="Only the next patient in queue can be started")

    start_visit(db, patient)

    emit_queue_update(
        background_tasks,
        event_type="STATUS_UPDATED",
        data=patient_payload(patient),
    )
    background_tasks.add_task(
        notify_status_updated_sms,
        patient.get("contact_number"),
        status="STARTED",
        doctor_name=current_user.get("name"),
    )
    estimates = compute_queue_estimates(db, current_user["id"])
    soon_items = [(e.patient["id"], e.patient.get("contact_number"), e.eta_minutes) for e in estimates]
    background_tasks.add_task(
        notify_now_serving_soon_sms,
        soon_items,
        doctor_name=current_user.get("name"),
    )
    return patient


@router.get("/dashboard/stats", response_model=schemas.DashboardStats)
def doctor_dashboard_stats(
    db=DB,
    current_user=Depends(require_role(models.UserRoleEnum.DOCTOR)),
):
    mine = patients.c.doctor_id == current_user["id"]
    total_patients = count(db, patients, mine)
    waiting = count(db, patients, mine, patients.c.status == models.StatusEnum.WAITING)
    emergency = count(
        db,
        patients,
        mine,
        patients.c.status == models.StatusEnum.WAITING,
        patients.c.priority == models.PriorityEnum.EMERGENCY,
    )
    completed = count(db, patients, mine, patients.c.status == models.StatusEnum.COMPLETED)
    analytics = dashboard_analytics(db, doctor_id=current_user["id"])
    return schemas.DashboardStats(
        total_patients=total_patients,
        waiting=waiting,
        emergency=emergency,
        completed=completed,
        **analytics,
    )
