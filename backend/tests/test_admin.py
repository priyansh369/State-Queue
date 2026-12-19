from conftest import sql


def test_admin_approves_pending_doctor(make, client):
    admin = make.account("admin")
    make.register("doctor", "Dr New", "new.doc@gmail.com")
    pending = client.get("/admin/users", headers=admin.headers, params={"status": "pending"}).json()
    doc = next(u for u in pending if u["email"] == "new.doc@gmail.com")
    assert client.post(f"/admin/users/{doc['id']}/approve", headers=admin.headers).status_code == 200
    assert make.login("new.doc@gmail.com").status_code == 200


def test_only_admins_use_admin_routes(make, client):
    for role in ("patient", "doctor", "receptionist"):
        user = make.account(role)
        assert client.get("/admin/users", headers=user.headers).status_code == 403


def test_disabling_ends_sessions(make, client):
    admin = make.account("admin")
    doc = make.account("doctor")
    assert client.post(f"/admin/users/{doc.id}/disable", headers=admin.headers).status_code == 200
    assert client.get("/doctor/queue", headers=doc.headers).status_code == 401
    assert make.login(doc.email).status_code == 403


def test_admin_cannot_change_own_account(make, client):
    admin = make.account("admin")
    assert client.post(f"/admin/users/{admin.id}/disable", headers=admin.headers).status_code == 400
