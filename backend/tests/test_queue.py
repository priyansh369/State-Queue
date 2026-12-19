from conftest import error_message


def test_booking_creates_token_and_queue_entry(make, client):
    doc = make.account("doctor", "Dr Kavya Iyer")
    patient = make.account("patient", "Arjun Sharma")
    r = make.book(patient, doc)
    assert r.status_code == 200
    visit = r.json()
    queue = client.get("/doctor/queue", headers=doc.headers).json()
    assert [q["id"] for q in queue] == [visit["id"]]
    live = client.get(f"/patient/live-status/{visit['id']}", headers=patient.headers).json()
    assert live["token_number"] == 1 and live["doctor_name"] == "Dr Kavya Iyer"
    assert client.get("/patient/current", headers=patient.headers).json()["patient_id"] == visit["id"]


def test_emergency_goes_first(make, client):
    doc = make.account("doctor")
    a, b = make.account("patient"), make.account("patient")
    first = make.book(a, doc).json()["id"]
    urgent = make.book(b, doc, priority="emergency").json()["id"]
    assert [q["id"] for q in client.get("/doctor/queue", headers=doc.headers).json()] == [urgent, first]


def test_patients_only_see_their_own_visits(make, client):
    doc = make.account("doctor")
    a, b = make.account("patient"), make.account("patient")
    visit = make.book(a, doc).json()["id"]
    assert client.get(f"/patient/live-status/{visit}", headers=b.headers).status_code == 404
    other_doc = make.account("doctor")
    assert client.get(f"/patient/live-status/{visit}", headers=other_doc.headers).status_code == 404


def test_only_next_patient_can_be_started_and_completing_advances(make, client):
    doc = make.account("doctor")
    a, b = make.account("patient"), make.account("patient")
    first = make.book(a, doc).json()["id"]
    second = make.book(b, doc).json()["id"]
    r = client.put(f"/doctor/start/{second}", headers=doc.headers)
    assert r.status_code == 400 and "next patient" in error_message(r)
    assert client.put(f"/doctor/start/{first}", headers=doc.headers).status_code == 200
    assert client.put(f"/doctor/complete/{first}", headers=doc.headers).status_code == 200
    assert [q["id"] for q in client.get("/doctor/queue", headers=doc.headers).json()] == [second]


def test_reception_cancel_and_transfer(make, client):
    doc, doc2 = make.account("doctor"), make.account("doctor")
    rec = make.account("receptionist")
    patient = make.account("patient")
    visit = make.book(patient, doc).json()["id"]
    assert client.put(f"/reception/transfer/{visit}", headers=rec.headers, json={"doctor_id": doc2.id}).status_code == 200
    assert [q["id"] for q in client.get("/doctor/queue", headers=doc2.headers).json()] == [visit]
    assert client.delete(f"/reception/cancel/{visit}", headers=rec.headers).status_code == 200
    assert client.get("/doctor/queue", headers=doc2.headers).json() == []


def test_paused_doctor_takes_no_bookings(make, client):
    doc = make.account("doctor", "Dr Paused")
    patient = make.account("patient")
    assert client.put("/doctor/availability", headers=doc.headers, json={"is_available": False}).status_code == 200
    r = make.book(patient, doc)
    assert r.status_code == 400 and "isn't taking new patients" in error_message(r)


def test_waiting_screen_hides_patient_details(make, client):
    doc = make.account("doctor")
    patient = make.account("patient", "Asha Mehta")
    make.book(patient, doc, name="Asha Mehta", phone="+919812345678")
    r = client.get(f"/tokens/waiting-screen/{doc.id}")  # public, no sign-in
    assert r.status_code == 200
    body = r.text
    assert "Asha M." in body
    assert "Mehta" not in body and "+919812345678" not in body and "patient_id" not in body


def test_waiting_screen_unknown_doctor_404(client):
    assert client.get("/tokens/waiting-screen/999999").status_code == 404
