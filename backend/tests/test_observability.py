"""Operational surfaces: readiness, Prometheus metrics and access logs."""

import json
import logging
import re
from contextlib import contextmanager
from os import environ
from pathlib import Path
from uuid import uuid4

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import create_engine

from app.main import create_app

ORIGIN = "https://demo.example.test"
UUID_IN_TEXT = re.compile(
    r"[0-9a-fA-F]{8}-[0-9a-fA-F]{4}-[0-9a-fA-F]{4}-[0-9a-fA-F]{4}-[0-9a-fA-F]{12}"
)


@pytest.fixture(scope="module")
def database_engine():
    url = environ.get("TEST_DATABASE_URL")
    if not url:
        pytest.skip("Set TEST_DATABASE_URL to a disposable PostgreSQL database")
    from alembic import command
    from alembic.config import Config

    schema = f"observability_{uuid4().hex}"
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
def app():
    return create_app(auth_origin=ORIGIN)


@pytest.fixture
def database_app(database_engine):
    return create_app(auth_engine=database_engine, auth_origin=ORIGIN)


@pytest.fixture
def client(app):
    with TestClient(app) as value:
        yield value


@pytest.fixture
def database_client(database_app):
    with TestClient(database_app) as value:
        yield value


def access_logger() -> logging.Logger:
    from app.observability.logging import access_logger as resolve

    return resolve()


@contextmanager
def captured_access_log():
    records: list[logging.LogRecord] = []
    handler = logging.Handler()
    handler.emit = records.append
    logger = access_logger()
    logger.addHandler(handler)
    try:
        yield records
    finally:
        logger.removeHandler(handler)


def single_line(records: list[logging.LogRecord]) -> dict:
    assert len(records) == 1, [record.getMessage() for record in records]
    return json.loads(records[0].getMessage())


def test_health_stays_liveness_without_dependencies(client) -> None:
    response = client.get("/health")
    assert response.status_code == 200
    assert response.json() == {"status": "ok"}


def test_ready_reports_the_database(database_client) -> None:
    response = database_client.get("/ready")
    assert response.status_code == 200
    assert response.headers["content-type"] == "application/json"
    assert response.json() == {"status": "ready", "checks": {"database": "ok"}}


def test_ready_is_503_when_the_database_is_unreachable() -> None:
    # A disposed engine reconnects on the next checkout, so the honest failure
    # path is a real refused connection: port 1 has no listener on loopback.
    engine = create_engine(
        "postgresql+psycopg://postgres:synthetic@127.0.0.1:1/assessment",
        connect_args={"connect_timeout": 1},
        hide_parameters=True,
    )
    app = create_app(auth_engine=engine, auth_origin=ORIGIN)
    try:
        with TestClient(app) as client:
            response = client.get("/ready")
    finally:
        engine.dispose()
    assert response.status_code == 503
    assert response.json() == {
        "status": "not_ready",
        "checks": {"database": "unavailable"},
    }
    assert "password" not in response.text
    assert "127.0.0.1" not in response.text


def test_ready_without_a_configured_engine_is_not_ready(client) -> None:
    response = client.get("/ready")
    assert response.status_code == 503
    assert response.json() == {
        "status": "not_ready",
        "checks": {"database": "unavailable"},
    }


def test_metrics_text_shape(database_client) -> None:
    assert database_client.get("/health").status_code == 200
    assert database_client.get("/health").status_code == 200
    response = database_client.get("/metrics")
    assert response.status_code == 200
    assert response.headers["content-type"].startswith("text/plain")
    body = response.text
    assert "# TYPE http_requests_total counter" in body
    assert "# TYPE http_request_duration_seconds summary" in body
    assert "# TYPE websocket_connections gauge" in body
    assert 'http_requests_total{method="GET",status="200"} 2' in body
    assert (
        'http_request_duration_seconds_count{method="GET",status_class="2xx"} 2' in body
    )
    assert re.search(
        r'http_request_duration_seconds_sum\{method="GET",status_class="2xx"\} '
        r"\d+\.\d{6}",
        body,
    )
    assert "websocket_connections 0" in body
    assert "ai_jobs_failed_total 0" in body
    assert "support_incidents_open 0" in body


