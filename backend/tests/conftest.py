"""
Shared test setup.

Tests run the real FastAPI app against a real PostgreSQL database. Everything
lives in a separate schema, statq_test, which is emptied before every test, so
the tests never touch the app's own tables (in "public"):

  * CI sets TEST_DATABASE_URL to a throwaway Postgres service.
  * Locally, without TEST_DATABASE_URL, the tests use the database from
    DATABASE_URL, but only when it is on this machine, never a remote one
    such as Neon.
"""

from __future__ import annotations

import os
import sys
from dataclasses import dataclass, field
from pathlib import Path
from urllib.parse import parse_qsl, urlencode, urlsplit, urlunsplit

import pytest

BACKEND = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(BACKEND))

LOCAL_HOSTS = {"127.0.0.1", "localhost", "::1"}
TEST_SCHEMA = "statq_test"


def _base_url() -> str:
    url = os.getenv("TEST_DATABASE_URL")
    if url:
        return url
    from dotenv import dotenv_values

    url = os.getenv("DATABASE_URL") or dotenv_values(BACKEND / ".env").get("DATABASE_URL")
    url = url or "postgresql://postgres:postgres@127.0.0.1:5432/statq"
    if urlsplit(url).hostname not in LOCAL_HOSTS:
        pytest.exit("Set TEST_DATABASE_URL: without it the tests only run against a local database.", returncode=2)
    return url


def _with_test_schema(url: str) -> str:
    """Point every connection's search_path at the test schema."""
    parts = urlsplit(url)
    query = [(k, v) for k, v in parse_qsl(parts.query) if k != "options"]
    query.append(("options", f"-csearch_path={TEST_SCHEMA}"))
    return urlunsplit(parts._replace(query=urlencode(query)))


BASE_URL = _base_url()
TEST_DATABASE_URL = _with_test_schema(BASE_URL)

# Settings must be in place before the app is imported. database.py calls
# load_dotenv(), which never overrides variables that are already set, so
# nothing from a developer's .env (Twilio keys, the real database) leaks in.
os.environ.update(
    {
        "DATABASE_URL": TEST_DATABASE_URL,
        "JWT_SECRET_KEY": "test-secret-key-not-for-production",
        "STRICT_EMAIL_VERIFICATION": "false",
        "HOSPITAL_TIMEZONE": "Asia/Kolkata",
        "TWILIO_ACCOUNT_SID": "",
        "TWILIO_AUTH_TOKEN": "",
        "TWILIO_FROM_NUMBER": "",
    }
)

from fastapi.testclient import TestClient  # noqa: E402
from sqlalchemy import text  # noqa: E402

import database  # noqa: E402
from db_migrations import migrate  # noqa: E402
from main import app  # noqa: E402

PASSWORD = "Test!Passw0rd"


@pytest.fixture(scope="session", autouse=True)
def _schema():
    # Build the test schema from nothing through the migrations, as a new database would be.
    with database.engine.begin() as conn:
        conn.execute(text(f"DROP SCHEMA IF EXISTS {TEST_SCHEMA} CASCADE"))
        conn.execute(text(f"CREATE SCHEMA {TEST_SCHEMA}"))
        current = conn.execute(text("SELECT current_schema()")).scalar()
    if current != TEST_SCHEMA:
        pytest.exit(f"Refusing to run: connections use schema '{current}', not '{TEST_SCHEMA}'.", returncode=2)
    migrate()
    yield
    database.engine.dispose()


@pytest.fixture(autouse=True)
def _clean_tables():
    # Schema-qualified, so this can only ever empty the test tables.
    tables = ", ".join(f"{TEST_SCHEMA}.{t.name}" for t in database.metadata.sorted_tables)  # not alembic_version
    with database.engine.begin() as conn:
        conn.execute(text(f"TRUNCATE {tables} RESTART IDENTITY CASCADE"))
    yield


@pytest.fixture(scope="session")
def client():
    with TestClient(app) as c:
        yield c


def sql(statement: str, **params):
    """Run SQL against the test database (setup and assertions)."""
    with database.engine.begin() as conn:
        result = conn.execute(text(statement), params)
        return result.fetchall() if result.returns_rows else None


@dataclass
class Account:
    id: int
    name: str
    email: str
    role: str
    access_token: str
    refresh_token: str
    headers: dict = field(default_factory=dict)


class Factory:
    def __init__(self, client: TestClient):
        self.client = client
        self.count = 0

    def register(self, role: str, name: str | None = None, email: str | None = None):
        self.count += 1
        email = email or f"user{self.count}.{role}@gmail.com"
        name = name or f"Test {role.title()} {self.count}"
        return self.client.post("/auth/register", json={"name": name, "email": email, "password": PASSWORD, "role": role})

    def login(self, email: str, password: str = PASSWORD):
        return self.client.post("/auth/login", data={"username": email, "password": password})

    def account(self, role: str, name: str | None = None, *, active: bool = True) -> Account:
        """Sign up a user, make them usable (staff approved, admin promoted) and sign in."""
        signup_role = "patient" if role == "admin" else role
        r = self.register(signup_role, name)
        assert r.status_code == 200, r.text
        email = r.json().get("email") or f"user{self.count}.{signup_role}@gmail.com"
        if role == "admin":
            sql("UPDATE users SET role = 'admin' WHERE email = :e", e=email)
        elif active and role in ("doctor", "receptionist"):
            sql("UPDATE users SET account_status = 'active', is_available = (role = 'doctor') WHERE email = :e", e=email)
        r = self.login(email)
        assert r.status_code == 200, r.text
        body = r.json()
        return Account(
            id=body["user_id"],
            name=body["name"],
            email=email,
            role=role,
            access_token=body["access_token"],
            refresh_token=body["refresh_token"],
            headers={"Authorization": f"Bearer {body['access_token']}"},
        )

    def book(self, patient: Account, doctor: Account, *, name: str | None = None, phone: str = "+919800000000",
             priority: str = "normal", symptoms: str = "fever and cough"):
        return self.client.post(
            "/patient/book",
            headers=patient.headers,
            json={"name": name or patient.name, "age": 30, "gender": "male", "contact_number": phone,
                  "symptoms": symptoms, "priority": priority, "doctor_id": doctor.id},
        )

    def walk_in(self, reception: Account, doctor: Account, *, name: str = "Walk In", phone: str = "+919811111111"):
        return self.client.post(
            "/reception/register-patient",
            headers=reception.headers,
            json={"name": name, "age": 45, "gender": "female", "contact_number": phone,
                  "symptoms": "headache", "priority": "normal", "doctor_id": doctor.id},
        )


@pytest.fixture
def make(client) -> Factory:
    return Factory(client)


def error_message(response) -> str:
    return (response.json().get("error") or {}).get("message", "")
