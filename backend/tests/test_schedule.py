from datetime import datetime, time, timedelta

from conftest import error_message
from services.schedule import CLINIC_TZ, Schedule, availability, clinic_today

DOCTOR = {"name": "Dr Kavya Iyer", "is_available": True}
WEEKDAYS_9_TO_5 = Schedule(hours={d: (time(9), time(17)) for d in range(5)})
MONDAY = datetime(2026, 12, 14, tzinfo=CLINIC_TZ)  # a Monday


def at(day_offset: int, hour: int, minute: int = 0) -> datetime:
    return (MONDAY + timedelta(days=day_offset)).replace(hour=hour, minute=minute)


def test_no_hours_means_always_open():
    assert availability(DOCTOR, Schedule(), at(0, 3)).bookable


def test_paused_without_hours():
    a = availability({**DOCTOR, "is_available": False}, Schedule(), at(0, 10))
    assert not a.bookable and a.state == "paused"


def test_open_during_hours():
    a = availability(DOCTOR, WEEKDAYS_9_TO_5, at(0, 10))
    assert a.bookable and a.state == "open" and a.label == "Open · until 5:00 PM"


def test_bookings_open_from_start_of_day():
    a = availability(DOCTOR, WEEKDAYS_9_TO_5, at(0, 7))
    assert a.bookable and a.state == "opens_later"


def test_after_hours_points_to_tomorrow():
    a = availability(DOCTOR, WEEKDAYS_9_TO_5, at(0, 17, 30))
    assert not a.bookable and a.state == "after_hours" and "tomorrow 9:00 AM" in a.label


def test_weekend_is_a_day_off_and_points_to_monday():
    a = availability(DOCTOR, WEEKDAYS_9_TO_5, at(5, 10))
    assert not a.bookable and a.state == "day_off" and "Mon" in a.label


def test_leave_beats_working_hours():
    schedule = Schedule(hours=WEEKDAYS_9_TO_5.hours, leave={at(1, 0).date(): "Conference"})
    a = availability(DOCTOR, schedule, at(1, 10))
    assert not a.bookable and a.state == "on_leave"


def test_pause_switch_overrides_hours():
    a = availability({**DOCTOR, "is_available": False}, WEEKDAYS_9_TO_5, at(0, 10))
    assert not a.bookable and a.state == "paused"


def _all_day(client, doc, admin=None):
    who = admin or doc
    hours = [{"weekday": d, "start": "00:00", "end": "23:59"} for d in range(7)]
    return client.put(f"/schedule/{doc.id}", headers=who.headers, json={"hours": hours})


def test_doctor_sets_own_hours_only(make, client):
    doc, other = make.account("doctor"), make.account("doctor")
    rec = make.account("receptionist")
    assert _all_day(client, doc).status_code == 200
    r = client.put(f"/schedule/{doc.id}", headers=other.headers, json={"hours": []})
    assert r.status_code == 403
    assert client.put(f"/schedule/{doc.id}", headers=rec.headers, json={"hours": []}).status_code == 403
    assert client.get(f"/schedule/{doc.id}", headers=rec.headers).status_code == 200


def test_admin_edits_any_doctor(make, client):
    doc, admin = make.account("doctor"), make.account("admin")
    assert _all_day(client, doc, admin).status_code == 200


def test_invalid_hours_refused(make, client):
    doc = make.account("doctor")
    r = client.put(f"/schedule/{doc.id}", headers=doc.headers, json={"hours": [{"weekday": 0, "start": "17:00", "end": "09:00"}]})
    assert r.status_code == 422
    twice = [{"weekday": 0, "start": "09:00", "end": "12:00"}, {"weekday": 0, "start": "13:00", "end": "17:00"}]
    assert client.put(f"/schedule/{doc.id}", headers=doc.headers, json={"hours": twice}).status_code == 422


def test_leave_today_blocks_booking(make, client):
    doc, patient = make.account("doctor", "Dr Kavya Iyer"), make.account("patient")
    _all_day(client, doc)
    today = clinic_today().isoformat()
    assert client.post(f"/schedule/{doc.id}/leave", headers=doc.headers, json={"day": today, "reason": "Sick"}).status_code == 200
    assert client.post(f"/schedule/{doc.id}/leave", headers=doc.headers, json={"day": today}).status_code == 409
    r = make.book(patient, doc)
    assert r.status_code == 400 and "on leave" in error_message(r)
    listed = next(d for d in client.get("/auth/doctors").json() if d["id"] == doc.id)
    assert listed["bookable"] is False


def test_leave_in_the_past_refused(make, client):
    doc = make.account("doctor")
    yesterday = (clinic_today() - timedelta(days=1)).isoformat()
    assert client.post(f"/schedule/{doc.id}/leave", headers=doc.headers, json={"day": yesterday}).status_code == 400


def test_day_off_blocks_booking_and_reception(make, client):
    doc, patient, rec = make.account("doctor"), make.account("patient"), make.account("receptionist")
    tomorrow = (clinic_today().weekday() + 1) % 7
    client.put(f"/schedule/{doc.id}", headers=doc.headers, json={"hours": [{"weekday": tomorrow, "start": "09:00", "end": "17:00"}]})
    assert make.book(patient, doc).status_code == 400
    assert make.walk_in(rec, doc).status_code == 400