def test_metrics_never_use_paths_or_identifiers(client) -> None:
    tenant = str(uuid4())
    for _ in range(5):
        client.get(f"/api/v1/tenants/{tenant}/classroom/status?nie=00123")
    body = client.get("/metrics").text
    assert tenant not in body
    assert "00123" not in body
    assert "classroom" not in body
    assert "path" not in body
    for line in body.splitlines():
        if line.startswith("http_requests_total{"):
            assert set(re.findall(r"(\w+)=", line)) == {"method", "status"}


def test_metrics_fold_overflow_into_bounded_series() -> None:
    from app.observability.metrics import MAX_SERIES, Metrics

    metrics = Metrics()
    for status in range(100, 600):
        metrics.observe("GET", status, 0.001)
    lines = [
        line
        for line in metrics.render().splitlines()
        if line.startswith("http_requests_total{")
    ]
    assert len(lines) <= MAX_SERIES + 1
    assert 'http_requests_total{method="OTHER",status="other"}' in metrics.render()


def test_access_log_is_one_bounded_json_line(client) -> None:
    with captured_access_log() as records:
        response = client.get("/health")
    assert response.status_code == 200
    line = single_line(records)
    assert set(line) == {"request_id", "method", "path", "status", "duration_ms"}
    assert line["method"] == "GET"
    assert line["path"] == "/health"
    assert line["status"] == 200
    assert isinstance(line["duration_ms"], float | int)
    assert line["duration_ms"] >= 0
    uuid4_value = line["request_id"]
    assert uuid4_value == response.headers["X-Request-ID"]


def test_access_log_normalizes_paths_and_drops_query_strings(client) -> None:
    tenant = uuid4()
    with captured_access_log() as records:
        client.get(
            f"/api/v1/tenants/{tenant}/classroom/status?nie=00123&pin=secret-pin"
        )
    line = single_line(records)
    assert line["path"] == "/api/v1/tenants/{id}/classroom/status"
    assert str(tenant) not in json.dumps(line)
    assert "00123" not in json.dumps(line)
    assert "secret-pin" not in json.dumps(line)


def test_access_log_never_contains_payloads_credentials_or_headers(client) -> None:
    secret = "synthetic-nie-00123-secret-pin"
    with captured_access_log() as records:
        client.put(
            f"/api/v1/attempts/{uuid4()}/answers?nie={secret}",
            json={"response": {"option_id": secret}, "nie": secret},
            headers={
                "Cookie": f"__Host-staff_session={secret}",
                "Authorization": f"Bearer {secret}",
                "X-CSRF-Token": secret,
            },
        )
    line = single_line(records)
    serialized = json.dumps(line)
    assert secret not in serialized
    assert "Cookie" not in serialized
    assert "Authorization" not in serialized


def test_inbound_request_id_is_propagated(client) -> None:
    identifier = str(uuid4())
    with captured_access_log() as records:
        response = client.get("/health", headers={"X-Request-ID": identifier})
    assert response.headers["X-Request-ID"] == identifier
    assert single_line(records)["request_id"] == identifier


def test_invalid_request_id_is_replaced_with_a_generated_uuid(client) -> None:
    with captured_access_log() as records:
        response = client.get("/health", headers={"X-Request-ID": "not-a-uuid"})
    generated = response.headers["X-Request-ID"]
    assert generated != "not-a-uuid"
    assert UUID_IN_TEXT.fullmatch(generated)
    assert single_line(records)["request_id"] == generated


def test_request_id_is_a_uuid_when_absent(client) -> None:
    response = client.get("/health")
    assert UUID_IN_TEXT.fullmatch(response.headers["X-Request-ID"])
