from os import environ
from pathlib import Path
from unittest.mock import Mock
from uuid import uuid4

import psycopg
import pytest
from alembic import command
from alembic.config import Config
from fastapi.testclient import TestClient
from sqlalchemy import create_engine, text
from sqlalchemy.exc import OperationalError

AUTH = "/api/v1/auth"
ORIGIN = "https://demo.example.test"
PASSWORD = "synthetic test credential"


@pytest.fixture
def staff():
    url = environ.get("TEST_DATABASE_URL")
    if not url:
        pytest.skip("Set TEST_DATABASE_URL to a disposable PostgreSQL database")

    from app.auth.domain import hash_password
    from app.main import create_app

    schema = f"auth_test_{uuid4().hex}"
    admin = create_engine(url, hide_parameters=True)
    engine = create_engine(
        url, hide_parameters=True, connect_args={"options": f"-csearch_path={schema}"}
    )
    with admin.begin() as conn:
        conn.exec_driver_sql(f"CREATE SCHEMA {schema}")
    try:
        config = Config(str(Path(__file__).resolve().parents[1] / "alembic.ini"))
        with engine.begin() as conn:
            config.attributes["connection"] = conn
            command.upgrade(config, "head")
            ids = dict(user=uuid4(), member=uuid4(), north=uuid4(), south=uuid4())
            conn.execute(
                text(
                    "INSERT INTO tenants (id, slug, name) VALUES (:north, 'north', 'North'), (:south, 'south', 'South')"
                ),
                ids,
            )
            conn.execute(
                text(
                    "INSERT INTO users (id, email_normalized, password_hash) VALUES (:user, 'teacher@example.test', :password)"
                ),
                {**ids, "password": hash_password(PASSWORD)},
            )
            conn.execute(
                text(
                    "INSERT INTO memberships (id, tenant_id, user_id, role) VALUES (:member, :north, :user, 'teacher')"
                ),
                ids,
            )
        with TestClient(
            create_app(auth_engine=engine, auth_origin=ORIGIN), base_url=ORIGIN
        ) as client:
            yield client, ids, engine
    finally:
        engine.dispose()
        with admin.begin() as conn:
            conn.exec_driver_sql(f"DROP SCHEMA {schema} CASCADE")
        admin.dispose()


def login(client, ids, **overrides):
    payload = {
        "email": "teacher@example.test",
        "password": PASSWORD,
        "tenant_id": str(ids["north"]),
    }
    return client.post(
        f"{AUTH}/login", json=payload | overrides, headers={"Origin": ORIGIN}
    )


@pytest.mark.parametrize(
    ("database_url", "driver_expected"),
    [
        ("postgresql://localhost/staff", False),
        ("not-a-database-url", False),
        ("postgresql+psycopg://localhost:oops/staff", False),
        ("postgresql+psycopg://localhost:5432/staff", True),
    ],
)
def test_staff_database_configuration_does_not_disable_health(
    monkeypatch, database_url, driver_expected
):
    from app.auth import store
    from app.main import create_app

    monkeypatch.setenv("DATABASE_URL", database_url)
    connect = Mock(side_effect=psycopg.OperationalError("synthetic driver detail"))
    write = Mock(wraps=store.consume_login_attempt)
    monkeypatch.setattr(psycopg, "connect", connect)
    monkeypatch.setattr(store, "consume_login_attempt", write)
    with TestClient(create_app(auth_origin=ORIGIN), base_url=ORIGIN) as client:
        health = client.get("/health")
        connect.assert_not_called()
        result = login(client, {"north": uuid4()})

    if driver_expected:
        assert connect.call_count == 1
        assert connect.call_args.kwargs["dbname"] == "staff"
        assert connect.call_args.kwargs["port"] == 5432
    else:
        connect.assert_not_called()
        write.assert_not_called()
    assert health.status_code == 200
    assert health.headers["Content-Type"] == "application/json"
    assert health.content == b'{"status":"ok"}'
    assert result.status_code == 503
    assert result.headers["Cache-Control"] == "no-store"
    assert "Set-Cookie" not in result.headers
    assert result.json() == {
        "code": "staff_unavailable",
        "message": "Staff authentication unavailable",
        "request_id": None,
        "details": None,
    }


def test_login_errors_are_generic_and_rate_limited(staff):
    client, ids, engine = staff
    invalid_password = login(client, ids, password="wrong")
    unknown_user = login(client, ids, email="missing@example.test")
    other_tenant = login(client, ids, tenant_id=str(ids["south"]))
    assert {
        invalid_password.status_code,
        unknown_user.status_code,
        other_tenant.status_code,
    } == {401}
    assert invalid_password.json() == unknown_user.json() == other_tenant.json()
    for _ in range(7):
        assert login(client, ids, password="wrong").status_code == 401
    limited = login(client, ids)
    assert limited.status_code == 429
    assert int(limited.headers["Retry-After"]) > 0
    with engine.connect() as conn:
        assert conn.scalar(text("SELECT count(*) FROM staff_sessions")) == 0


def test_login_logout_and_csrf(staff):
    client, ids, engine = staff
    assert client.get(f"{AUTH}/me").status_code == 401
    response = login(client, ids)
    assert response.status_code == 200
    cookie = response.headers["Set-Cookie"]
    assert all(
        flag in cookie.lower() for flag in ("secure", "httponly", "samesite=strict")
    )
    assert response.headers["Cache-Control"] == "no-store"
    session_cookie = client.cookies["__Host-staff_session"]
    assert client.get(f"{AUTH}/me").json() == response.json()
    assert client.post(f"{AUTH}/logout", headers={"Origin": ORIGIN}).status_code == 403
    assert client.get(f"{AUTH}/me").status_code == 200
    logout = client.post(
        f"{AUTH}/logout",
        headers={"Origin": ORIGIN, "X-CSRF-Token": response.json()["csrf_token"]},
    )
    assert logout.status_code == 204
    assert (
        client.get(
            f"{AUTH}/me", headers={"Cookie": f"__Host-staff_session={session_cookie}"}
        ).status_code
        == 401
    )
    with engine.connect() as conn:
        assert conn.scalar(text("SELECT revoked_at FROM staff_sessions")) is not None


