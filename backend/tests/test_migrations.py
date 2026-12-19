"""The migrations and database.py must describe the same schema."""

from alembic.autogenerate import compare_metadata
from alembic.runtime.migration import MigrationContext
from alembic.script import ScriptDirectory
from sqlalchemy import create_engine, inspect, text

import database
from conftest import TEST_DATABASE_URL, TEST_SCHEMA
from db_migrations import alembic_config, migrate

LEGACY_SCHEMA = "statq_legacy_test"


def _head() -> str:
    return ScriptDirectory.from_config(alembic_config()).get_current_head()


def test_test_database_is_at_head():
    with database.engine.connect() as conn:
        assert conn.execute(text("SELECT version_num FROM alembic_version")).scalar_one() == _head()


def test_models_match_migrations():
    """Fails when database.py changed without a migration (run alembic revision --autogenerate)."""
    with database.engine.connect() as conn:
        context = MigrationContext.configure(conn, opts={"compare_server_default": True})
        assert compare_metadata(context, database.metadata) == []


def test_migrate_is_idempotent():
    assert migrate() == _head()
    assert migrate() == _head()


def test_pre_migration_database_is_caught_up():
    """A database made by the old create_all() startup code, missing later columns and tables."""
    url = TEST_DATABASE_URL.replace(TEST_SCHEMA, LEGACY_SCHEMA)
    with database.engine.begin() as conn:
        conn.execute(text(f"DROP SCHEMA IF EXISTS {LEGACY_SCHEMA} CASCADE"))
        conn.execute(text(f"CREATE SCHEMA {LEGACY_SCHEMA}"))
    engine = create_engine(database._normalize_url(url))
    try:
        with engine.begin() as conn:
            assert conn.execute(text("SELECT current_schema()")).scalar() == LEGACY_SCHEMA
            database.metadata.create_all(conn)
            conn.execute(text("DROP TABLE visit_notes"))
            conn.execute(text("ALTER TABLE patients DROP COLUMN arrived_at"))
            conn.execute(text("ALTER TABLE users DROP CONSTRAINT users_account_status_check"))
            conn.execute(text("ALTER TABLE users DROP COLUMN locked_until"))
            conn.execute(text(
                "INSERT INTO users (name, email, password, role, created_at) "
                "VALUES ('Kept', 'kept@gmail.com', 'x', 'patient', now())"
            ))

        assert migrate(engine) == _head()

        with engine.connect() as conn:
            tables = inspect(conn)
            assert tables.has_table("visit_notes")
            assert "arrived_at" in {c["name"] for c in tables.get_columns("patients")}
            assert "locked_until" in {c["name"] for c in tables.get_columns("users")}
            assert conn.execute(text("SELECT name FROM users")).scalars().all() == ["Kept"]
            context = MigrationContext.configure(conn, opts={"compare_server_default": True})
            assert compare_metadata(context, database.metadata) == []
    finally:
        engine.dispose()
        with database.engine.begin() as conn:
            conn.execute(text(f"DROP SCHEMA IF EXISTS {LEGACY_SCHEMA} CASCADE"))
