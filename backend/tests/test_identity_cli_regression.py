import os
import subprocess
import sys
from uuid import uuid4

import pytest
from sqlalchemy import create_engine, inspect
from sqlalchemy.engine import make_url
from sqlalchemy.exc import IntegrityError


def test_identity_cli_is_atomic_and_preserves_data_on_reapply() -> None:
    raw = os.environ.get("TEST_DATABASE_URL")
    if not raw:
        pytest.skip("Set TEST_DATABASE_URL to a disposable PostgreSQL database")
    revision = "0001_identity"
    schema = f"identity_cli_{uuid4().hex}"
    url = make_url(raw).update_query_dict({"options": f"-csearch_path={schema}"})
    engine = create_engine(url, hide_parameters=True)

    def cli(*args):
        return subprocess.run(
            [sys.executable, "-m", "alembic", *args],
            env={
                **os.environ,
                "DATABASE_URL": url.render_as_string(hide_password=False),
            },
            capture_output=True,
            text=True,
            timeout=20,
            check=False,
        )

    try:
        with engine.begin() as conn:
            conn.exec_driver_sql(f"CREATE SCHEMA {schema}")
            conn.exec_driver_sql("CREATE TABLE users (marker text PRIMARY KEY)")
            conn.exec_driver_sql("INSERT INTO users VALUES ('existing')")
        failed = cli("upgrade", revision)
        assert (failed.returncode, failed.stdout) == (1, "")
        assert 'relation "users" already exists' in failed.stderr
        with engine.begin() as conn:
            assert inspect(conn).get_table_names(schema=schema) == ["users"]
            assert conn.exec_driver_sql("SELECT marker FROM users").all() == [
                ("existing",)
            ]
            conn.exec_driver_sql("DROP TABLE users")

        assert cli("upgrade", revision).returncode == 0
        current = cli("current")
        assert (current.returncode, current.stderr) == (0, "")
        assert current.stdout in (f"{revision}\n", f"{revision} (head)\n")
        with engine.begin() as conn:
            conn.exec_driver_sql(
                "INSERT INTO users (id, email_normalized) "
                "VALUES (gen_random_uuid(), 'fixture@example.test')"
            )
            conn.exec_driver_sql(
                "INSERT INTO tenants (id, slug, name) VALUES "
                "(gen_random_uuid(), 'alpha', 'A'), (gen_random_uuid(), 'bravo', 'B')"
            )
            conn.exec_driver_sql(
                "INSERT INTO memberships (id, tenant_id, user_id, role) "
                "SELECT gen_random_uuid(), t.id, u.id, "
                "CASE WHEN t.slug = 'alpha' THEN 'admin' ELSE 'teacher' END "
                "FROM tenants t CROSS JOIN users u"
            )
            assert conn.exec_driver_sql(
                "SELECT t.slug, m.role FROM tenants t JOIN memberships m "
                "ON m.tenant_id=t.id ORDER BY t.slug"
            ).all() == [("alpha", "admin"), ("bravo", "teacher")]
            with pytest.raises(IntegrityError) as error, conn.begin_nested():
                conn.exec_driver_sql(
                    "INSERT INTO staff_sessions (token_digest, user_id, created_at, expires_at) "
                    "SELECT decode(repeat('ab', 32), 'hex'), id, now(), now() FROM users"
                )
            assert (
                error.value.orig.sqlstate,
                error.value.orig.diag.constraint_name,
            ) == (
                "23514",
                "ck_staff_sessions_expiry",
            )
            assert (
                conn.exec_driver_sql("SELECT count(*) FROM staff_sessions").scalar_one()
                == 0
            )
        repeated = cli("upgrade", revision)
        assert (repeated.returncode, repeated.stdout, repeated.stderr) == (0, "", "")
        with engine.connect() as conn:
            assert conn.exec_driver_sql("SELECT email_normalized FROM users").all() == [
                ("fixture@example.test",)
            ]
        assert cli("downgrade", "base").returncode == 0
        with engine.connect() as conn:
            assert inspect(conn).get_table_names(schema=schema) == ["alembic_version"]
    finally:
        with engine.begin() as conn:
            conn.exec_driver_sql(f"DROP SCHEMA IF EXISTS {schema} CASCADE")
        engine.dispose()
