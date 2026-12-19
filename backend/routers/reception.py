from datetime import timedelta

from fastapi import APIRouter, BackgroundTasks, Depends, HTTPException, status
from sqlalchemy import func

import models, schemas
from auth_utils import (
    RESET_CODE_TTL_MINUTES,
    generate_reset_code,
    hash_reset_code,
    require_role,
)
from database import DB, audit_logs, count, find_all, find_one, patients, update_rows, users, utcnow
from ml_engine import compute_patient_eta_minutes, compute_queue_estimates
from realtime import emit_queue_update
from sms_notifications import notify_new_appointment_sms
from services.hospital import (
    create_appointment_for_patient,
    create_patient_with_queue,
    dashboard_analytics,
    map_queue_patient,
    write_audit_log,
)
from services.opd import create_opd_token
from services.visits import cancel_visit, transfer_visit
from ws_payloads import patient_payload

router = APIRouter(prefix="/reception", tags=["reception"])


@router.post("/register-patient", response_model=schemas.PatientOut)
def register_patient(
    patient_in: schemas.ReceptionRegisterPatient,
    background_tasks: BackgroundTasks,
    db=DB,
    current_user=Depends(require_role(models.UserRoleEnum.RECEPTIONIST, models.UserRoleEnum.ADMIN)),
):
    doctor = find_one(db, users, users.c.id == patient_in.doctor_id, users.c.role == models.UserRoleEnum.DOCTOR, users.c.account_status == models.AccountStatusEnum.ACTIVE)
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


@router.get("/queue", response_model=list[schemas.QueuePatient])
def get_full_queue(
    db=DB,
    current_user=Depends(require_role(models.UserRoleEnum.RECEPTIONIST, models.UserRoleEnum.ADMIN)),
    doctor_id: int | None = None,
):
    if doctor_id is not None:
        estimates = compute_queue_estimates(db, doctor_id)
        return [
            map_queue_patient(
                db,
                e.patient,
                queue_number=idx + 1,
                estimated_wait_minutes=e.eta_minutes,
            )
            for idx, e in enumerate(estimates)
        ]

    waiting_patients = sorted(
        find_all(db, patients, patients.c.status == models.StatusEnum.WAITING),
        key=lambda p: (
            0 if p.get("priority") == models.PriorityEnum.EMERGENCY else 1,
            p.get("created_at"),
        ),
    )
    token_by_id: dict[int, int] = {}
    computed_doctors: set[int] = set()
    for p in waiting_patients:
        doctor = p.get("doctor_id")
        if doctor is None or doctor in computed_doctors:
            continue
        computed_doctors.add(doctor)
        for idx, e in enumerate(compute_queue_estimates(db, doctor)):
            token_by_id[e.patient["id"]] = idx + 1

    return [
        map_queue_patient(
            db,
            p,
            queue_number=token_by_id.get(p["id"], p.get("queue_number", 0)),
            estimated_wait_minutes=compute_patient_eta_minutes(db, p),
        )
        for p in waiting_patients
    ]


@router.put("/update-priority/{id}", response_model=schemas.PatientOut)
def update_priority(
    id: int,
    body: schemas.UpdatePriority,
    background_tasks: BackgroundTasks,
    db=DB,
    current_user=Depends(require_role(models.UserRoleEnum.RECEPTIONIST, models.UserRoleEnum.ADMIN)),
):
    if body.priority not in [models.PriorityEnum.NORMAL, models.PriorityEnum.EMERGENCY]:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="Invalid priority")
    patient = find_one(db, patients, patients.c.id == id)
    if not patient:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Not found")
    update_rows(db, patients, {"priority": body.priority}, patients.c.id == id)
    patient["priority"] = body.priority
    write_audit_log(
        db,
        user_id=current_user["id"],
        action=f"CHANGE_PRIORITY_TO_{body.priority.upper()}",
        patient_id=patient["id"],
    )
    emit_queue_update(
        background_tasks,
        event_type="PRIORITY_CHANGED",
        data=patient_payload(patient),
    )
    return patient


@router.put("/transfer/{id}", response_model=schemas.PatientOut)
def transfer_patient(
    id: int,
    body: schemas.TransferPatient,
    background_tasks: BackgroundTasks,
    db=DB,
    current_user=Depends(require_role(models.UserRoleEnum.RECEPTIONIST, models.UserRoleEnum.ADMIN)),
):
    patient = find_one(db, patients, patients.c.id == id)
    if not patient:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Not found")
    if patient.get("status") != models.StatusEnum.WAITING:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="Only waiting patients can be transferred")
    if patient.get("doctor_id") == body.doctor_id:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="Patient is already assigned to this doctor")

    target_doctor = find_one(db, users, users.c.id == body.doctor_id, users.c.role == models.UserRoleEnum.DOCTOR, users.c.account_status == models.AccountStatusEnum.ACTIVE)
    if not target_doctor:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Target doctor not found")
    if not target_doctor.get("is_available", True):
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="Target doctor is currently unavailable")

    if patient.get("started_serving_at"):
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Patient is already with the doctor and can't be transferred",
        )

    previous_doctor_id = patient["doctor_id"]
    transfer_visit(db, patient, doctor_id=body.doctor_id)

    write_audit_log(
        db,
        user_id=current_user["id"],
        action=f"TRANSFER_PATIENT_TO_DOCTOR_{body.doctor_id}",
        patient_id=patient["id"],
    )
    emit_queue_update(
        background_tasks,
        event_type="PATIENT_TRANSFERRED",
        data={**patient_payload(patient), "previous_doctor_id": previous_doctor_id},
    )
    return patient