def test_tenant_boundary_and_membership_revocation(staff):
    client, ids, engine = staff
    assert login(client, ids).status_code == 200
    allowed = client.get(f"/api/v1/tenants/{ids['north']}/permissions")
    assert allowed.status_code == 200
    assert allowed.json() == {"tenant_id": str(ids["north"]), "roles": ["teacher"]}
    denied = client.get(f"/api/v1/tenants/{ids['south']}/permissions")
    missing = client.get(f"/api/v1/tenants/{uuid4()}/permissions")
    assert denied.status_code == missing.status_code == 404
    assert denied.json() == missing.json()
    with engine.begin() as conn:
        conn.execute(text("DELETE FROM memberships WHERE id = :member"), ids)
    assert client.get(f"{AUTH}/me").status_code == 401


def test_staff_session_endpoint_denies_missing_credentials():
    from app.main import app

    with TestClient(app, base_url=ORIGIN) as client:
        assert client.get(f"{AUTH}/me").status_code == 401


def protected_state(engine):
    with engine.connect() as conn:
        return tuple(
            (table, conn.execute(text(f"SELECT * FROM {table} ORDER BY 1")).all())
            for table in ("staff_sessions", "users", "tenants", "memberships")
        )


def test_origin_and_invalid_login_never_change_protected_state(staff):
    client, ids, engine = staff
    before = protected_state(engine)
    payload = dict(
        email="teacher@example.test",
        password="synthetic test credential",
        tenant_id=str(ids["north"]),
    )
    for origin in (None, "https://other.example.test", "null"):
        result = client.post(
            f"{AUTH}/login",
            json=payload,
            headers={} if origin is None else {"Origin": origin},
        )
        assert result.status_code == 403
        assert protected_state(engine) == before
    for payload_override in (
        {"password": "wrong"},
        {"email": "unknown@example.test"},
        {"tenant_id": str(ids["south"])},
    ):
        assert login(client, ids, **payload_override).status_code == 401
        assert protected_state(engine) == before
    invalid = client.post(
        f"{AUTH}/login",
        json=payload | {"tenant_id": "PRIVATE-SENTINEL"},
        headers={"Origin": ORIGIN},
    )
    assert invalid.status_code == 422
    assert "PRIVATE-SENTINEL" not in invalid.text
    assert protected_state(engine) == before


def test_csrf_and_multi_membership_scope(staff):
    client, ids, engine = staff
    with engine.begin() as conn:
        conn.execute(
            text(
                "INSERT INTO memberships(id,user_id,tenant_id,role) VALUES(:id,:user,:south,'admin')"
            ),
            dict(ids, id=uuid4()),
        )
    response = login(client, ids)
    assert response.status_code == 200
    assert response.json()["roles"] == ["teacher"]
    before = protected_state(engine)
    for headers in (
        {"Origin": ORIGIN},
        {"Origin": ORIGIN, "X-CSRF-Token": "invalid"},
        {
            "Origin": "https://other.example.test",
            "X-CSRF-Token": response.json()["csrf_token"],
        },
    ):
        assert client.post(f"{AUTH}/logout", headers=headers).status_code == 403
        assert protected_state(engine) == before
    for tenant in (ids["south"], uuid4()):
        assert client.get(f"/api/v1/tenants/{tenant}/permissions").status_code == 404
        assert protected_state(engine) == before


@pytest.mark.parametrize(
    "mutation",
    [
        "UPDATE staff_sessions SET created_at=now()-interval '9 hours', expires_at=now()-interval '1 second'",
        "UPDATE staff_sessions SET revoked_at=now()",
        "UPDATE users SET status='disabled'",
        "UPDATE tenants SET status='suspended' WHERE slug='north'",
        "DELETE FROM memberships WHERE role='teacher'",
    ],
)
def test_expiry_and_current_authorization_fail_closed(staff, mutation):
    client, ids, engine = staff
    assert login(client, ids).status_code == 200
    with engine.begin() as conn:
        conn.execute(text(mutation))
    before = protected_state(engine)
    assert client.get(f"{AUTH}/me").status_code == 401
    assert client.get(f"/api/v1/tenants/{ids['north']}/permissions").status_code == 401
    assert protected_state(engine) == before


def test_database_error_is_sanitized(staff, monkeypatch):
    from app.auth import store

    client, ids, engine = staff

    def failed(*args):
        raise OperationalError(
            "PRIVATE-SQL-SENTINEL",
            {"secret": "PRIVATE-PARAM-SENTINEL"},
            Exception("PRIVATE-DRIVER-SENTINEL"),
        )

    before = protected_state(engine)
    monkeypatch.setattr(store, "credentials", failed)
    result = login(client, ids)
    assert result.status_code == 503
    assert "PRIVATE" not in result.text
    assert result.headers["Cache-Control"] == "no-store"
    assert protected_state(engine) == before


def test_new_login_rotates_old_session(staff):
    client, ids, engine = staff
    assert login(client, ids).status_code == 200
    old = client.cookies["__Host-staff_session"]
    assert login(client, ids).status_code == 200
    assert client.cookies["__Host-staff_session"] != old
    assert (
        client.get(
            f"{AUTH}/me", headers={"Cookie": f"__Host-staff_session={old}"}
        ).status_code
        == 401
    )
