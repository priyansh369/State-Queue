"""Doctor working hours and days off. Doctors edit their own; admins edit anyone's."""

from datetime import timedelta

from fastapi import APIRouter, BackgroundTasks, Depends, HTTPException, status
from sqlalchemy import delete, select
from sqlalchemy.exc import IntegrityError

import models, schemas
from auth_utils import require_role
from database import DB, doctor_hours, doctor_leave, find_one, insert_row, users, utcnow
from realtime import emit_queue_update
from services.hospital import write_audit_log
from services.schedule import (
    CLINIC_TIMEZONE,
    clinic_today,
    doctors_with_availability,
    load_schedules,
)

router = APIRouter(prefix="/schedule", tags=["schedule"])

_STAFF = (models.UserRoleEnum.DOCTOR, models.UserRoleEnum.RECEPTIONIST, models.UserRoleEnum.ADMIN)
MAX_LEAVE_AHEAD_DAYS = 365


def _doctor(db, doctor_id: int) -> dict:
    doctor = find_one(
        db,
        users,
        users.c.id == doctor_id,
        users.c.role == models.UserRoleEnum.DOCTOR,
        users.c.account_status == models.AccountStatusEnum.ACTIVE,
    )
    if not doctor:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Doctor not found")
    return doctor


def _check_can_edit(current_user: dict, doctor_id: int) -> None:
    role = current_user.get("role")
    if role == models.UserRoleEnum.ADMIN:
        return
    if role == models.UserRoleEnum.DOCTOR and current_user["id"] == doctor_id:
        return
    raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="You can only change your own schedule")


def _schedule_out(db, doctor: dict) -> schemas.ScheduleOut:
    schedule = load_schedules(db, [doctor["id"]])[doctor["id"]]
    leave_rows = db.execute(
        select(doctor_leave)
        .where(doctor_leave.c.doctor_id == doctor["id"], doctor_leave.c.day >= clinic_today())
        .order_by(doctor_leave.c.day)
    ).mappings()
    return schemas.ScheduleOut(
        doctor_id=doctor["id"],
        doctor_name=doctor["name"],
        timezone=CLINIC_TIMEZONE,
        hours=[
            schemas.WorkingHours(weekday=day, start=start, end=end)
            for day, (start, end) in sorted(schedule.hours.items())
        ],
        leave=[schemas.LeaveOut(id=r["id"], day=r["day"], reason=r["reason"]) for r in leave_rows],
        availability=doctors_with_availability(db, [doctor])[0],
    )


def _announce(background_tasks: BackgroundTasks, doctor_id: int) -> None:
    # Pickers and the waiting-room TV refresh on this event.
    emit_queue_update(background_tasks, event_type="DOCTOR_AVAILABILITY_CHANGED", data={"doctor_id": doctor_id})


@router.get("/{doctor_id}", response_model=schemas.ScheduleOut)
def get_schedule(doctor_id: int, db=DB, current_user=Depends(require_role(*_STAFF))):
    return _schedule_out(db, _doctor(db, doctor_id))


@router.put("/{doctor_id}", response_model=schemas.ScheduleOut)
def update_hours(
    doctor_id: int,
    body: schemas.ScheduleUpdate,
    background_tasks: BackgroundTasks,
    db=DB,
    current_user=Depends(require_role(models.UserRoleEnum.DOCTOR, models.UserRoleEnum.ADMIN)),
):
    _check_can_edit(current_user, doctor_id)
    doctor = _doctor(db, doctor_id)
    # Lock the doctor row so two saves at once can't interleave their delete + insert.
    db.execute(select(users.c.id).where(users.c.id == doctor_id).with_for_update())
    db.execute(delete(doctor_hours).where(doctor_hours.c.doctor_id == doctor_id))
    for item in body.hours:
        insert_row(
            db,
            doctor_hours,
            {"doctor_id": doctor_id, "weekday": item.weekday, "start_time": item.start, "end_time": item.end},
        )
    write_audit_log(db, user_id=current_user["id"], action=f"SCHEDULE_UPDATED:{doctor_id}")
    _announce(background_tasks, doctor_id)
    return _schedule_out(db, doctor)


@router.post("/{doctor_id}/leave", response_model=schemas.ScheduleOut)
def add_leave(
    doctor_id: int,
    body: schemas.LeaveCreate,
    background_tasks: BackgroundTasks,
    db=DB,
    current_user=Depends(require_role(models.UserRoleEnum.DOCTOR, models.UserRoleEnum.ADMIN)),
):
    _check_can_edit(current_user, doctor_id)
    doctor = _doctor(db, doctor_id)
    today = clinic_today()
    if body.day < today:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="Pick today or a future date")
    if body.day > today + timedelta(days=MAX_LEAVE_AHEAD_DAYS):
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="Days off can be added up to a year ahead")
    reason = " ".join((body.reason or "").split()) or None
    try:
        with db.begin_nested():
            insert_row(
                db,
                doctor_leave,
                {"doctor_id": doctor_id, "day": body.day, "reason": reason, "created_at": utcnow()},
            )
    except IntegrityError:
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail="That day is already marked as a day off")
    write_audit_log(db, user_id=current_user["id"], action=f"LEAVE_ADDED:{doctor_id}:{body.day.isoformat()}")
    _announce(background_tasks, doctor_id)
    return _schedule_out(db, doctor)


@router.delete("/{doctor_id}/leave/{leave_id}", response_model=schemas.ScheduleOut)
def remove_leave(
    doctor_id: int,
    leave_id: int,
    background_tasks: BackgroundTasks,
    db=DB,
    current_user=Depends(require_role(models.UserRoleEnum.DOCTOR, models.UserRoleEnum.ADMIN)),
):
    _check_can_edit(current_user, doctor_id)
    doctor = _doctor(db, doctor_id)
    result = db.execute(
        delete(doctor_leave).where(doctor_leave.c.id == leave_id, doctor_leave.c.doctor_id == doctor_id)
    )
    if not result.rowcount:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Day off not found")
    write_audit_log(db, user_id=current_user["id"], action=f"LEAVE_REMOVED:{doctor_id}")
    _announce(background_tasks, doctor_id)
    return _schedule_out(db, doctor)
