"""Real client resolution behind a trusted reverse proxy (S3).

In Compose the socket peer of every API request is the nginx container, so
rate limits keyed on ``request.client.host`` share one bucket for every user.
The tests below pin the contract from ADR-018: only when the direct peer is
listed in ``TRUSTED_PROXY_IPS`` is the first ``X-Forwarded-For`` hop trusted.
"""

from os import environ
from pathlib import Path
from uuid import uuid4

import pytest
from sqlalchemy import create_engine, text
from starlette.requests import Request

from app.observability.clientip import client_ip, request_scheme, trusted_proxies

PROXY = "10.20.30.40"
CLIENT = "203.0.113.10"
OTHER_CLIENT = "203.0.113.11"
ORIGIN = "https://demo.example.test"


def build(
    peer: str | None,
    *,
    forwarded: str | None = None,
    proto: str | None = None,
    scheme: str = "http",
) -> Request:
    headers = []
    if forwarded is not None:
        headers.append((b"x-forwarded-for", forwarded.encode()))
    if proto is not None:
        headers.append((b"x-forwarded-proto", proto.encode()))
    return Request(
        {
            "type": "http",
            "http_version": "1.1",
            "method": "GET",
            "scheme": scheme,
            "path": "/probe",
            "raw_path": b"/probe",
            "query_string": b"",
            "headers": headers,
            "client": (peer, 51234) if peer is not None else None,
            "server": ("testserver", 80),
            "root_path": "",
        }
    )


def test_no_proxy_is_trusted_without_configuration() -> None:
    assert trusted_proxies({}) == frozenset()
    request = build(PROXY, forwarded=CLIENT)
    assert client_ip(request, source={}) == PROXY


def test_trusted_proxy_uses_the_forwarded_client() -> None:
    source = {"TRUSTED_PROXY_IPS": PROXY}
    request = build(PROXY, forwarded=CLIENT)
    assert client_ip(request, source=source) == CLIENT


def test_untrusted_peer_ignores_the_forwarded_header() -> None:
    source = {"TRUSTED_PROXY_IPS": PROXY}
    request = build(CLIENT, forwarded=OTHER_CLIENT)
    assert client_ip(request, source=source) == CLIENT


def test_malformed_forwarded_values_fall_back_to_the_socket_peer() -> None:
    source = {"TRUSTED_PROXY_IPS": PROXY}
    for forwarded in ("not-an-ip", "203.0.113.10:8080", "999.1.1.1", "", " , "):
        request = build(PROXY, forwarded=forwarded)
        assert client_ip(request, source=source) == PROXY, forwarded


def test_only_the_first_forwarded_hop_is_used() -> None:
    source = {"TRUSTED_PROXY_IPS": PROXY}
    request = build(PROXY, forwarded=f"{CLIENT}, 198.51.100.7")
    assert client_ip(request, source=source) == CLIENT


def test_ipv6_peers_and_clients_are_supported() -> None:
    source = {"TRUSTED_PROXY_IPS": "2001:db8::9"}
    request = build("2001:db8::9", forwarded="2001:db8::10")
    assert client_ip(request, source=source) == "2001:db8::10"


def test_a_forwarded_header_never_creates_a_bucket_for_an_untrusted_peer() -> None:
    source = {"TRUSTED_PROXY_IPS": PROXY}
    peers = {
        client_ip(build(OTHER_CLIENT, forwarded=f"192.0.2.{index}"), source=source)
        for index in range(5)
    }
    assert peers == {OTHER_CLIENT}


def test_trusted_proxy_entries_are_exact_addresses_without_cidr() -> None:
    source = {"TRUSTED_PROXY_IPS": f" {PROXY} , not-an-ip, 10.20.30.0/24 ,"}
    assert trusted_proxies(source) == frozenset({PROXY})
    nearby = build("10.20.30.41", forwarded=CLIENT)
    assert client_ip(nearby, source=source) == "10.20.30.41"


def test_a_missing_socket_peer_stays_unknown() -> None:
    source = {"TRUSTED_PROXY_IPS": PROXY}
    request = build(None, forwarded=CLIENT)
    assert client_ip(request, source=source) == "unknown"


def test_request_scheme_respects_the_forwarded_proto_of_a_trusted_proxy() -> None:
    source = {"TRUSTED_PROXY_IPS": PROXY}
    trusted = build(PROXY, proto="https", scheme="http")
    assert request_scheme(trusted, source=source) == "https"


def test_request_scheme_ignores_untrusted_or_invalid_forwarded_proto() -> None:
    source = {"TRUSTED_PROXY_IPS": PROXY}
    untrusted = build(CLIENT, proto="https", scheme="http")
    invalid = build(PROXY, proto="ftp", scheme="http")
    assert request_scheme(untrusted, source=source) == "http"
    assert request_scheme(invalid, source=source) == "http"


