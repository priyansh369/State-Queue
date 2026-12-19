"""
Bring the database schema up to date with Alembic (see migrations/README).

migrate() runs on every backend start. It takes a Postgres advisory lock so
two instances starting together don't migrate at the same time, then:

  * a new, empty database gets every migration from the first one;
  * a database created before migrations existed (tables but no
    alembic_version) first gets the columns that the old startup code used to
    add, is recorded as being at the baseline, and then gets any newer
    migrations;
  * an up-to-date database is left alone.
"""

from __future__ import annotations

from pathlib import Path

from alembic import command
from alembic.config import Config
from sqlalchemy import inspect, text
from sqlalchemy.engine import Connection, Engine

BACKEND = Path(__file__).resolve().parent
BASELINE_REVISION = "0001"
MIGRATION_LOCK_KEY = 4_731_2019  # any fixed number shared by every instance

# Tables in the baseline migration, and the columns/constraint added to them
# before migrations existed. Only used to catch up a pre-migration database.
_BASELINE_TABLES = (
    "users", "patients", "appointments", "audit_logs", "opd_tokens",
    "sessions", "doctor_hours", "doctor_leave", "visit_notes",
)
_LEGACY_UPGRADES = (
    "ALTER TABLE users ADD COLUMN IF NOT EXISTS account_status VARCHAR(20) NOT NULL DEFAULT 'active'",
    "ALTER TABLE users ADD COLUMN IF NOT EXISTS failed_login_count INTEGER NOT NULL DEFAULT 0",
    "ALTER TABLE users ADD COLUMN IF NOT EXISTS locked_until TIMESTAMP WITHOUT TIME ZONE",
    "ALTER TABLE patients ADD COLUMN IF NOT EXISTS arrived_at TIMESTAMP WITHOUT TIME ZONE",
    """
    DO $$ BEGIN
      IF NOT EXISTS (
        SELECT 1 FROM pg_constraint
        WHERE conname = 'users_account_status_check' AND conrelid = 'users'::regclass
      ) THEN
        ALTER TABLE users ADD CONSTRAINT users_account_status_check
          CHECK (account_status IN ('active', 'pending', 'disabled'));
      END IF;
    END $$
    """,
)


def alembic_config(connection: Connection | None = None) -> Config:
    config = Config(str(BACKEND / "alembic.ini"))
    config.set_main_option("script_location", str(BACKEND / "migrations"))
    config.attributes["configure_logger"] = False  # keep the app's logging setup
    if connection is not None:
        config.attributes["connection"] = connection
    return config


def _catch_up_pre_migration_database(connection: Connection) -> None:
    from database import metadata

    baseline = [metadata.tables[name] for name in _BASELINE_TABLES]
    metadata.create_all(connection, tables=baseline)  # any baseline table that is missing
    for statement in _LEGACY_UPGRADES:
        connection.execute(text(statement))


def migrate(engine: Engine | None = None) -> str:
    """Apply pending migrations. Returns the revision the database is now at."""
    if engine is None:
        from database import engine
    with engine.begin() as connection:
        connection.execute(text("SELECT pg_advisory_xact_lock(:key)"), {"key": MIGRATION_LOCK_KEY})
        config = alembic_config(connection)
        tables = inspect(connection)
        if not tables.has_table("alembic_version") and tables.has_table("users"):
            _catch_up_pre_migration_database(connection)
            command.stamp(config, BASELINE_REVISION)
        command.upgrade(config, "head")
        return connection.execute(text("SELECT version_num FROM alembic_version")).scalar_one()
