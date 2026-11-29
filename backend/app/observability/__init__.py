"""Operational surfaces: readiness probe and request instrumentation.

``/health`` stays in :mod:`app.health` as a dependency-free liveness probe;
``/ready`` verifies PostgreSQL and never leaks driver errors.
"""

from fastapi import APIRouter, Request
from fastapi.responses import JSONResponse
from sqlalchemy import text
from sqlalchemy.exc import SQLAlchemyError

ready_router = APIRouter(tags=["operations"])

READY = {"status": "ready", "checks": {"database": "ok"}}
NOT_READY = {"status": "not_ready", "checks": {"database": "unavailable"}}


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


__all__ = ["ready_router"]
