from conftest import PASSWORD, error_message, sql


def test_health(client):
    assert client.get("/health/db").json()["status"] == "ok"


def test_patient_signs_up_and_signs_in(make, client):
    r = make.register("patient", "Asha Mehta", "asha@gmail.com")
    assert r.status_code == 200 and r.json()["account_status"] == "active"
    r = make.login("asha@gmail.com")
    assert r.status_code == 200
    me = client.get("/auth/me", headers={"Authorization": f"Bearer {r.json()['access_token']}"})
    assert me.json()["name"] == "Asha Mehta"


def test_duplicate_email_refused(make):
    assert make.register("patient", email="same@gmail.com").status_code == 200
    assert make.register("patient", email="SAME@gmail.com").status_code in (400, 409)


def test_weak_password_refused(client):
    r = client.post("/auth/register", json={"name": "Weak", "email": "weak@gmail.com", "password": "abc", "role": "patient"})
    assert r.status_code == 422


def test_cannot_sign_up_as_admin(client):
    r = client.post("/auth/register", json={"name": "Sneaky", "email": "sneaky@gmail.com", "password": PASSWORD, "role": "admin"})
    assert r.status_code in (400, 403, 422)


def test_staff_wait_for_approval(make):
    r = make.register("doctor", "Dr Pending", "pending.doc@gmail.com")
    assert r.json()["account_status"] == "pending"
    r = make.login("pending.doc@gmail.com")
    assert r.status_code == 403 and "approv" in error_message(r).lower()


def test_wrong_password_locks_account_after_five_tries(make):
    make.register("patient", email="lock@gmail.com")
    for _ in range(4):
        assert make.login("lock@gmail.com", "Wrong!Pass1").status_code == 401
    assert make.login("lock@gmail.com", "Wrong!Pass1").status_code == 429  # fifth miss locks
    r = make.login("lock@gmail.com")  # right password, still locked
    assert r.status_code == 429 and "minute" in error_message(r)
    assert sql("SELECT locked_until IS NOT NULL FROM users WHERE email = 'lock@gmail.com'")[0][0]


def test_admin_can_unlock(make, client):
    admin = make.account("admin")
    user = make.account("patient")
    for _ in range(5):
        make.login(user.email, "Wrong!Pass1")
    assert client.post(f"/admin/users/{user.id}/unlock", headers=admin.headers).status_code == 200
    assert make.login(user.email).status_code == 200


def test_refresh_rotates_the_token(make, client):
    user = make.account("patient")
    r = client.post("/auth/refresh", json={"refresh_token": user.refresh_token})
    assert r.status_code == 200
    new = r.json()
    assert new["refresh_token"] != user.refresh_token
    assert client.get("/auth/me", headers={"Authorization": f"Bearer {new['access_token']}"}).status_code == 200
    # A second tab refreshing with the old token at the same moment is told to retry, not signed out.
    assert client.post("/auth/refresh", json={"refresh_token": user.refresh_token}).status_code == 409
    assert client.post("/auth/refresh", json={"refresh_token": new["refresh_token"]}).status_code == 200


def test_reused_old_refresh_token_ends_the_session(make, client):
    user = make.account("patient")
    new = client.post("/auth/refresh", json={"refresh_token": user.refresh_token}).json()
    # Later reuse of a replaced token looks like theft: the whole session ends.
    sql("UPDATE sessions SET revoked_at = revoked_at - interval '10 minutes' WHERE replaced_by IS NOT NULL")
    assert client.post("/auth/refresh", json={"refresh_token": user.refresh_token}).status_code == 401
    assert client.post("/auth/refresh", json={"refresh_token": new["refresh_token"]}).status_code == 401


def test_sign_out_everywhere_ends_all_sessions(make, client):
    user = make.account("patient")
    second = make.login(user.email).json()
    r = client.post("/auth/logout-all", headers=user.headers)
    assert r.status_code == 200
    assert client.get("/auth/me", headers=user.headers).status_code == 401
    assert client.post("/auth/refresh", json={"refresh_token": second["refresh_token"]}).status_code == 401


def test_tampered_token_rejected(make, client):
    user = make.account("patient")
    head, body, sig = user.access_token.split(".")
    forged = f"{head}.{body}.{sig[:-2]}xx"
    assert client.get("/auth/me", headers={"Authorization": f"Bearer {forged}"}).status_code == 401
