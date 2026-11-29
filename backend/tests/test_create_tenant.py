import os
import re
import subprocess
import sys
from pathlib import Path
from uuid import uuid4

import pytest
from alembic import command
from alembic.config import Config
from sqlalchemy import create_engine, text
from sqlalchemy.engine import make_url

SCRIPT = Path(__file__).resolve().parents[1] / "scripts" / "create_tenant.py"
PASSWORD_LINE = re.compile(r"Contraseña inicial \(se muestra una sola vez\): (\S+)")


def _run(url: str, *args: str, **env: str):
    return subprocess.run(
        [sys.executable, str(SCRIPT), *args],
        env={**os.environ, "DATABASE_URL": url, **env},
        capture_output=True,
        text=True,
        timeout=60,
        check=False,
    )


@pytest.fixture
def database():
    raw = os.environ.get("TEST_DATABASE_URL")
    if not raw:
        pytest.skip("Set TEST_DATABASE_URL to a disposable PostgreSQL database")
    schema = f"create_tenant_{uuid4().hex}"
    admin_engine = create_engine(raw, hide_parameters=True)
    with admin_engine.begin() as conn:
        conn.exec_driver_sql(f"CREATE SCHEMA {schema}")
    url = make_url(raw).update_query_dict({"options": f"-csearch_path={schema}"})
    engine = create_engine(url, hide_parameters=True)
    try:
        config = Config(str(Path(__file__).resolve().parents[1] / "alembic.ini"))
        with engine.begin() as conn:
            config.attributes["connection"] = conn
            command.upgrade(config, "head")
        yield engine, url.render_as_string(hide_password=False)
    finally:
        engine.dispose()
        with admin_engine.begin() as conn:
            conn.exec_driver_sql(f"DROP SCHEMA {schema} CASCADE")
        admin_engine.dispose()


def _scalar(engine, sql: str, **params):
    with engine.connect() as conn:
        return conn.execute(text(sql), params).scalar_one()


def test_cli_creates_tenant_admin_and_prints_password_once(database):
    from app.auth.domain import verify_password

    engine, url = database
    created = _run(
        url,
        "--slug",
        "acme",
        "--name",
        "Academia Norte",
        "--admin-email",
        "Admin@Example.TEST",
        CREATE_TENANT="1",
        APP_ENV="development",
    )
    assert created.returncode == 0, created.stderr
    assert created.stderr == ""
    match = PASSWORD_LINE.search(created.stdout)
    assert match is not None
    password = match.group(1)
    assert len(password) >= 12
    assert created.stdout.count(password) == 1
    assert "Contraseña" in created.stdout and created.stdout.count("Contraseña") == 1

    with engine.connect() as conn:
        tenant = conn.execute(text("SELECT id, slug, name FROM tenants")).one()
        user = conn.execute(
            text("SELECT id, email_normalized, password_hash FROM users")
        ).one()
        membership = conn.execute(
            text("SELECT tenant_id, user_id, role FROM memberships")
        ).one()
    assert (tenant.slug, tenant.name) == ("acme", "Academia Norte")
    assert user.email_normalized == "admin@example.test"
    assert user.password_hash.startswith("$argon2id$")
    assert verify_password(user.password_hash, password)
    assert password not in user.password_hash
    assert (membership.tenant_id, membership.user_id, membership.role) == (
        tenant.id,
        user.id,
        "admin",
    )
    assert str(tenant.id) in created.stdout
    assert str(user.id) in created.stdout