@pytest.fixture(scope="module")
def database_engine():
    url = environ.get("TEST_DATABASE_URL")
    if not url:
        pytest.skip("Set TEST_DATABASE_URL to a disposable PostgreSQL database")
    from alembic import command
    from alembic.config import Config

    schema = f"client_ip_{uuid4().hex}"
    admin_engine = create_engine(url, hide_parameters=True)
    engine = create_engine(
        url, hide_parameters=True, connect_args={"options": f"-csearch_path={schema}"}
    )
    with admin_engine.begin() as conn:
        conn.exec_driver_sql(f"CREATE SCHEMA {schema}")
    try:
        config = Config(str(Path(__file__).resolve().parents[1] / "alembic.ini"))
        with engine.begin() as conn:
            config.attributes["connection"] = conn
            command.upgrade(config, "head")
        yield engine
    finally:
        engine.dispose()
        with admin_engine.begin() as conn:
            conn.exec_driver_sql(f"DROP SCHEMA {schema} CASCADE")
        admin_engine.dispose()


@pytest.fixture
def staff(database_engine, monkeypatch):
    from fastapi.testclient import TestClient

    from app.auth.domain import hash_password
    from app.main import create_app

    ids = dict(user=uuid4(), member=uuid4(), tenant=uuid4())
    with database_engine.begin() as conn:
        conn.execute(
            text(
                "INSERT INTO tenants (id, slug, name) VALUES (:tenant, 'north', 'North')"
            ),
            ids,
        )
        conn.execute(
            text(
                "INSERT INTO users (id, email_normalized, password_hash) "
                "VALUES (:user, 'teacher@example.test', :password)"
            ),
            {**ids, "password": hash_password("synthetic test credential")},
        )
        conn.execute(
            text(
                "INSERT INTO memberships (id, tenant_id, user_id, role) "
                "VALUES (:member, :tenant, :user, 'teacher')"
            ),
            ids,
        )
    monkeypatch.setenv("TRUSTED_PROXY_IPS", PROXY)
    with TestClient(
        create_app(auth_engine=database_engine, auth_origin=ORIGIN),
        base_url=ORIGIN,
        client=(PROXY, 50000),
    ) as client:
        yield client, ids


def login(client, ids, forwarded: str):
    return client.post(
        "/api/v1/auth/login",
        json={
            "email": "missing@example.test",
            "password": "synthetic wrong credential",
            "tenant_id": str(ids["tenant"]),
        },
        headers={"Origin": ORIGIN, "X-Forwarded-For": forwarded},
    )


def test_staff_login_limits_are_per_client_behind_the_trusted_proxy(staff) -> None:
    client, ids = staff
    for _ in range(10):
        assert login(client, ids, CLIENT).status_code == 401
    assert login(client, ids, CLIENT).status_code == 429
    separate = login(client, ids, OTHER_CLIENT)
    assert separate.status_code == 401
    assert separate.json()["code"] == "invalid_credentials"


def student_access(client, forwarded: str):
    return client.post(
        "/api/v1/student/access",
        json={
            "tenant_slug": "missing",
            "assignment_code": "A1",
            "nie": "00123",
            "pin": "123456",
        },
        headers={"X-Forwarded-For": forwarded},
    )


def test_student_access_limits_are_per_client_behind_the_trusted_proxy(
    database_engine, monkeypatch
) -> None:
    from fastapi.testclient import TestClient

    from app.main import create_app

    monkeypatch.setenv("TRUSTED_PROXY_IPS", PROXY)
    with TestClient(
        create_app(auth_engine=database_engine), base_url=ORIGIN, client=(PROXY, 50000)
    ) as client:
        for _ in range(10):
            assert student_access(client, "192.0.2.10").status_code == 401
        limited = student_access(client, "192.0.2.10")
        assert limited.status_code == 429
        assert limited.json()["code"] == "access_limited"
        assert student_access(client, "192.0.2.11").status_code == 401


def test_forwarded_headers_from_an_untrusted_peer_share_one_bucket(
    database_engine, monkeypatch
) -> None:
    from fastapi.testclient import TestClient

    from app.main import create_app

    monkeypatch.delenv("TRUSTED_PROXY_IPS", raising=False)
    with TestClient(
        create_app(auth_engine=database_engine),
        base_url=ORIGIN,
        client=(OTHER_CLIENT, 50000),
    ) as client:
        for index in range(10):
            assert student_access(client, f"198.51.100.{index}").status_code == 401
        assert student_access(client, "198.51.100.200").status_code == 429


def test_staff_login_limits_still_key_on_the_socket_peer_by_default(
    database_engine, monkeypatch
) -> None:
    # Previous behaviour must hold: without TRUSTED_PROXY_IPS the forwarded
    # header is ignored and one socket peer still shares a single bucket.
    from fastapi.testclient import TestClient

    from app.main import create_app

    monkeypatch.delenv("TRUSTED_PROXY_IPS", raising=False)
    with TestClient(
        create_app(auth_engine=database_engine, auth_origin=ORIGIN),
        base_url=ORIGIN,
        client=("192.0.2.77", 50001),
    ) as client:
        for index in range(10):
            assert (
                login(client, {"tenant": uuid4()}, f"198.51.100.{index}").status_code
                == 401
            )
        assert login(client, {"tenant": uuid4()}, "198.51.100.200").status_code == 429
