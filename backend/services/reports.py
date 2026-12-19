"""
Operational reports over a date range (clinic-local dates).

Only queue data: no diagnoses, notes or phone numbers. Wait time runs from
when the patient was at the clinic (checked in, or booked if they never
checked in) until the doctor started; consultation time from start to
completion.
"""

from __future__ import annotations

import csv
import io
from collections import Counter, defaultdict
from dataclasses import dataclass
from datetime import date, datetime, time, timedelta, timezone
from statistics import mean, median

from sqlalchemy import select

import models
from database import opd_tokens, patients, users
from services.schedule import CLINIC_TZ

MAX_RANGE_DAYS = 366


@dataclass
class Visit:
    id: int
    booked_at: datetime  # clinic-local
    token_number: int | None
    patient_name: str
    age: int
    gender: str
    doctor_id: int
    doctor_name: str
    priority: str
    source: str  # online | reception
    status: str
    arrived: bool
    wait_minutes: int | None
    consult_minutes: int | None


def utc_bounds(start: date, end: date) -> tuple[datetime, datetime]:
    """Naive-UTC [from, to) covering clinic-local days start..end inclusive."""
    lo = datetime.combine(start, time.min, tzinfo=CLINIC_TZ).astimezone(timezone.utc).replace(tzinfo=None)
    hi = datetime.combine(end + timedelta(days=1), time.min, tzinfo=CLINIC_TZ).astimezone(timezone.utc).replace(tzinfo=None)
    return lo, hi


def _local(value: datetime) -> datetime:
    return value.replace(tzinfo=timezone.utc).astimezone(CLINIC_TZ)


def _minutes(later: datetime | None, earlier: datetime | None) -> int | None:
    if not later or not earlier:
        return None
    return max(0, int(round((later - earlier).total_seconds() / 60)))


def load_visits(db, start: date, end: date, doctor_id: int | None = None) -> list[Visit]:
    lo, hi = utc_bounds(start, end)
    where = [patients.c.created_at >= lo, patients.c.created_at < hi]
    if doctor_id is not None:
        where.append(patients.c.doctor_id == doctor_id)
    # Each visit's latest token (a transfer replaces the first one).
    token = (
        select(opd_tokens.c.token_number)
        .where(opd_tokens.c.patient_id == patients.c.id)
        .order_by(opd_tokens.c.id.desc())
        .limit(1)
        .scalar_subquery()
    )
    rows = db.execute(
        select(patients, users.c.name.label("doctor_name"), token.label("token_number"))
        .join(users, users.c.id == patients.c.doctor_id)
        .where(*where)
        .order_by(patients.c.created_at, patients.c.id)
    ).mappings()

    visits = []
    for r in rows:
        at_clinic = r["arrived_at"] or r["created_at"]
        started = r["started_serving_at"]
        done = r["status"] == models.StatusEnum.COMPLETED
        visits.append(
            Visit(
                id=r["id"],
                booked_at=_local(r["created_at"]),
                token_number=r["token_number"],
                patient_name=r["name"],
                age=r["age"],
                gender=r["gender"],
                doctor_id=r["doctor_id"],
                doctor_name=r["doctor_name"],
                priority=r["priority"],
                source="online" if r["user_id"] else "reception",
                status=r["status"],
                arrived=bool(r["arrived_at"]) or not r["user_id"],
                wait_minutes=_minutes(started, at_clinic) if started else None,
                consult_minutes=_minutes(r["completed_at"], started) if done and started else None,
            )
        )
    return visits


def _avg(values: list[int]) -> float | None:
    return round(mean(values), 1) if values else None


def _med(values: list[int]) -> float | None:
    return round(float(median(values)), 1) if values else None


def _rate(part: int, whole: int) -> float | None:
    return round(100 * part / whole, 1) if whole else None


