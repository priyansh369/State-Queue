from datetime import date, timedelta

from conftest import sql

NOTE = {
    "diagnosis": "  Viral   fever ",
    "prescription": "Paracetamol 500 mg, 3 times a day\nCetirizine 10 mg at night\n",
    "advice": "Rest",
    "follow_up_date": (date.today() + timedelta(days=7)).isoformat(),
    "private_notes": "Check BP next time",
}


def _seen(make, client, doc, patient, **book):
    visit = make.book(patient, doc, **book).json()["id"]
    assert client.put(f"/doctor/complete/{visit}", headers=doc.headers).status_code == 200
    return visit


def test_doctor_writes_and_updates_one_note(make, client):
    doc, patient = make.account("doctor", "Dr Kavya Iyer"), make.account("patient")
    visit = _seen(make, client, doc, patient)
    r = client.put(f"/visits/{visit}/note", headers=doc.headers, json=NOTE)
    assert r.status_code == 200
    note = r.json()["note"]
    assert note["diagnosis"] == "Viral fever"
    assert note["prescription"].endswith("at night")
    assert note["written_by"] == "Dr Kavya Iyer"
    assert client.put(f"/visits/{visit}/note", headers=doc.headers, json={**NOTE, "advice": ""}).json()["note"]["advice"] is None
    assert sql("SELECT count(*) FROM visit_notes")[0][0] == 1


def test_patient_sees_note_but_never_private_notes(make, client):
    doc, patient, other = make.account("doctor"), make.account("patient"), make.account("patient")
    visit = _seen(make, client, doc, patient)
    client.put(f"/visits/{visit}/note", headers=doc.headers, json=NOTE)
    r = client.get("/visits/mine", headers=patient.headers)
    assert r.json()[0]["note"]["diagnosis"] == "Viral fever"
    assert "Check BP" not in r.text
    assert client.get("/visits/mine", headers=other.headers).json() == []


def test_who_can_read_and_write_notes(make, client):
    doc, other_doc = make.account("doctor"), make.account("doctor")
    rec, admin, patient = make.account("receptionist"), make.account("admin"), make.account("patient")
    visit = _seen(make, client, doc, patient)
    assert client.put(f"/visits/{visit}/note", headers=other_doc.headers, json=NOTE).status_code == 404
    for user in (rec, admin, patient):
        assert client.get(f"/visits/{visit}", headers=user.headers).status_code in (403, 404)
    assert client.put(f"/visits/{visit}/note", headers=patient.headers, json=NOTE).status_code == 403


def test_history_follows_the_person_across_doctors(make, client):
    doc, doc2, rec = make.account("doctor"), make.account("doctor"), make.account("receptionist")
    patient = make.account("patient", "Arjun Sharma")
    first = _seen(make, client, doc, patient, phone="+919812345678")
    client.put(f"/visits/{first}/note", headers=doc.headers, json=NOTE)
    # Walk-in for another doctor: same name and phone, no account.
    walk_in = make.walk_in(rec, doc2, name="arjun sharma", phone="+919812345678").json()["id"]
    # A family member on the same phone stays separate.
    make.walk_in(rec, doc2, name="Meera Sharma", phone="+919812345678")
    r = client.get(f"/visits/{walk_in}", headers=doc2.headers)
    history = r.json()["history"]
    assert [h["id"] for h in history] == [first]
    assert history[0]["note"]["diagnosis"] == "Viral fever"
    assert history[0]["can_edit_note"] is False
    assert "Check BP" not in r.text  # another doctor's private notes


def test_no_notes_on_cancelled_visits(make, client):
    doc, rec, patient = make.account("doctor"), make.account("receptionist"), make.account("patient")
    visit = make.book(patient, doc).json()["id"]
    client.delete(f"/reception/cancel/{visit}", headers=rec.headers)
    assert client.put(f"/visits/{visit}/note", headers=doc.headers, json=NOTE).status_code == 400


def test_seen_today(make, client):
    doc, patient = make.account("doctor"), make.account("patient")
    visit = _seen(make, client, doc, patient)
    assert [v["id"] for v in client.get("/visits/today", headers=doc.headers).json()] == [visit]
