"""
Visit notes and visit history.

Each booking is its own patients row (a visit). The doctor who saw a visit can
write one note for it: diagnosis, prescription, advice and a follow-up date,
which the patient can read, plus private notes only that doctor sees.

When a doctor opens a visit they also see the same person's earlier visits
(with any doctor). The same person means the same patient account, or, for
walk-ins registered at reception, the same phone number and name.
Reception and admins do not see clinical notes.
"""

from datetime import datetime, time, timezone

from fastapi import APIRouter, Depends, HTTPException, status
from sqlalchemy import and_, func, or_, select

import models, schemas
from auth_utils import require_role
from database import DB, find_all, find_one, insert_row, patients, update_rows, users, utcnow, visit_notes
from services.hospital import write_audit_log
from services.schedule import CLINIC_TZ, clinic_today

router = APIRouter(prefix="/visits", tags=["visits"])

HISTORY_LIMIT = 50


def _same_person(visit: dict):
    """SQL condition matching every visit of the person this visit belongs to."""
    by_details = and_(
        patients.c.contact_number == visit["contact_number"],
        func.lower(patients.c.name) == visit["name"].strip().lower(),
    )
    if visit.get("user_id"):
        return or_(patients.c.user_id == visit["user_id"], by_details)
    return by_details


def _note_out(note: dict | None, *, viewer_id: int, doctor_names: dict[int, str]) -> schemas.VisitNoteOut | None:
    if not note:
        return None
    return schemas.VisitNoteOut(
        diagnosis=note.get("diagnosis"),
        prescription=note.get("prescription"),
        advice=note.get("advice"),
        follow_up_date=note.get("follow_up_date"),
        private_notes=note.get("private_notes") if note["doctor_id"] == viewer_id else None,
        written_by=doctor_names.get(note["doctor_id"]),
        updated_at=note.get("updated_at"),
    )


def _summaries(db, visits: list[dict], *, viewer_id: int, editor_id: int | None = None) -> list[schemas.VisitSummary]:
    """Turn patients rows into VisitSummary, loading notes and doctor names in two queries."""
    if not visits:
        return []
    ids = [v["id"] for v in visits]
    notes = {n["patient_id"]: n for n in find_all(db, visit_notes, visit_notes.c.patient_id.in_(ids))}
    doctor_ids = {v["doctor_id"] for v in visits} | {n["doctor_id"] for n in notes.values()}
    doctor_names = {
        row.id: row.name for row in db.execute(select(users.c.id, users.c.name).where(users.c.id.in_(doctor_ids)))
    }
    return [
        schemas.VisitSummary(
            id=v["id"],
            visit_date=v["created_at"],
            status=v["status"],
            doctor_id=v["doctor_id"],
            doctor_name=doctor_names.get(v["doctor_id"], "Unknown doctor"),
            patient_name=v["name"],
            age=v.get("age"),
            gender=v.get("gender"),
            symptoms=v.get("symptoms") or "",
            priority=v.get("priority") or "normal",
            completed_at=v.get("completed_at"),
            note=_note_out(notes.get(v["id"]), viewer_id=viewer_id, doctor_names=doctor_names),
            can_edit_note=(
                editor_id is not None
                and v["doctor_id"] == editor_id
                and v["status"] != models.StatusEnum.CANCELLED
            ),
        )
        for v in visits
    ]


def _own_visit(db, visit_id: int, doctor_id: int) -> dict:
    visit = find_one(db, patients, patients.c.id == visit_id, patients.c.doctor_id == doctor_id)
    if not visit:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Visit not found")
    return visit


@router.get("/mine", response_model=list[schemas.VisitSummary])
def my_visits(db=DB, current_user=Depends(require_role(models.UserRoleEnum.PATIENT))):
    """A patient's own visits, newest first, with what the doctor shared."""
    visits = find_all(
        db,
        patients,
        patients.c.user_id == current_user["id"],
        order_by=[patients.c.created_at.desc(), patients.c.id.desc()],
        limit=HISTORY_LIMIT,
    )
    return _summaries(db, visits, viewer_id=current_user["id"])


@router.get("/today", response_model=list[schemas.VisitSummary])
def seen_today(db=DB, current_user=Depends(require_role(models.UserRoleEnum.DOCTOR))):
    """Visits this doctor completed today (clinic time), newest first, so notes can be written after."""
    midnight_local = datetime.combine(clinic_today(), time.min, tzinfo=CLINIC_TZ)
    since = midnight_local.astimezone(timezone.utc).replace(tzinfo=None)
    visits = find_all(
        db,
        patients,
        patients.c.doctor_id == current_user["id"],
        patients.c.status == models.StatusEnum.COMPLETED,
        patients.c.completed_at >= since,
        order_by=[patients.c.completed_at.desc(), patients.c.id.desc()],
        limit=100,
    )
    return _summaries(db, visits, viewer_id=current_user["id"], editor_id=current_user["id"])


@router.get("/{visit_id}", response_model=schemas.VisitDetail)
def visit_detail(visit_id: int, db=DB, current_user=Depends(require_role(models.UserRoleEnum.DOCTOR))):
    """One of this doctor's visits plus the same person's earlier visits."""
    visit = _own_visit(db, visit_id, current_user["id"])
    others = find_all(
        db,
        patients,
        _same_person(visit),
        patients.c.id != visit["id"],
        patients.c.status != models.StatusEnum.CANCELLED,
        patients.c.created_at <= visit["created_at"],
        order_by=[patients.c.created_at.desc(), patients.c.id.desc()],
        limit=HISTORY_LIMIT,
    )
    current, *history = _summaries(db, [visit, *others], viewer_id=current_user["id"], editor_id=current_user["id"])
    return schemas.VisitDetail(visit=current, history=history)


@router.put("/{visit_id}/note", response_model=schemas.VisitSummary)
def save_note(
    visit_id: int,
    body: schemas.VisitNoteIn,
    db=DB,
    current_user=Depends(require_role(models.UserRoleEnum.DOCTOR)),
):
    visit = _own_visit(db, visit_id, current_user["id"])
    if visit["status"] == models.StatusEnum.CANCELLED:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="This visit was cancelled")

    values = body.model_dump()
    now = utcnow()
    existing = find_one(db, visit_notes, visit_notes.c.patient_id == visit["id"])
    if existing:
        update_rows(db, visit_notes, {**values, "doctor_id": current_user["id"], "updated_at": now}, visit_notes.c.id == existing["id"])
    else:
        insert_row(
            db,
            visit_notes,
            {**values, "patient_id": visit["id"], "doctor_id": current_user["id"], "created_at": now, "updated_at": now},
        )
    write_audit_log(db, user_id=current_user["id"], action="VISIT_NOTE_SAVED", patient_id=visit["id"])
    return _summaries(db, [visit], viewer_id=current_user["id"], editor_id=current_user["id"])[0]
