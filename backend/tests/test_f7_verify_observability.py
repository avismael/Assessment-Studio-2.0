"""Independent F7 probe: readiness, metrics and structured access logs.

Covers S4 and ADR-017 observability rules. Requires TEST_DATABASE_URL.
"""

import json
import logging
import re
from os import environ
from pathlib import Path
from uuid import UUID, uuid4

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import create_engine

from app.main import create_app
from app.observability.metrics import MAX_SERIES, Metrics

HEALTH = {"status": "ok"}
UUID_TEXT = "[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}"
UNAVAILABLE = {"status": "not_ready", "checks": {"database": "unavailable"}}


@pytest.fixture()
def live_engine():
    url = environ.get("TEST_DATABASE_URL")
    if not url:
        pytest.skip("Set TEST_DATABASE_URL to a disposable PostgreSQL database")
    from alembic import command
    from alembic.config import Config

    schema = f"f7probe_{uuid4().hex}"
    admin = create_engine(url, hide_parameters=True)
    engine = create_engine(
        url, hide_parameters=True, connect_args={"options": f"-csearch_path={schema}"}
    )
    with admin.begin() as conn:
        conn.exec_driver_sql(f"CREATE SCHEMA {schema}")
    config = Config(str(Path(__file__).resolve().parents[1] / "alembic.ini"))
    with engine.begin() as conn:
        config.attributes["connection"] = conn
        command.upgrade(config, "head")
    yield engine
    engine.dispose()
    with admin.begin() as conn:
        conn.exec_driver_sql(f"DROP SCHEMA {schema} CASCADE")
    admin.dispose()


def broken_engine():
    return create_engine(
        "postgresql+psycopg://probe:probe@127.0.0.1:1/absent",
        hide_parameters=True,
        connect_args={"connect_timeout": 2},
    )


def lines(records: list[logging.LogRecord]) -> list[dict]:
    return [json.loads(record.getMessage()) for record in records]


@pytest.fixture()
def captured():
    logger = logging.getLogger("assessment.access")
    records: list[logging.LogRecord] = []

    class Capture(logging.Handler):
        def emit(self, record):  # noqa: ANN001
            records.append(record)

    handler = Capture()
    logger.addHandler(handler)
    try:
        yield records
    finally:
        logger.removeHandler(handler)


def test_health_body_is_unchanged():
    client = TestClient(create_app())
    response = client.get("/health")
    assert response.status_code == 200
    assert response.json() == HEALTH


def test_ready_reports_live_database(live_engine):
    with TestClient(create_app(auth_engine=live_engine)) as client:
        response = client.get("/ready")
    assert response.status_code == 200
    assert response.json() == {"status": "ready", "checks": {"database": "ok"}}


def test_ready_returns_503_without_leaking_driver_detail():
    engine = broken_engine()
    try:
        with TestClient(create_app(auth_engine=engine)) as client:
            response = client.get("/ready")
    finally:
        engine.dispose()
    assert response.status_code == 503
    assert response.json() == UNAVAILABLE
    body = response.text.lower()
    for leak in (
        "psycopg",
        "postgresql",
        "traceback",
        "probe:probe",
        "connection refused",
    ):
        assert leak not in body


def test_ready_is_503_when_no_engine_is_configured(monkeypatch):
    monkeypatch.delenv("DATABASE_URL", raising=False)
    with TestClient(create_app()) as client:
        response = client.get("/ready")
    assert response.status_code == 503
    assert response.json() == UNAVAILABLE


def _prometheus_lines(text: str) -> list[tuple[str, dict[str, str], float]]:
    parsed = []
    for raw in text.splitlines():
        if not raw or raw.startswith("#"):
            continue
        match = re.fullmatch(r"([a-zA-Z_:][a-zA-Z0-9_:]*)(?:\{([^}]*)\})?\s+(\S+)", raw)
        assert match, f"not a Prometheus sample: {raw!r}"
        name, label_text, value = match.groups()
        labels = dict(
            (key, val)
            for key, val in re.findall(
                r'([a-zA-Z_][a-zA-Z0-9_]*)="([^"]*)"', label_text or ""
            )
        )
        parsed.append((name, labels, float(value)))
    return parsed


