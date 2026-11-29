"""Security headers on every API response (S2, defense in depth).

nginx stays authoritative for static assets; the API repeats the main headers
for its own responses so a JSON answer can never be sniffed, framed by a third
party or loaded with external resources. HSTS is only sent when the request is
HTTPS, including the scheme a trusted proxy reports.
"""

from uuid import uuid4

import pytest
from fastapi.testclient import TestClient

from app.main import create_app

ORIGIN = "https://demo.example.test"
PROXY = "10.20.30.40"
CSP = "default-src 'none'; frame-ancestors 'self'"
HSTS = "max-age=31536000; includeSubDomains"


@pytest.fixture
def https_client():
    with TestClient(create_app(auth_origin=ORIGIN), base_url=ORIGIN) as client:
        yield client


@pytest.fixture
def http_client():
    with TestClient(
        create_app(auth_origin=ORIGIN), base_url="http://internal.test"
    ) as client:
        yield client


def assert_common(response) -> None:
    assert response.headers["x-content-type-options"] == "nosniff"
    assert response.headers["referrer-policy"] == "no-referrer"
    assert response.headers["permissions-policy"] == (
        "camera=(), microphone=(), geolocation=()"
    )


def test_headers_are_present_on_a_successful_response(https_client) -> None:
    response = https_client.get("/health")
    assert response.status_code == 200
    assert_common(response)
    assert response.headers["content-security-policy"] == CSP
    assert response.headers["strict-transport-security"] == HSTS


def test_headers_are_present_on_an_error_response(https_client) -> None:
    response = https_client.get(f"/api/v1/missing/{uuid4()}")
    assert response.status_code == 404
    assert_common(response)
    assert response.headers["content-security-policy"] == CSP
    assert response.headers["strict-transport-security"] == HSTS


def test_headers_are_present_on_a_staff_error_response(https_client) -> None:
    invalid = https_client.get("/api/v1/auth/me")
    assert invalid.status_code == 401
    assert invalid.json()["code"] == "invalid_session"
    assert_common(invalid)
    assert invalid.headers["content-security-policy"] == CSP
    assert invalid.headers["cache-control"] == "no-store"

    unavailable = https_client.get(
        "/api/v1/auth/me",
        headers={"Cookie": f"__Host-staff_session={'a' * 43}"},
    )
    assert unavailable.status_code == 503
    assert unavailable.json()["code"] == "staff_unavailable"
    assert_common(unavailable)
    assert unavailable.headers["content-security-policy"] == CSP


def test_hsts_is_absent_for_a_plain_http_request(http_client) -> None:
    response = http_client.get("/health")
    assert response.status_code == 200
    assert_common(response)
    assert "strict-transport-security" not in response.headers


def test_hsts_follows_the_forwarded_proto_of_a_trusted_proxy(monkeypatch) -> None:
    monkeypatch.setenv("TRUSTED_PROXY_IPS", PROXY)
    with TestClient(
        create_app(auth_origin=ORIGIN),
        base_url="http://internal.test",
        client=(PROXY, 1),
    ) as client:
        response = client.get("/health", headers={"X-Forwarded-Proto": "https"})
    assert response.headers["strict-transport-security"] == HSTS


def test_hsts_ignores_the_forwarded_proto_of_an_untrusted_peer(monkeypatch) -> None:
    monkeypatch.delenv("TRUSTED_PROXY_IPS", raising=False)
    with TestClient(
        create_app(auth_origin=ORIGIN),
        base_url="http://internal.test",
        client=("192.0.2.99", 1),
    ) as client:
        response = client.get("/health", headers={"X-Forwarded-Proto": "https"})
    assert "strict-transport-security" not in response.headers


def test_headers_are_never_sent_twice(https_client) -> None:
    for path in ("/health", "/api/v1/auth/me", f"/api/v1/missing/{uuid4()}"):
        response = https_client.get(path)
        for name in (
            "x-content-type-options",
            "referrer-policy",
            "permissions-policy",
            "content-security-policy",
            "strict-transport-security",
            "x-request-id",
        ):
            assert len(response.headers.get_list(name)) == 1, (path, name)


def test_request_id_is_still_echoed(https_client) -> None:
    identifier = str(uuid4())
    response = https_client.get("/health", headers={"X-Request-ID": identifier})
    assert response.headers["x-request-id"] == identifier
    assert_common(response)


def test_json_responses_only_carry_a_resource_free_content_policy(
    https_client,
) -> None:
    metrics = https_client.get("/metrics")
    assert metrics.status_code == 200
    assert_common(metrics)
    assert "content-security-policy" not in metrics.headers
    assert https_client.get("/health").headers["content-security-policy"] == CSP


def test_operational_endpoints_keep_working(https_client) -> None:
    assert https_client.get("/health").json() == {"status": "ok"}
    assert https_client.get("/ready").status_code == 503
    assert "http_requests_total" in https_client.get("/metrics").text
