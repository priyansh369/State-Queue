"""
QR check-in at the clinic entrance.

Reception prints a poster whose QR code opens /check-in/<code> in the app.
A patient who scans it with their phone (signed in) is marked as arrived for
every booking they still have waiting. The code is derived from the server
secret and the clinic's date, so it changes every day and a photo of the
poster can't be used to check in from home on another day.

Check-in does not change queue order; it tells the doctor and reception who
is actually in the building. Walk-ins registered at reception count as
arrived from the start, and reception can mark anyone as arrived by hand.
"""

import base64
import hashlib
import hmac

from fastapi import APIRouter, BackgroundTasks, Depends, HTTPException, status

import models, schemas
from auth_utils import SECRET_KEY, require_role
from database import DB, find_all, find_one, patients, update_rows, users, utcnow
from ml_engine import doctor_queue
from realtime import emit_queue_update
from services.hospital import write_audit_log
from services.schedule import clinic_today
from services.visits import find_active_token
from ws_payloads import patient_payload

router = APIRouter(prefix="/check-in", tags=["check-in"])

CODE_LENGTH = 10


def daily_code(day) -> str:
    digest = hmac.new(SECRET_KEY.encode("utf-8"), f"clinic-check-in:{day.isoformat()}".encode(), hashlib.sha256).digest()
    return base64.b32encode(digest).decode("ascii")[:CODE_LENGTH]


def _valid_code(code: str) -> bool:
    return hmac.compare_digest(code.strip().upper().encode(), daily_code(clinic_today()).encode())


def _notify(background_tasks: BackgroundTasks, patient: dict) -> None:
    emit_queue_update(background_tasks, event_type="PATIENT_CHECKED_IN", data=patient_payload(patient))


@router.get("/poster", response_model=schemas.CheckInPoster)
def check_in_poster(
    current_user=Depends(require_role(models.UserRoleEnum.RECEPTIONIST, models.UserRoleEnum.ADMIN)),
):
    today = clinic_today()
    code = daily_code(today)
    return schemas.CheckInPoster(
        code=code,
        path=f"/check-in/{code}",
        valid_on=today,
        valid_label=f"{today.strftime('%A')}, {today.day} {today.strftime('%B %Y')}",
    )


@router.post("/{code}", response_model=schemas.CheckInResult)
def check_in(
    code: str,
    background_tasks: BackgroundTasks,
    db=DB,
    current_user=Depends(require_role(models.UserRoleEnum.PATIENT)),
):
    if not _valid_code(code):
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="This check-in code isn't valid today. Scan the QR poster at the clinic entrance.",
        )
    waiting = find_all(
        db,
        patients,
        patients.c.user_id == current_user["id"],
        patients.c.status == models.StatusEnum.WAITING,
        order_by=[patients.c.created_at, patients.c.id],
    )
    if not waiting:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="You don't have a booking waiting. Book an appointment first, or ask at reception.",
        )

    now = utcnow()
    newly = [v for v in waiting if not v.get("arrived_at")]
    for visit in newly:
        update_rows(db, patients, {"arrived_at": now}, patients.c.id == visit["id"], patients.c.arrived_at.is_(None))
        visit["arrived_at"] = now
        write_audit_log(db, user_id=current_user["id"], action="PATIENT_CHECKED_IN", patient_id=visit["id"])
        _notify(background_tasks, visit)

    result = []
    for visit in waiting:
        doctor = find_one(db, users, users.c.id == visit["doctor_id"])
        queue_ids = [p["id"] for p in doctor_queue(db, visit["doctor_id"])]
        token = find_active_token(db, visit["id"])
        result.append(
            schemas.CheckedInVisit(
                id=visit["id"],
                doctor_name=doctor["name"] if doctor else "your doctor",
                token_number=token["token_number"] if token else None,
                people_ahead=queue_ids.index(visit["id"]) if visit["id"] in queue_ids else 0,
            )
        )
    return schemas.CheckInResult(already_checked_in=not newly, visits=result)


@router.put("/visit/{visit_id}", response_model=schemas.PatientOut)
def mark_arrived(
    visit_id: int,
    background_tasks: BackgroundTasks,
    db=DB,
    current_user=Depends(require_role(models.UserRoleEnum.RECEPTIONIST, models.UserRoleEnum.ADMIN)),
):
    """Reception marks a patient as arrived by hand (no phone, or the scan didn't work)."""
    visit = find_one(db, patients, patients.c.id == visit_id)
    if not visit:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Patient not found")
    if visit["status"] != models.StatusEnum.WAITING:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="This patient isn't waiting any more")
    if not visit.get("arrived_at"):
        now = utcnow()
        update_rows(db, patients, {"arrived_at": now}, patients.c.id == visit["id"])
        visit["arrived_at"] = now
        write_audit_log(db, user_id=current_user["id"], action="PATIENT_MARKED_ARRIVED", patient_id=visit["id"])
        _notify(background_tasks, visit)
    return visit