@router.delete("/cancel/{id}")
def cancel_patient(
    id: int,
    background_tasks: BackgroundTasks,
    db=DB,
    current_user=Depends(require_role(models.UserRoleEnum.RECEPTIONIST, models.UserRoleEnum.ADMIN)),
):
    patient = find_one(db, patients, patients.c.id == id)
    if not patient:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Not found")
    if patient.get("status") != models.StatusEnum.WAITING:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="Only waiting patients can be cancelled")

    cancel_visit(db, patient)

    write_audit_log(
        db,
        user_id=current_user["id"],
        action="CANCEL_APPOINTMENT",
        patient_id=patient["id"],
    )
    emit_queue_update(
        background_tasks,
        event_type="APPOINTMENT_CANCELLED",
        data=patient_payload(patient),
    )
    return {"detail": "Cancelled"}


@router.get("/doctors", response_model=list[schemas.DoctorOut])
def list_doctors(
    db=DB,
    current_user=Depends(require_role(models.UserRoleEnum.RECEPTIONIST, models.UserRoleEnum.ADMIN)),
    include_unavailable: bool = True,
):
    where = [users.c.role == models.UserRoleEnum.DOCTOR, users.c.account_status == models.AccountStatusEnum.ACTIVE]
    if not include_unavailable:
        where.append(users.c.is_available.is_(True))
    return find_all(db, users, *where, order_by=users.c.name)


@router.get("/dashboard/stats", response_model=schemas.DashboardStats)
def reception_dashboard_stats(
    db=DB,
    current_user=Depends(require_role(models.UserRoleEnum.RECEPTIONIST, models.UserRoleEnum.ADMIN)),
):
    total_patients = count(db, patients)
    waiting = count(db, patients, patients.c.status == models.StatusEnum.WAITING)
    emergency = count(
        db,
        patients,
        patients.c.status == models.StatusEnum.WAITING,
        patients.c.priority == models.PriorityEnum.EMERGENCY,
    )
    completed = count(db, patients, patients.c.status == models.StatusEnum.COMPLETED)
    analytics = dashboard_analytics(db)
    return schemas.DashboardStats(
        total_patients=total_patients,
        waiting=waiting,
        emergency=emergency,
        completed=completed,
        **analytics,
    )


@router.get("/audit-logs", response_model=list[schemas.AuditLogOut])
def list_audit_logs(
    db=DB,
    current_user=Depends(require_role(models.UserRoleEnum.RECEPTIONIST, models.UserRoleEnum.ADMIN)),
    limit: int = 100,
):
    safe_limit = max(1, min(limit, 200))
    return find_all(
        db, audit_logs, order_by=[audit_logs.c.timestamp.desc(), audit_logs.c.id.desc()], limit=safe_limit
    )


@router.post("/password-reset-code", response_model=schemas.ResetCodeOut)
def issue_password_reset_code(
    body: schemas.ResetCodeRequest,
    db=DB,
    current_user=Depends(require_role(models.UserRoleEnum.RECEPTIONIST, models.UserRoleEnum.ADMIN)),
):
    """
    Issue a one-time password reset code for a user. Reception should check the
    person's identity before reading the code to them. Any earlier code for the
    same user stops working.
    """
    user = find_one(db, users, func.lower(users.c.email) == body.email.lower())
    if not user:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="No account with that email")
    if user["id"] == current_user["id"]:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Use Change password for your own account",
        )
    if (
        user.get("role") == models.UserRoleEnum.ADMIN
        and current_user.get("role") != models.UserRoleEnum.ADMIN
    ):
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="Only an admin can reset an admin account")

    code = generate_reset_code()
    expires_at = utcnow() + timedelta(minutes=RESET_CODE_TTL_MINUTES)
    update_rows(
        db,
        users,
        {
            "reset_code_hash": hash_reset_code(code),
            "reset_expires_at": expires_at,
            "reset_attempts": 0,
            "reset_issued_by": current_user["id"],
        },
        users.c.id == user["id"],
    )
    write_audit_log(
        db,
        user_id=current_user["id"],
        action=f"ISSUE_PASSWORD_RESET_CODE_FOR_USER_{user['id']}",
    )
    return schemas.ResetCodeOut(
        email=user["email"],
        name=user.get("name", ""),
        code=code,
        expires_at=expires_at,
    )
