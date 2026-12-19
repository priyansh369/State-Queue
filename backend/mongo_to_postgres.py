"""
One-off copy of State Queue data from MongoDB into PostgreSQL.

    pip install pymongo            # only needed for this script
    python mongo_to_postgres.py --mongo-uri "mongodb+srv://..." --mongo-db statq
    # target: DATABASE_URL from .env (or --database-url)

Keeps every record's id so links between users, patients, appointments,
tokens and audit logs stay intact, then moves the id sequences past the
highest copied id. Runs in a single transaction: if anything fails, the
Postgres database is left untouched.

Refuses to run if the target tables already hold data, unless --replace is
given (which empties them first).
"""
from __future__ import annotations

import argparse
import os
import sys
from collections import Counter
from datetime import datetime

from dotenv import load_dotenv
from sqlalchemy import create_engine, func, insert, select, text

load_dotenv()

import database as pg  # noqa: E402  (after load_dotenv so DATABASE_URL is read)

ROLES = {"patient", "doctor", "receptionist", "admin"}
VISIT_STATUSES = {"waiting", "completed", "cancelled"}
TOKEN_STATUSES = {"waiting", "in_progress", "completed", "cancelled"}
skipped: Counter = Counter()


def _dt(value):
    if value is None or isinstance(value, datetime):
        return value.replace(tzinfo=None) if isinstance(value, datetime) and value.tzinfo else value
    try:
        return datetime.fromisoformat(str(value).replace("Z", "+00:00")).replace(tzinfo=None)
    except ValueError:
        return None


def _lower(value, default=None):
    return str(value).strip().lower() if value is not None else default


def copy_users(docs) -> dict[int, dict]:
    out: dict[int, dict] = {}
    seen_emails: set[str] = set()
    for d in docs:
        uid, email = d.get("id"), (d.get("email") or "").strip()
        role = _lower(d.get("role"))
        if uid is None or not email or role not in ROLES or not d.get("password"):
            skipped["users (missing id/email/role/password)"] += 1
            continue
        if email.lower() in seen_emails:
            skipped["users (duplicate email, case-insensitive)"] += 1
            continue
        seen_emails.add(email.lower())
        reset = d.get("password_reset") or {}
        out[int(uid)] = {
            "id": int(uid),
            "name": d.get("name") or email.split("@")[0],
            "email": email,
            "password": d["password"],
            "role": role,
            "is_available": bool(d.get("is_available", True)),
            "created_at": _dt(d.get("created_at")) or pg.utcnow(),
            "reset_code_hash": reset.get("code_hash"),
            "reset_expires_at": _dt(reset.get("expires_at")),
            "reset_attempts": int(reset.get("attempts") or 0),
            "reset_issued_by": reset.get("issued_by"),
        }
    return out


def copy_patients(docs, user_ids: set[int]) -> dict[int, dict]:
    out: dict[int, dict] = {}
    used_numbers: set[tuple[int, int]] = set()
    for d in docs:
        pid, doctor_id = d.get("id"), d.get("doctor_id")
        if pid is None or doctor_id not in user_ids:
            skipped["patients (missing id or unknown doctor)"] += 1
            continue
        key = (int(doctor_id), int(d.get("queue_number") or 0))
        if key in used_numbers or key[1] <= 0:
            skipped["patients (duplicate/missing queue number)"] += 1
            continue
        used_numbers.add(key)
        priority = _lower(d.get("priority"), "normal")
        out[int(pid)] = {
            "id": int(pid),
            "name": d.get("name") or "Unknown",
            "age": int(d.get("age") or 0),
            "gender": _lower(d.get("gender"), "other"),
            "contact_number": str(d.get("contact_number") or ""),
            "symptoms": d.get("symptoms") or "",
            "priority": priority if priority in {"normal", "emergency"} else "normal",
            "status": _lower(d.get("status"), "waiting") if _lower(d.get("status")) in VISIT_STATUSES else "waiting",
            "queue_number": key[1],
            "doctor_id": key[0],
            "user_id": d.get("user_id") if d.get("user_id") in user_ids else None,
            "created_at": _dt(d.get("created_at")) or pg.utcnow(),
            "started_serving_at": _dt(d.get("started_serving_at")),
            "completed_at": _dt(d.get("completed_at")),
        }
    return out


def copy_appointments(docs, user_ids, patient_ids) -> list[dict]:
    out = []
    for d in docs:
        if d.get("id") is None or d.get("patient_id") not in patient_ids or d.get("doctor_id") not in user_ids:
            skipped["appointments (missing id or unknown patient/doctor)"] += 1
            continue
        status = _lower(d.get("status"), "waiting")
        out.append({
            "id": int(d["id"]),
            "patient_id": int(d["patient_id"]),
            "doctor_id": int(d["doctor_id"]),
            "appointment_date": _dt(d.get("appointment_date")) or _dt(d.get("created_at")) or pg.utcnow(),
            "status": status if status in VISIT_STATUSES else "waiting",
            "created_at": _dt(d.get("created_at")) or _dt(d.get("appointment_date")) or pg.utcnow(),
            "started_at": _dt(d.get("started_at")),
            "completed_at": _dt(d.get("completed_at")),
        })
    return out


