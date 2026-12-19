from datetime import timedelta

from conftest import error_message, sql
from routers.checkin import daily_code
from services.schedule import clinic_today


def _code():
    return daily_code(clinic_today())


def test_poster_is_for_reception_and_admin(make, client):
    rec, admin = make.account("receptionist"), make.account("admin")
    r = client.get("/check-in/poster", headers=rec.headers)
    assert r.status_code == 200 and r.json()["path"] == f"/check-in/{_code()}"
    assert client.get("/check-in/poster", headers=admin.headers).status_code == 200
    for role in ("patient", "doctor"):
        assert client.get("/check-in/poster", headers=make.account(role).headers).status_code == 403


def test_code_changes_daily():
    assert daily_code(clinic_today()) != daily_code(clinic_today() - timedelta(days=1))


def test_patient_checks_in(make, client):
    doc, patient = make.account("doctor", "Dr Kavya Iyer"), make.account("patient")
    visit = make.book(patient, doc).json()["id"]
    assert client.get("/doctor/queue", headers=doc.headers).json()[0]["arrived"] is False
    r = client.post(f"/check-in/{_code().lower()}", headers=patient.headers)
    assert r.status_code == 200
    body = r.json()
    assert body["already_checked_in"] is False
    assert body["visits"][0] == {"id": visit, "doctor_name": "Dr Kavya Iyer", "token_number": 1, "people_ahead": 0}
    assert client.get("/doctor/queue", headers=doc.headers).json()[0]["arrived"] is True
    assert client.post(f"/check-in/{_code()}", headers=patient.headers).json()["already_checked_in"] is True


def test_bad_or_old_codes_refused(make, client):
    doc, patient = make.account("doctor"), make.account("patient")
    make.book(patient, doc)
    r = client.post("/check-in/WRONGCODE1", headers=patient.headers)
    assert r.status_code == 400 and "isn't valid today" in error_message(r)
    yesterday = daily_code(clinic_today() - timedelta(days=1))
    assert client.post(f"/check-in/{yesterday}", headers=patient.headers).status_code == 400


def test_no_booking_no_check_in(make, client):
    patient = make.account("patient")
    r = client.post(f"/check-in/{_code()}", headers=patient.headers)
    assert r.status_code == 404 and "Book an appointment" in error_message(r)
    assert client.post(f"/check-in/{_code()}").status_code == 401


def test_walk_ins_arrived_and_reception_marks_arrival(make, client):
    doc, rec, patient = make.account("doctor"), make.account("receptionist"), make.account("patient")
    booked = make.book(patient, doc).json()["id"]
    walk_in = make.walk_in(rec, doc).json()["id"]
    queue = {q["id"]: q for q in client.get("/doctor/queue", headers=doc.headers).json()}
    assert queue[walk_in]["arrived"] is True and queue[booked]["arrived"] is False
    assert client.put(f"/check-in/visit/{booked}", headers=doc.headers).status_code == 403
    assert client.put(f"/check-in/visit/{booked}", headers=rec.headers).status_code == 200
    queue = client.get("/doctor/queue", headers=doc.headers).json()
    assert [q["id"] for q in queue] == [booked, walk_in]  # order unchanged
    assert all(q["arrived"] for q in queue)
    actions = [row[0] for row in sql("SELECT action FROM audit_logs")]
    assert "PATIENT_MARKED_ARRIVED" in actions
