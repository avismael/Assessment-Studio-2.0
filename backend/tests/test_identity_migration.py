from os import environ
from pathlib import Path
from uuid import uuid4

import pytest
from alembic import command
from alembic.config import Config
from sqlalchemy import create_engine, inspect, text
from sqlalchemy.exc import IntegrityError

_TABLES = {"tenants", "users", "memberships", "staff_sessions", "alembic_version"}
_REVISION = "0001_identity"


def test_identity_migration_round_trip_and_constraints() -> None:
    url = environ.get("TEST_DATABASE_URL")
    if not url:
        pytest.skip("Set TEST_DATABASE_URL to a disposable PostgreSQL database")

    engine = create_engine(url, hide_parameters=True)
    assert engine.url.drivername == "postgresql+psycopg"
    schema = f"identity_test_{uuid4().hex}"
    config = Config(str(Path(__file__).resolve().parents[1] / "alembic.ini"))
    params = {
        "tenant": uuid4(),
        "other": uuid4(),
        "user": uuid4(),
        "member": uuid4(),
        "token": b"\x12" * 32,
    }

    try:
        with engine.connect() as conn:
            with conn.begin():
                conn.exec_driver_sql(f"CREATE SCHEMA {schema}")
                conn.exec_driver_sql(f"SET search_path TO {schema}")
            try:
                config.attributes["connection"] = conn
                command.upgrade(config, _REVISION)
                assert set(inspect(conn).get_table_names()) == _TABLES
                with conn.begin_nested():
                    conn.execute(
                        text(
                            "INSERT INTO tenants (id, slug, name) VALUES "
                            "(:tenant, 'north', 'Synthetic North'), "
                            "(:other, 'south', 'Synthetic South')"
                        ),
                        params,
                    )
                    conn.execute(
                        text(
                            "INSERT INTO users (id, email_normalized) VALUES (:user, 'staff@example.test')"
                        ),
                        params,
                    )
                    conn.execute(
                        text(
                            "INSERT INTO memberships (id, tenant_id, user_id, role) "
                            "VALUES (:member, :tenant, :user, 'teacher')"
                        ),
                        params,
                    )
                    conn.execute(
                        text(
                            "INSERT INTO staff_sessions (token_digest, user_id, expires_at) "
                            "VALUES (:token, :user, now() + interval '1 hour')"
                        ),
                        params,
                    )
                rejected = [
                    (
                        "INSERT INTO tenants (id, slug, name) VALUES (:id, 'north', 'Duplicate')",
                        "23505",
                    ),
                    (
                        "INSERT INTO users (id, email_normalized) VALUES (:id, 'staff@example.test')",
                        "23505",
                    ),
                    (
                        "INSERT INTO memberships (id, tenant_id, user_id, role) "
                        "VALUES (:id, :tenant, :user, 'teacher')",
                        "23505",
                    ),
                    (
                        "INSERT INTO memberships (id, tenant_id, user_id, role) "
                        "VALUES (:id, :id, :user, 'teacher')",
                        "23503",
                    ),
                    (
                        "INSERT INTO staff_sessions (token_digest, user_id, expires_at) "
                        "VALUES (:token, :id, now() + interval '1 hour')",
                        "23503",
                    ),
                    (
                        "INSERT INTO staff_sessions (token_digest, user_id, expires_at) "
                        "VALUES (decode('12', 'hex'), :user, now() + interval '1 hour')",
                        "23514",
                    ),
                ]
                for sql, expected_sqlstate in rejected:
                    with pytest.raises(IntegrityError) as error, conn.begin_nested():
                        conn.execute(
                            text(sql), {**params, "id": uuid4(), "token": b"\x34" * 32}
                        )
                    assert error.value.orig.sqlstate == expected_sqlstate
                conn.commit()

                command.downgrade(config, "base")
                assert set(inspect(conn).get_table_names()) == {"alembic_version"}
                conn.commit()
                command.upgrade(config, _REVISION)
                assert set(inspect(conn).get_table_names()) == _TABLES
            finally:
                conn.rollback()
                with conn.begin():
                    conn.exec_driver_sql(f"DROP SCHEMA {schema} CASCADE")
    finally:
        engine.dispose()