@pytest.mark.parametrize(
    ("args", "env"),
    [
        (
            ("--slug", "acme", "--name", "Academia", "--admin-email", "a@b.test"),
            {"CREATE_TENANT": "0"},
        ),
        (
            ("--slug", "acme", "--name", "Academia", "--admin-email", "a@b.test"),
            {"CREATE_TENANT": "1", "APP_ENV": "production"},
        ),
        (
            ("--slug", "acme", "--name", "Academia", "--admin-email", "a@b.test"),
            {"CREATE_TENANT": "1", "APP_ENV": "prod"},
        ),
        (
            ("--slug", "A", "--name", "Academia", "--admin-email", "a@b.test"),
            {"CREATE_TENANT": "1"},
        ),
        (
            ("--slug", "Acme", "--name", "Academia", "--admin-email", "a@b.test"),
            {"CREATE_TENANT": "1"},
        ),
        (
            (
                "--slug",
                "acme_school",
                "--name",
                "Academia",
                "--admin-email",
                "a@b.test",
            ),
            {"CREATE_TENANT": "1"},
        ),
        (
            ("--slug", "a" * 64, "--name", "Academia", "--admin-email", "a@b.test"),
            {"CREATE_TENANT": "1"},
        ),
        (
            ("--slug", "acme", "--name", "", "--admin-email", "a@b.test"),
            {"CREATE_TENANT": "1"},
        ),
        (
            ("--slug", "acme", "--name", "Academia", "--admin-email", "not-an-email"),
            {"CREATE_TENANT": "1"},
        ),
        (
            (
                "--slug",
                "acme",
                "--name",
                "Academia",
                "--admin-email",
                "a" * 250 + "@b.test",
            ),
            {"CREATE_TENANT": "1"},
        ),
    ],
)
def test_cli_refuses_without_confirmation_production_or_valid_input(
    database, args, env
):
    engine, url = database
    result = _run(url, *args, **env)
    assert result.returncode != 0
    assert result.stdout == ""
    assert result.stderr != ""
    assert _scalar(engine, "SELECT count(*) FROM tenants") == 0
    assert _scalar(engine, "SELECT count(*) FROM users") == 0
    assert _scalar(engine, "SELECT count(*) FROM memberships") == 0


def test_cli_conflicts_leave_no_partial_rows(database):
    engine, url = database
    with engine.begin() as conn:
        conn.execute(
            text(
                "INSERT INTO tenants (id, slug, name) "
                "VALUES (gen_random_uuid(), 'acme', 'Existing')"
            )
        )
        conn.execute(
            text(
                "INSERT INTO users (id, email_normalized) "
                "VALUES (gen_random_uuid(), 'taken@example.test')"
            )
        )

    duplicate_slug = _run(
        url,
        "--slug",
        "acme",
        "--name",
        "Academia",
        "--admin-email",
        "new@example.test",
        CREATE_TENANT="1",
    )
    assert duplicate_slug.returncode != 0
    assert duplicate_slug.stdout == ""
    assert "acme" not in duplicate_slug.stdout
    assert _scalar(engine, "SELECT count(*) FROM tenants") == 1
    assert _scalar(engine, "SELECT count(*) FROM users") == 1
    assert _scalar(engine, "SELECT count(*) FROM memberships") == 0

    duplicate_email = _run(
        url,
        "--slug",
        "bravo",
        "--name",
        "Academia",
        "--admin-email",
        "taken@example.test",
        CREATE_TENANT="1",
    )
    assert duplicate_email.returncode != 0
    assert duplicate_email.stdout == ""
    assert _scalar(engine, "SELECT count(*) FROM tenants") == 1
    assert _scalar(engine, "SELECT count(*) FROM users") == 1
    assert _scalar(engine, "SELECT count(*) FROM memberships") == 0


@pytest.mark.parametrize("app_env", ["PROD", "Production"])
def test_cli_refuses_production_case_insensitively(database, app_env):
    engine, url = database
    result = _run(
        url,
        "--slug",
        "acme",
        "--name",
        "Academia",
        "--admin-email",
        "a@b.test",
        CREATE_TENANT="1",
        APP_ENV=app_env,
    )
    assert result.returncode != 0
    assert result.stdout == ""
    assert _scalar(engine, "SELECT count(*) FROM tenants") == 0
    assert _scalar(engine, "SELECT count(*) FROM users") == 0


def test_cli_allows_the_deliberate_production_bootstrap(database):
    engine, url = database
    result = _run(
        url,
        "--slug",
        "acme",
        "--name",
        "Academia",
        "--admin-email",
        "a@b.test",
        CREATE_TENANT="1",
        CREATE_TENANT_IN_PRODUCTION="1",
        APP_ENV="production",
    )
    assert result.returncode == 0, result.stderr
    assert _scalar(engine, "SELECT count(*) FROM tenants") == 1
    assert _scalar(engine, "SELECT count(*) FROM users") == 1
    assert _scalar(engine, "SELECT count(*) FROM memberships") == 1


def test_cli_accepts_slug_and_name_boundaries(database):
    engine, url = database
    result = _run(
        url,
        "--slug",
        "a" * 63,
        "--name",
        "a" * 200,
        "--admin-email",
        "edge@example.test",
        CREATE_TENANT="1",
    )
    assert result.returncode == 0, result.stderr
    assert _scalar(engine, "SELECT count(*) FROM tenants") == 1
    assert _scalar(engine, "SELECT count(*) FROM users") == 1
    assert _scalar(engine, "SELECT count(*) FROM memberships") == 1
