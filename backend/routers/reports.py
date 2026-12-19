"""
Reports: a summary for the Reports page and CSV downloads.

Admins and reception see every doctor (optionally one); a doctor only ever
sees their own patients. Dates are clinic-local and inclusive.
"""

from datetime import date, timedelta
from typing import Optional

from fastapi import APIRouter, Depends, HTTPException, Query, status
from fastapi.responses import Response

import models, schemas
from auth_utils import require_role
from database import DB, find_one, users
from services.hospital import write_audit_log
from services.reports import MAX_RANGE_DAYS, doctors_csv, load_visits, summarize, visits_csv
from services.schedule import CLINIC_TIMEZONE, clinic_today

router = APIRouter(prefix="/reports", tags=["reports"])

REPORT_ROLES = require_role(models.UserRoleEnum.ADMIN, models.UserRoleEnum.RECEPTIONIST, models.UserRoleEnum.DOCTOR)


def _scope(db, current_user: dict, start: Optional[date], end: Optional[date], doctor_id: Optional[int]):
    end = end or clinic_today()
    start = start or end - timedelta(days=6)
    if start > end:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="The start date must be on or before the end date")
    if (end - start).days + 1 > MAX_RANGE_DAYS:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="Reports can cover at most one year at a time")
    if current_user["role"] == models.UserRoleEnum.DOCTOR:
        if doctor_id not in (None, current_user["id"]):
            raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="You can only see reports for your own patients")
        doctor_id = current_user["id"]
    elif doctor_id is not None:
        doctor = find_one(db, users, users.c.id == doctor_id, users.c.role == models.UserRoleEnum.DOCTOR)
        if not doctor:
            raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Doctor not found")
    return start, end, doctor_id


def _download(content: str, filename: str) -> Response:
    return Response(
        content=content.encode("utf-8"),
        media_type="text/csv; charset=utf-8",
        headers={"Content-Disposition": f'attachment; filename="{filename}"', "Cache-Control": "no-store"},
    )


@router.get("/summary", response_model=schemas.ReportSummary)
def report_summary(
    start: Optional[date] = Query(default=None),
    end: Optional[date] = Query(default=None),
    doctor_id: Optional[int] = Query(default=None, gt=0),
    db=DB,
    current_user=Depends(REPORT_ROLES),
):
    start, end, doctor_id = _scope(db, current_user, start, end, doctor_id)
    data = summarize(load_visits(db, start, end, doctor_id), start, end)
    return {**data, "doctor_id": doctor_id, "timezone": CLINIC_TIMEZONE}


@router.get("/visits.csv")
def report_visits_csv(
    start: Optional[date] = Query(default=None),
    end: Optional[date] = Query(default=None),
    doctor_id: Optional[int] = Query(default=None, gt=0),
    db=DB,
    current_user=Depends(REPORT_ROLES),
):
    start, end, doctor_id = _scope(db, current_user, start, end, doctor_id)
    write_audit_log(db, user_id=current_user["id"], action=f"REPORT_EXPORTED:visits:{start}:{end}")
    return _download(visits_csv(load_visits(db, start, end, doctor_id)), f"visits_{start}_to_{end}.csv")


@router.get("/doctors.csv")
def report_doctors_csv(
    start: Optional[date] = Query(default=None),
    end: Optional[date] = Query(default=None),
    doctor_id: Optional[int] = Query(default=None, gt=0),
    db=DB,
    current_user=Depends(REPORT_ROLES),
):
    start, end, doctor_id = _scope(db, current_user, start, end, doctor_id)
    write_audit_log(db, user_id=current_user["id"], action=f"REPORT_EXPORTED:doctors:{start}:{end}")
    summary = summarize(load_visits(db, start, end, doctor_id), start, end)
    return _download(doctors_csv(summary), f"doctors_{start}_to_{end}.csv")