def summarize(visits: list[Visit], start: date, end: date) -> dict:
    completed = [v for v in visits if v.status == models.StatusEnum.COMPLETED]
    cancelled = [v for v in visits if v.status == models.StatusEnum.CANCELLED]
    waiting = [v for v in visits if v.status == models.StatusEnum.WAITING]
    waits = [v.wait_minutes for v in visits if v.wait_minutes is not None]
    consults = [v.consult_minutes for v in completed if v.consult_minutes is not None]
    online = [v for v in visits if v.source == "online"]

    per_day: dict[date, list[Visit]] = defaultdict(list)
    for v in visits:
        per_day[v.booked_at.date()].append(v)
    days = []
    day = start
    while day <= end:
        items = per_day.get(day, [])
        day_waits = [v.wait_minutes for v in items if v.wait_minutes is not None]
        days.append(
            {
                "date": day,
                "visits": len(items),
                "completed": sum(v.status == models.StatusEnum.COMPLETED for v in items),
                "cancelled": sum(v.status == models.StatusEnum.CANCELLED for v in items),
                "average_wait_minutes": _avg(day_waits),
            }
        )
        day += timedelta(days=1)

    hours = Counter(v.booked_at.hour for v in visits)

    per_doctor: dict[int, list[Visit]] = defaultdict(list)
    for v in visits:
        per_doctor[v.doctor_id].append(v)
    doctors = []
    for doctor_id, items in per_doctor.items():
        done = [v for v in items if v.status == models.StatusEnum.COMPLETED]
        doctors.append(
            {
                "doctor_id": doctor_id,
                "doctor_name": items[0].doctor_name,
                "visits": len(items),
                "completed": len(done),
                "cancelled": sum(v.status == models.StatusEnum.CANCELLED for v in items),
                "emergencies": sum(v.priority == models.PriorityEnum.EMERGENCY for v in items),
                "average_wait_minutes": _avg([v.wait_minutes for v in items if v.wait_minutes is not None]),
                "average_consult_minutes": _avg([v.consult_minutes for v in done if v.consult_minutes is not None]),
            }
        )
    doctors.sort(key=lambda d: (-d["visits"], d["doctor_name"]))

    return {
        "start": start,
        "end": end,
        "totals": {
            "visits": len(visits),
            "completed": len(completed),
            "cancelled": len(cancelled),
            "still_waiting": len(waiting),
            "emergencies": sum(v.priority == models.PriorityEnum.EMERGENCY for v in visits),
            "online_bookings": len(online),
            "walk_ins": len(visits) - len(online),
            "average_wait_minutes": _avg(waits),
            "median_wait_minutes": _med(waits),
            "average_consult_minutes": _avg(consults),
            "completion_rate": _rate(len(completed), len(visits)),
            "check_in_rate": _rate(sum(v.arrived for v in online), len(online)),
        },
        "days": days,
        "hours": [{"hour": h, "visits": hours.get(h, 0)} for h in range(24)],
        "doctors": doctors,
    }


# --------------------------------------------------------------------------- CSV
_FORMULA_START = ("=", "+", "-", "@", "\t", "\r")


def _cell(value) -> str:
    """Text a spreadsheet won't run as a formula (CSV injection)."""
    if value is None:
        return ""
    text = str(value)
    if text.startswith(_FORMULA_START):
        return "'" + text
    return text


def _csv(header: list[str], rows: list[list]) -> str:
    out = io.StringIO()
    writer = csv.writer(out, lineterminator="\r\n")
    writer.writerow(header)
    for row in rows:
        writer.writerow([_cell(v) for v in row])
    # Byte-order mark so Excel opens UTF-8 names (e.g. Hindi) correctly.
    return "\ufeff" + out.getvalue()


def visits_csv(visits: list[Visit]) -> str:
    header = ["Date", "Time", "Token", "Patient", "Age", "Gender", "Doctor", "Priority",
              "Booked via", "Status", "Checked in", "Wait (min)", "Consultation (min)"]
    rows = [
        [v.booked_at.strftime("%Y-%m-%d"), v.booked_at.strftime("%H:%M"), v.token_number, v.patient_name,
         v.age, v.gender, v.doctor_name, v.priority, v.source, v.status, "yes" if v.arrived else "no",
         v.wait_minutes, v.consult_minutes]
        for v in visits
    ]
    return _csv(header, rows)


def doctors_csv(summary: dict) -> str:
    header = ["Doctor", "Visits", "Completed", "Cancelled", "Emergencies", "Average wait (min)", "Average consultation (min)"]
    rows = [
        [d["doctor_name"], d["visits"], d["completed"], d["cancelled"], d["emergencies"],
         d["average_wait_minutes"], d["average_consult_minutes"]]
        for d in summary["doctors"]
    ]
    return _csv(header, rows)
