"""Operational surfaces: readiness probe, security headers and instrumentation.

``/health`` stays in :mod:`app.health` as a dependency-free liveness probe;
``/ready`` verifies PostgreSQL and never leaks driver errors. The API also
repeats nginx's security headers as defense in depth: JSON answers never need
to load resources, so their policy is ``default-src 'none'`` with
``frame-ancestors 'self'``.
"""

from fastapi import APIRouter, FastAPI, Request, Response
from fastapi.responses import JSONResponse
from sqlalchemy import text
from sqlalchemy.exc import SQLAlchemyError

from app.observability.clientip import request_scheme

ready_router = APIRouter(tags=["operations"])

READY = {"status": "ready", "checks": {"database": "ok"}}
NOT_READY = {"status": "not_ready", "checks": {"database": "unavailable"}}

BASELINE_HEADERS = {
    "X-Content-Type-Options": "nosniff",
    "Referrer-Policy": "no-referrer",
    "Permissions-Policy": "camera=(), microphone=(), geolocation=()",
}
JSON_CONTENT_SECURITY_POLICY = "default-src 'none'; frame-ancestors 'self'"
STRICT_TRANSPORT_SECURITY = "max-age=31536000; includeSubDomains"


def is_json(response: Response) -> bool:
    content_type = response.headers.get("content-type", "")
    media_type = content_type.split(";", 1)[0].strip().lower()
    return media_type == "application/json" or media_type.endswith("+json")


def install_security_headers(app: FastAPI) -> None:
    """Send the baseline headers on every API response.

    Registered after the access-log middleware so it stays outermost: error
    responses built inside that middleware (and ``X-Request-ID``) still pass
    through here. Assigning a header replaces it, so a response never carries
    two copies of the same line.
    """

    @app.middleware("http")
    async def security_headers(request: Request, call_next):  # type: ignore[no-untyped-def]
        response = await call_next(request)
        for name, value in BASELINE_HEADERS.items():
            response.headers[name] = value
        if is_json(response):
            response.headers["Content-Security-Policy"] = JSON_CONTENT_SECURITY_POLICY
        if request_scheme(request) == "https":
            response.headers["Strict-Transport-Security"] = STRICT_TRANSPORT_SECURITY
        return response


@ready_router.get("/ready", summary="Readiness including the database")
def ready(request: Request) -> JSONResponse:
    engine = request.app.state.auth_engine
    available = False
    if engine is not None:
        try:
            with engine.connect() as conn:
                available = conn.execute(text("SELECT 1")).scalar_one() == 1
        except SQLAlchemyError:
            available = False
    if available:
        return JSONResponse(READY)
    return JSONResponse(NOT_READY, status_code=503)


__all__ = [
    "BASELINE_HEADERS",
    "JSON_CONTENT_SECURITY_POLICY",
    "STRICT_TRANSPORT_SECURITY",
    "install_security_headers",
    "is_json",
    "ready_router",
]
