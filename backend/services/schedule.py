"""
Doctor working hours and days off.

All schedule times are clinic-local (HOSPITAL_TIMEZONE, India by default);
the rest of the database stores naive UTC. A doctor with no working hours
saved has no schedule and is bookable whenever their "available" switch is on,
which is how every doctor worked before schedules existed.
"""

from __future__ import annotations

import os
from dataclasses import dataclass, field
from datetime import date, datetime, time, timedelta
from zoneinfo import ZoneInfo

from fastapi import HTTPException, status
from sqlalchemy import select

from database import doctor_hours, doctor_leave

CLINIC_TIMEZONE = os.getenv("HOSPITAL_TIMEZONE", "Asia/Kolkata")
CLINIC_TZ = ZoneInfo(CLINIC_TIMEZONE)
WEEKDAY_NAMES = ("Monday", "Tuesday", "Wednesday", "Thursday", "Friday", "Saturday", "Sunday")
LOOKAHEAD_DAYS = 60


def clinic_now() -> datetime:
    return datetime.now(CLINIC_TZ)


def clinic_today() -> date:
    return clinic_now().date()


@dataclass
class Schedule:
    hours: dict[int, tuple[time, time]] = field(default_factory=dict)  # weekday -> (start, end)
    leave: dict[date, str | None] = field(default_factory=dict)  # upcoming days off -> reason


@dataclass
class Availability:
    bookable: bool
    state: str  # open | opens_later | paused | day_off | on_leave | after_hours
    label: str  # short, for a doctor picker
    message: str = ""  # full sentence, for an error or a closed screen
    closes_at: datetime | None = None
    next_open: datetime | None = None
    has_schedule: bool = False


def load_schedules(db, doctor_ids) -> dict[int, Schedule]:
    ids = list({int(i) for i in doctor_ids})
    out = {i: Schedule() for i in ids}
    if not ids:
        return out
    for row in db.execute(select(doctor_hours).where(doctor_hours.c.doctor_id.in_(ids))).mappings():
        out[row["doctor_id"]].hours[row["weekday"]] = (row["start_time"], row["end_time"])
    today = clinic_today()
    for row in db.execute(
        select(doctor_leave).where(
            doctor_leave.c.doctor_id.in_(ids),
            doctor_leave.c.day >= today,
            doctor_leave.c.day <= today + timedelta(days=LOOKAHEAD_DAYS),
        )
    ).mappings():
        out[row["doctor_id"]].leave[row["day"]] = row["reason"]
    return out


def fmt_time(value: time | datetime) -> str:
    return f"{value.hour % 12 or 12}:{value.minute:02d} {'AM' if value.hour < 12 else 'PM'}"


def describe_when(moment: datetime, now: datetime) -> str:
    """'9:00 AM' today, 'tomorrow 9:00 AM', 'Monday 9:00 AM' or 'Mon 29 Dec, 9:00 AM'."""
    days = (moment.date() - now.date()).days
    if days == 0:
        return f"today {fmt_time(moment)}"
    if days == 1:
        return f"tomorrow {fmt_time(moment)}"
    if days < 7:
        return f"{WEEKDAY_NAMES[moment.weekday()]} {fmt_time(moment)}"
    return f"{moment.strftime('%a')} {moment.day} {moment.strftime('%b')}, {fmt_time(moment)}"


def _at(day: date, clock: time) -> datetime:
    return datetime.combine(day, clock, CLINIC_TZ)


def next_opening(schedule: Schedule, now: datetime) -> datetime | None:
    """Start of the next working session that hasn't ended yet."""
    for offset in range(LOOKAHEAD_DAYS + 1):
        day = now.date() + timedelta(days=offset)
        hours = schedule.hours.get(day.weekday())
        if not hours or day in schedule.leave:
            continue
        start, end = hours
        if offset == 0 and now >= _at(day, end):
            continue
        return _at(day, start)
    return None


def availability(doctor: dict, schedule: Schedule | None, now: datetime | None = None) -> Availability:
    now = now or clinic_now()
    name = doctor.get("name") or "This doctor"
    paused = not doctor.get("is_available", True)

    if not schedule or not schedule.hours:
        if paused:
            return Availability(False, "paused", "Not taking patients now", f"{name} isn't taking new patients right now.")
        return Availability(True, "open", "Open")

    following = next_opening(schedule, now)
    then = f" Next available {describe_when(following, now)}." if following else ""
    then_short = f" · opens {describe_when(following, now)}" if following else ""
    today = now.date()
    hours = schedule.hours.get(today.weekday())

    if today in schedule.leave:
        return Availability(
            False, "on_leave", f"On leave today{then_short}", f"{name} is on leave today.{then}",
            next_open=following, has_schedule=True,
        )
    if not hours:
        return Availability(
            False, "day_off", f"Not working today{then_short}", f"{name} doesn't see patients on {WEEKDAY_NAMES[today.weekday()]}s.{then}",
            next_open=following, has_schedule=True,
        )
    start, end = hours
    closes_at = _at(today, end)
    if now >= closes_at:
        return Availability(
            False, "after_hours", f"Closed for today{then_short}", f"{name}'s hours today ended at {fmt_time(end)}.{then}",
            next_open=following, has_schedule=True,
        )
    if paused:
        return Availability(
            False, "paused", "Paused for now",
            f"{name} has paused new bookings for now. Please try again shortly or choose another doctor.",
            closes_at=closes_at, has_schedule=True,
        )
    if now < _at(today, start):
        return Availability(
            True, "opens_later", f"Opens {fmt_time(start)} · until {fmt_time(end)}", closes_at=closes_at,
            next_open=_at(today, start), has_schedule=True,
        )
    return Availability(True, "open", f"Open · until {fmt_time(end)}", closes_at=closes_at, has_schedule=True)


def doctor_availability(db, doctor: dict) -> Availability:
    return availability(doctor, load_schedules(db, [doctor["id"]])[doctor["id"]])


def assert_bookable(db, doctor: dict) -> Availability:
    """Raise a 400 explaining why the doctor can't take a booking right now."""
    result = doctor_availability(db, doctor)
    if not result.bookable:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=result.message)
    return result


def doctors_with_availability(db, doctors: list[dict], *, with_queue: bool = False) -> list[dict]:
    """Doctor rows plus whether they can take a booking now, for pickers and lists."""
    from ml_engine import compute_queue_estimates, estimate_next_service_minutes

    schedules = load_schedules(db, [d["id"] for d in doctors])
    now = clinic_now()
    out = []
    for doctor in doctors:
        info = availability(doctor, schedules[doctor["id"]], now)
        row = {
            "id": doctor["id"],
            "name": doctor["name"],
            "is_available": bool(doctor.get("is_available", True)),
            "bookable": info.bookable,
            "availability_state": info.state,
            "availability_label": info.label,
            "availability_message": info.message,
            "has_schedule": info.has_schedule,
            "closes_at": fmt_time(info.closes_at) if info.closes_at else None,
            "queue_wait_minutes": None,
            "runs_past_closing": False,
        }
        if with_queue and info.bookable:
            estimates = compute_queue_estimates(db, doctor["id"])
            wait = (estimates[-1].eta_minutes + estimate_next_service_minutes(db, doctor["id"])) if estimates else 0
            row["queue_wait_minutes"] = int(round(wait))
            if info.closes_at:
                start = max(now, info.next_open or now)
                row["runs_past_closing"] = start + timedelta(minutes=wait) > info.closes_at
        out.append(row)
    return out