def copy_audit_logs(docs, user_ids, patient_ids) -> list[dict]:
    out = []
    for d in docs:
        if d.get("id") is None or d.get("user_id") not in user_ids:
            skipped["audit_logs (missing id or unknown user)"] += 1
            continue
        out.append({
            "id": int(d["id"]),
            "user_id": int(d["user_id"]),
            "action": str(d.get("action") or "")[:120],
            "patient_id": d.get("patient_id") if d.get("patient_id") in patient_ids else None,
            "timestamp": _dt(d.get("timestamp")) or pg.utcnow(),
        })
    return out


def copy_tokens(docs, user_ids, patient_ids) -> list[dict]:
    out, used = [], set()
    for d in docs:
        if d.get("id") is None or d.get("patient_id") not in patient_ids or d.get("doctor_id") not in user_ids:
            skipped["opd_tokens (missing id or unknown patient/doctor)"] += 1
            continue
        created = _dt(d.get("created_at")) or pg.utcnow()
        day = d.get("token_day") or created.strftime("%Y-%m-%d")
        key = (int(d["doctor_id"]), day, int(d.get("token_number") or 0))
        if key in used or key[2] <= 0:
            skipped["opd_tokens (duplicate/missing token number)"] += 1
            continue
        used.add(key)
        status = _lower(d.get("status"), "waiting")
        out.append({
            "id": int(d["id"]),
            "token_number": key[2],
            "patient_id": int(d["patient_id"]),
            "doctor_id": key[0],
            "status": status if status in TOKEN_STATUSES else "waiting",
            "created_at": created,
            "called_at": _dt(d.get("called_at")),
            "completed_at": _dt(d.get("completed_at")),
            "token_day": day,
        })
    return out


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--mongo-uri", default=os.getenv("MONGODB_URI"))
    parser.add_argument("--mongo-db", default=os.getenv("MONGODB_DB", "statq"))
    parser.add_argument("--database-url", default=None, help="defaults to DATABASE_URL")
    parser.add_argument("--replace", action="store_true", help="empty the Postgres tables first")
    args = parser.parse_args()

    if not args.mongo_uri:
        sys.exit("Give --mongo-uri or set MONGODB_URI.")
    try:
        import certifi
        from pymongo import MongoClient
    except ImportError:
        sys.exit("This script needs pymongo: pip install pymongo certifi")

    engine = create_engine(pg._normalize_url(args.database_url)) if args.database_url else pg.engine
    mongo = MongoClient(args.mongo_uri, tlsCAFile=certifi.where(), serverSelectionTimeoutMS=15000)[args.mongo_db]
    mongo.command("ping")

    def read(name):
        return list(mongo[name].find({}, {"_id": 0}))

    users = copy_users(read("users"))
    user_ids = set(users)
    patients = copy_patients(read("patients"), user_ids)
    patient_ids = set(patients)
    rows = {
        pg.users: list(users.values()),
        pg.patients: list(patients.values()),
        pg.appointments: copy_appointments(read("appointments"), user_ids, patient_ids),
        pg.audit_logs: copy_audit_logs(read("audit_logs"), user_ids, patient_ids),
        pg.opd_tokens: copy_tokens(read("opd_tokens"), user_ids, patient_ids),
    }
    # reset_issued_by must point at a copied user (it's informational only).
    for u in rows[pg.users]:
        if u["reset_issued_by"] not in user_ids:
            u["reset_issued_by"] = None

    from db_migrations import migrate

    migrate(engine)
    with engine.begin() as conn:
        existing = sum(conn.execute(select(func.count()).select_from(t)).scalar_one() for t in rows)
        if existing and not args.replace:
            sys.exit(f"Target already has {existing} rows. Re-run with --replace to overwrite.")
        if args.replace:
            conn.execute(text("TRUNCATE opd_tokens, audit_logs, appointments, patients, users RESTART IDENTITY CASCADE"))
        for table, data in rows.items():  # dict order = parent tables first
            if data:
                conn.execute(insert(table), data)
            # Continue numbering after the highest copied id.
            conn.execute(
                text(
                    f"SELECT setval(pg_get_serial_sequence('{table.name}', 'id'), "
                    f"COALESCE((SELECT MAX(id) FROM {table.name}), 0) + 1, false)"
                )
            )

    print("Copied:")
    for table, data in rows.items():
        print(f"  {table.name:<13} {len(data)}")
    if skipped:
        print("Skipped (could not be linked or were invalid):")
        for reason, n in skipped.items():
            print(f"  {n:>5}  {reason}")


if __name__ == "__main__":
    main()