def test_metrics_exposes_required_series_with_bounded_labels(live_engine):
    with TestClient(create_app(auth_engine=live_engine)) as client:
        client.get("/health")
        response = client.get("/metrics")
    assert response.status_code == 200
    assert response.headers["content-type"].startswith("text/plain; version=0.0.4")
    text = response.text
    samples = _prometheus_lines(text)
    names = {name for name, _, _ in samples}
    for required in (
        "http_requests_total",
        "http_request_duration_seconds_sum",
        "http_request_duration_seconds_count",
        "websocket_connections",
        "ai_jobs_failed_total",
        "support_incidents_open",
    ):
        assert required in names, required
    allowed = {"method", "status", "status_class"}
    for name, labels, _ in samples:
        assert set(labels) <= allowed, (name, labels)
    lowered = text.lower()
    for forbidden in ("tenant", "nie", "user_id", "student", "request_id"):
        assert forbidden not in lowered
    assert not re.search(UUID_TEXT, text)
    # A numeric status is exported, not just the class.
    assert any(
        name == "http_requests_total" and labels.get("status") == "200"
        for name, labels, _ in samples
    )


def test_metrics_omits_storage_series_when_database_is_down():
    engine = broken_engine()
    try:
        with TestClient(create_app(auth_engine=engine)) as client:
            client.get("/health")
            response = client.get("/metrics")
    finally:
        engine.dispose()
    assert response.status_code == 200
    assert "ai_jobs_failed_total" not in response.text
    assert "support_incidents_open" not in response.text
    assert "http_requests_total" in response.text


def test_metrics_cardinality_is_bounded_and_overflows():
    metrics = Metrics()
    for method in ("GET", "POST", "PUT", "PATCH", "DELETE", "HEAD", "OPTIONS"):
        for status in range(100, 600):
            metrics.observe(method, status, 0.001)
    text = metrics.render()
    samples = [
        line for line in text.splitlines() if line.startswith("http_requests_total{")
    ]
    assert len(samples) <= MAX_SERIES + 1
    assert any('method="OTHER",status="other"' in line for line in samples)
    assert all("{" in line for line in samples)


def test_metrics_groups_unknown_methods():
    metrics = Metrics()
    metrics.observe("BREW", 200, 0.001)
    text = metrics.render()
    assert 'method="OTHER"' in text


def test_each_request_logs_one_json_line_with_real_status(captured):
    app = create_app()

    @app.get("/probe-forbidden")
    def forbidden():
        return {"detail": "no"}

    @app.get("/probe-explode")
    def explode():
        raise RuntimeError("boom-secret-payload")

    client = TestClient(app, raise_server_exceptions=False)
    client.get("/health")
    client.get("/probe-forbidden", headers={"X-Request-ID": str(uuid4())})
    client.get("/probe-explode")
    parsed = lines(captured)
    assert len(parsed) == 3, parsed
    assert [line["status"] for line in parsed] == [200, 200, 500]
    for line in parsed:
        assert set(line) == {"request_id", "method", "path", "status", "duration_ms"}
        assert isinstance(line["duration_ms"], (int, float))
        UUID(line["request_id"])


def test_request_id_is_accepted_only_when_a_uuid(captured):
    client = TestClient(create_app())
    good = "11111111-2222-4333-8444-555555555555"
    echoed = client.get("/health", headers={"X-Request-ID": good})
    assert echoed.headers["X-Request-ID"] == good
    bogus = client.get("/health", headers={"X-Request-ID": "not-a-uuid"})
    generated = bogus.headers["X-Request-ID"]
    UUID(generated)
    assert generated != "not-a-uuid"
    parsed = lines(captured)
    assert [line["request_id"] for line in parsed] == [good, generated]


def test_paths_are_normalized_and_payloads_never_logged(captured):
    client = TestClient(create_app())
    tenant = uuid4()
    client.get(f"/api/v1/tenants/{tenant}/groups/12345")
    client.post(
        "/api/v1/auth/login",
        json={"email": "a@b.test", "password": "super-secret-body"},
        headers={
            "Cookie": "staff_session=secret-cookie",
            "X-CSRF-Token": "secret-csrf",
        },
    )
    parsed = lines(captured)
    assert len(parsed) == 2
    first, second = parsed
    assert first["path"] == "/api/v1/tenants/{id}/groups/{id}"
    assert str(tenant) not in first["path"]
    assert second["path"] == "/api/v1/auth/login"
    joined = json.dumps(parsed)
    for secret in ("super-secret-body", "secret-cookie", "secret-csrf", "a@b.test"):
        assert secret not in joined
