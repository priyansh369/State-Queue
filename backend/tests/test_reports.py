import csv
import io
from datetime import timedelta

from conftest import error_message, sql
from services.schedule import clinic_today


def _visit_at(make, client, patient, doc, *, booked_minutes_ago, wait, consult=None, priority="normal", **book):
    """Book a visit, then pin its timestamps so waits are exact."""
    visit = make.book(patient, doc, priority=priority, **book).json()["id"]
    sql(
        """UPDATE patients SET created_at = now() at time zone 'utc' - make_interval(mins => :ago),
               started_serving_at = now() at time zone 'utc' - make_interval(mins => :ago) + make_interval(mins => :wait)
           WHERE id = :id""",
        ago=booked_minutes_ago, wait=wait, id=visit,
    )
    if consult is not None:
        client.put(f"/doctor/complete/{visit}", headers=doc.headers)
        sql("UPDATE patients SET completed_at = started_serving_at + make_interval(mins => :c) WHERE id = :id", c=consult, id=visit)
    return visit


def _setup(make, client):
    doc = make.account("doctor", "Dr Kavya Iyer")
    doc2 = make.account("doctor", "Dr Rahul Desai")
    p = make.account("patient", "Arjun Sharma")
    _visit_at(make, client, p, doc, booked_minutes_ago=120, wait=10, consult=6)
    _visit_at(make, client, p, doc, booked_minutes_ago=100, wait=20, consult=10, priority="emergency")
    _visit_at(make, client, p, doc2, booked_minutes_ago=90, wait=30, consult=8)
    return doc, doc2, p


def test_summary_figures(make, client):
    doc, doc2, _ = _setup(make, client)
    admin = make.account("admin")
    r = client.get("/reports/summary", headers=admin.headers)
    assert r.status_code == 200
    data = r.json()
    t = data["totals"]
    assert t["visits"] == 3 and t["completed"] == 3 and t["emergencies"] == 1
    assert t["average_wait_minutes"] == 20.0 and t["median_wait_minutes"] == 20.0
    assert t["average_consult_minutes"] == 8.0
    assert t["completion_rate"] == 100.0 and t["online_bookings"] == 3
    assert len(data["days"]) == 7 and data["days"][-1]["date"] == clinic_today().isoformat()
    assert sum(d["visits"] for d in data["days"]) == 3
    assert sum(h["visits"] for h in data["hours"]) == 3 and len(data["hours"]) == 24
    by_name = {d["doctor_name"]: d for d in data["doctors"]}
    assert by_name["Dr Kavya Iyer"]["visits"] == 2 and by_name["Dr Kavya Iyer"]["average_wait_minutes"] == 15.0
    assert by_name["Dr Rahul Desai"]["average_consult_minutes"] == 8.0


def test_doctor_filter_and_doctor_sees_only_own(make, client):
    doc, doc2, _ = _setup(make, client)
    rec = make.account("receptionist")
    one = client.get("/reports/summary", headers=rec.headers, params={"doctor_id": doc2.id}).json()
    assert one["totals"]["visits"] == 1
    mine = client.get("/reports/summary", headers=doc.headers).json()
    assert mine["totals"]["visits"] == 2 and mine["doctor_id"] == doc.id
    r = client.get("/reports/summary", headers=doc.headers, params={"doctor_id": doc2.id})
    assert r.status_code == 403


def test_patients_have_no_reports(make, client):
    patient = make.account("patient")
    assert client.get("/reports/summary", headers=patient.headers).status_code == 403
    assert client.get("/reports/visits.csv", headers=patient.headers).status_code == 403


def test_bad_ranges(make, client):
    admin = make.account("admin")
    today = clinic_today()
    r = client.get("/reports/summary", headers=admin.headers, params={"start": today.isoformat(), "end": (today - timedelta(days=1)).isoformat()})
    assert r.status_code == 400
    r = client.get("/reports/summary", headers=admin.headers, params={"start": (today - timedelta(days=400)).isoformat()})
    assert r.status_code == 400 and "one year" in error_message(r)
    assert client.get("/reports/summary", headers=admin.headers, params={"doctor_id": 99999}).status_code == 404


def test_range_excludes_other_days(make, client):
    doc, _, _ = _setup(make, client)
    old = make.book(make.account("patient"), doc).json()["id"]
    sql("UPDATE patients SET created_at = created_at - interval '10 days' WHERE id = :id", id=old)
    admin = make.account("admin")
    assert client.get("/reports/summary", headers=admin.headers).json()["totals"]["visits"] == 3
    wide = {"start": (clinic_today() - timedelta(days=30)).isoformat()}
    assert client.get("/reports/summary", headers=admin.headers, params=wide).json()["totals"]["visits"] == 4


def test_visits_csv(make, client):
    _setup(make, client)
    admin = make.account("admin")
    r = client.get("/reports/visits.csv", headers=admin.headers)
    assert r.status_code == 200
    assert r.headers["content-type"].startswith("text/csv")
    assert "attachment" in r.headers["content-disposition"]
    rows = list(csv.reader(io.StringIO(r.content.decode("utf-8-sig"))))
    assert rows[0][:4] == ["Date", "Time", "Token", "Patient"]
    assert len(rows) == 4
    assert {row[6] for row in rows[1:]} == {"Dr Kavya Iyer", "Dr Rahul Desai"}
    assert sorted(row[11] for row in rows[1:]) == ["10", "20", "30"]
    actions = [row[0] for row in sql("SELECT action FROM audit_logs")]
    assert any(a.startswith("REPORT_EXPORTED:visits") for a in actions)


def test_csv_has_no_clinical_details_or_phone(make, client):
    doc = make.account("doctor")
    p = make.account("patient")
    visit = make.book(p, doc, phone="+919812345678").json()["id"]
    client.put(f"/doctor/complete/{visit}", headers=doc.headers)
    client.put(f"/visits/{visit}/note", headers=doc.headers, json={"diagnosis": "Secret diagnosis"})
    body = client.get("/reports/visits.csv", headers=make.account("admin").headers).content.decode("utf-8-sig")
    assert "Secret diagnosis" not in body and "9812345678" not in body


def test_csv_neutralises_formulas(make, client):
    doc = make.account("doctor")
    p = make.account("patient")
    make.book(p, doc, name="=HYPERLINK(\"http://evil\")")
    body = client.get("/reports/visits.csv", headers=make.account("admin").headers).content.decode("utf-8-sig")
    patient_cell = list(csv.reader(io.StringIO(body)))[1][3]
    assert patient_cell.startswith("'=")


def test_doctors_csv(make, client):
    _setup(make, client)
    r = client.get("/reports/doctors.csv", headers=make.account("receptionist").headers)
    rows = list(csv.reader(io.StringIO(r.content.decode("utf-8-sig"))))
    assert rows[0][0] == "Doctor" and len(rows) == 3


def test_download_file_name_readable_cross_origin(make, client):
    admin = make.account("admin")
    r = client.get("/reports/visits.csv", headers={**admin.headers, "Origin": "http://localhost:5173"})
    assert "content-disposition" in r.headers.get("access-control-expose-headers", "").lower()
