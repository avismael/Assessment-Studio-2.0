"""Structured access logs with a correlation id and no request payloads.

Each HTTP request produces exactly one JSON line with ``request_id``, method,
normalized path, status and duration. Bodies, cookies, credentials, headers and
query strings are never logged, and identifier segments are collapsed so log
lines stay free of tenant, user and NIE data.
"""

import json
import logging
import re
import sys
from time import perf_counter
from typing import Any
from uuid import UUID, uuid4

from fastapi import FastAPI, Request
from fastapi.responses import JSONResponse

REQUEST_ID_HEADER = "X-Request-ID"
LOGGER_NAME = "assessment.access"
MAX_PATH_LENGTH = 200

_UUID_TEXT = re.compile(
    r"^[0-9a-fA-F]{8}-[0-9a-fA-F]{4}-[0-9a-fA-F]{4}-[0-9a-fA-F]{4}-[0-9a-fA-F]{12}$"
)
_LONG_HEX = re.compile(r"^[0-9a-fA-F]{24,}$")

_LOGGER = logging.getLogger(LOGGER_NAME)
_LOGGER.setLevel(logging.INFO)
_LOGGER.propagate = False


def access_logger() -> logging.Logger:
    if not _LOGGER.handlers:
        handler = logging.StreamHandler(stream=sys.stdout)
        handler.setFormatter(logging.Formatter("%(message)s"))
        _LOGGER.addHandler(handler)
    return _LOGGER


def request_id(inbound: str | None) -> str:
    """Accept an inbound UUID correlation id, otherwise generate one."""

    if inbound:
        try:
            return str(UUID(inbound.strip()))
        except ValueError:
            pass
    return str(uuid4())


def normalize_path(path: str) -> str:
    """Collapse identifier segments and drop the query string."""

    segments = []
    for segment in (path or "/").split("?", 1)[0].split("/"):
        if (
            _UUID_TEXT.fullmatch(segment)
            or _LONG_HEX.fullmatch(segment)
            or (segment.isdigit() and segment != "")
        ):
            segments.append("{id}")
        else:
            segments.append(segment)
    normalized = "/".join(segments)[:MAX_PATH_LENGTH]
    return normalized or "/"


def access_log(**line: Any) -> None:
    access_logger().info(json.dumps(line, separators=(",", ":"), sort_keys=True))


def install(app: FastAPI) -> None:
    """Register the request middleware that logs, counts and correlates."""

    @app.middleware("http")
    async def observe(request: Request, call_next):  # type: ignore[no-untyped-def]
        identifier = request_id(request.headers.get(REQUEST_ID_HEADER))
        request.state.request_id = identifier
        started = perf_counter()
        try:
            response = await call_next(request)
        except Exception:  # noqa: BLE001 - log, correlate and answer
            # ``error`` is only used to keep the traceback out of the log line.
            elapsed = perf_counter() - started
            _record(app, request, 500, elapsed)
            access_log(
                request_id=identifier,
                method=request.method,
                path=normalize_path(request.url.path),
                status=500,
                duration_ms=round(elapsed * 1000, 3),
            )
            failure = JSONResponse(
                {"code": "internal_error", "message": "Internal server error"},
                status_code=500,
            )
            failure.headers[REQUEST_ID_HEADER] = identifier
            return failure
        elapsed = perf_counter() - started
        response.headers[REQUEST_ID_HEADER] = identifier
        _record(app, request, response.status_code, elapsed)
        access_log(
            request_id=identifier,
            method=request.method,
            path=normalize_path(request.url.path),
            status=response.status_code,
            duration_ms=round(elapsed * 1000, 3),
        )
        return response


def _record(app: FastAPI, request: Request, status: int, elapsed: float) -> None:
    metrics = getattr(app.state, "metrics", None)
    if metrics is not None:
        metrics.observe(request.method, status, elapsed)
