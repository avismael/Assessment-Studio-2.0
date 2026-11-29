"""Shared fixture for the independent F4 verification probes."""

from contextlib import contextmanager
from os import environ
from pathlib import Path
from uuid import uuid4

import pytest
from alembic import command
from alembic.config import Config
from sqlalchemy import create_engine, text

API = "/api/v1"
ORIGIN = "https://demo.example.test"
PASSWORD = "synthetic verifier credential"


def database_url() -> str:
    url = environ.get("TEST_DATABASE_URL")
    if not url:
        pytest.skip("Set TEST_DATABASE_URL to a disposable PostgreSQL database")
    return url


@contextmanager
def environment(
    *, provider=None, timeout=1.0, quota=25, target="head", before_upgrade=None
):
    from app.auth.domain import hash_password
    from app.main import create_app

    url = database_url()
    schema = f"f4probe_{uuid4().hex}"
    admin_engine = create_engine(url, hide_parameters=True)
    engine = create_engine(
        url, hide_parameters=True, connect_args={"options": f"-csearch_path={schema}"}
    )
    with admin_engine.begin() as conn:
        conn.exec_driver_sql(f"CREATE SCHEMA {schema}")
    try:
        config = Config(str(Path(__file__).resolve().parent / "alembic.ini"))
        ids = {
            name: uuid4()
            for name in (
                "north",
                "south",
                "admin",
                "teacher",
                "teacher2",
                "director",
                "supervisor",
                "curator",
                "south_admin",
                "south_teacher",
                "math",
                "science",
            )
        }
        emails = {
            "admin": "vadmin@example.test",
            "teacher": "vteacher@example.test",
            "teacher2": "vteacher2@example.test",
            "director": "vdirector@example.test",
            "supervisor": "vsupervisor@example.test",
            "curator": "vcurator@example.test",
            "south_admin": "vsouth@example.test",
            "south_teacher": "vsouthteacher@example.test",
        }
        with engine.begin() as conn:
            config.attributes["connection"] = conn
            command.upgrade(config, target)
            if before_upgrade is not None:
                before_upgrade(conn, config)
            conn.execute(
                text(
                    "INSERT INTO tenants (id, slug, name) VALUES "
                    "(:north, 'vnorth', 'Verify North'), "
                    "(:south, 'vsouth', 'Verify South')"
                ),
                ids,
            )
            for key, email in emails.items():
                conn.execute(
                    text(
                        "INSERT INTO users (id, email_normalized, password_hash) "
                        "VALUES (:id, :email, :password)"
                    ),
                    {
                        "id": ids[key],
                        "email": email,
                        "password": hash_password(PASSWORD),
                    },
                )
            for key, tenant, role in (
                ("admin", "north", "admin"),
                ("teacher", "north", "teacher"),
                ("teacher2", "north", "teacher"),
                ("director", "north", "director"),
                ("supervisor", "north", "supervisor"),
                ("curator", "north", "curator"),
                ("south_admin", "south", "admin"),
                ("south_teacher", "south", "teacher"),
            ):
                conn.execute(
                    text(
                        "INSERT INTO memberships (id, tenant_id, user_id, role) "
                        "VALUES (gen_random_uuid(), :tenant, :user, :role)"
                    ),
                    {"tenant": ids[tenant], "user": ids[key], "role": role},
                )
            conn.execute(
                text(
                    "INSERT INTO subjects (id, tenant_id, code, name) VALUES "
                    "(:math, :north, 'MATH', 'Mathematics'), "
                    "(:science, :north, 'SCI', 'Science')"
                ),
                ids,
            )
        app = create_app(auth_engine=engine, auth_origin=ORIGIN)
        if provider is not None:
            app.state.ai_provider = provider
        app.state.ai_timeout_seconds = timeout
        app.state.ai_daily_job_quota = quota
        yield app, ids, emails, engine
    finally:
        engine.dispose()
        with admin_engine.begin() as conn:
            conn.exec_driver_sql(f"DROP SCHEMA {schema} CASCADE")
        admin_engine.dispose()


def login(client, email, tenant_id):
    response = client.post(
        f"{API}/auth/login",
        json={"email": email, "password": PASSWORD, "tenant_id": str(tenant_id)},
        headers={"Origin": ORIGIN},
    )
    assert response.status_code == 200, response.text
    return response.json()["csrf_token"]


def headers(csrf):
    return {"Origin": ORIGIN, "X-CSRF-Token": csrf}


def jobs_path(tenant_id):
    return f"{API}/tenants/{tenant_id}/ai/jobs"


def generation(count=2, **overrides):
    body = {
        "topic": "Fracciones equivalentes",
        "instructions": "Usa ejemplos sintéticos.",
        "level": "Básico",
        "bloom": "apply",
        "difficulty": 3,
        "count": count,
        "types": ["single_choice", "fill_blank"],
        "language": "es-SV",
        "points": "2.50",
    }
    body.update(overrides)
    return {"kind": "generate_items", "request": body}


def grading_request(**overrides):
    body = {
        "stem": "Resuelve 3/4 + 1/4",
        "criteria": [
            {
                "criterion_id": "c1",
                "description": "Identifica el procedimiento",
                "max_points": "4.00",
            },
            {
                "criterion_id": "c2",
                "description": "Explica el resultado",
                "max_points": "2.50",
            },
        ],
        "answer": "Respuesta desidentificada.",
    }
    body.update(overrides)
    return {"kind": "suggest_grade", "request": body}
