"""Bounded Prometheus metrics for the operational surface.

Labels are deliberately coarse: method, numeric status, status class and a
single overflow bucket. Paths, tenants, users, NIE values and query strings are
never labels, so no request identifier can increase cardinality.
"""

from collections import Counter, defaultdict
from threading import Lock
from typing import Any

from fastapi import APIRouter, Request, Response
from sqlalchemy import text
from sqlalchemy.engine import Engine
from sqlalchemy.exc import SQLAlchemyError

MAX_SERIES = 200
OTHER = "OTHER"
OTHER_STATUS = "other"
CONTENT_TYPE = "text/plain; version=0.0.4; charset=utf-8"

_METHODS = frozenset({"GET", "POST", "PUT", "PATCH", "DELETE", "HEAD", "OPTIONS"})

router = APIRouter(tags=["operations"])


def _method(value: str) -> str:
    candidate = value.upper() if isinstance(value, str) else ""
    return candidate if candidate in _METHODS else OTHER


def _status(value: Any) -> str:
    try:
        code = int(value)
    except TypeError, ValueError:
        return OTHER_STATUS
    return str(code) if 100 <= code <= 599 else OTHER_STATUS


def _status_class(status: str) -> str:
    return f"{status[0]}xx" if status != OTHER_STATUS else OTHER_STATUS


class Metrics:
    """Process-local counters exported by ``GET /metrics``."""

    def __init__(self) -> None:
        self._lock = Lock()
        self._requests: Counter[tuple[str, str]] = Counter()
        self._durations: dict[tuple[str, str], list[float]] = defaultdict(
            lambda: [0.0, 0.0]
        )

    def observe(self, method: str, status: Any, duration_seconds: float) -> None:
        name = _method(method)
        code = _status(status)
        series = (name, code)
        with self._lock:
            if series not in self._requests and len(self._requests) >= MAX_SERIES:
                series = (OTHER, OTHER_STATUS)
            self._requests[series] += 1
            bucket = (series[0], _status_class(series[1]))
            totals = self._durations[bucket]
            totals[0] += max(0.0, float(duration_seconds))
            totals[1] += 1.0

    def render(
        self, database: dict[str, int] | None = None, websockets: int = 0
    ) -> str:
        with self._lock:
            requests = sorted(self._requests.items())
            durations = sorted(self._durations.items())
        lines = [
            "# HELP http_requests_total Total HTTP responses by method and status.",
            "# TYPE http_requests_total counter",
        ]
        lines += [
            f'http_requests_total{{method="{method}",status="{status}"}} {count}'
            for (method, status), count in requests
        ]
        lines += [
            "# HELP http_request_duration_seconds Response latency by method and "
            "status class.",
            "# TYPE http_request_duration_seconds summary",
        ]
        for (method, status_class), (total, count) in durations:
            labels = f'method="{method}",status_class="{status_class}"'
            lines.append(f"http_request_duration_seconds_sum{{{labels}}} {total:.6f}")
            lines.append(
                f"http_request_duration_seconds_count{{{labels}}} {int(count)}"
            )
        lines += [
            "# HELP websocket_connections Active WebSocket connections.",
            "# TYPE websocket_connections gauge",
            f"websocket_connections {websockets}",
        ]
        if database is not None:
            lines += [
                "# HELP ai_jobs_failed_total Failed AI jobs recorded in storage.",
                "# TYPE ai_jobs_failed_total counter",
                f"ai_jobs_failed_total {database.get('ai_jobs_failed', 0)}",
                "# HELP support_incidents_open Open support incidents.",
                "# TYPE support_incidents_open gauge",
                f"support_incidents_open {database.get('support_incidents_open', 0)}",
            ]
        return "\n".join(lines) + "\n"


def websocket_connections(hub: Any) -> int:
    """Count subscribers through the hub's internal map.

    The support hub exposes no public counter and F7 does not extend its
    contract, so the gauge snapshots the process-local subscriber map.
    """

    subscribers = getattr(hub, "_subscribers", None)
    if not isinstance(subscribers, dict):
        return 0
    return sum(len(group) for group in list(subscribers.values()))


def database_counts(engine: Engine | None) -> dict[str, int] | None:
    """Read storage-derived gauges without leaking errors into the response."""

    if engine is None:
        return None
    try:
        with engine.connect() as conn:
            failed = conn.scalar(
                text("SELECT count(*) FROM ai_jobs WHERE status = 'failed'")
            )
            open_incidents = conn.scalar(
                text("SELECT count(*) FROM incidents WHERE state = 'open'")
            )
    except SQLAlchemyError:
        return None
    return {
        "ai_jobs_failed": int(failed or 0),
        "support_incidents_open": int(open_incidents or 0),
    }


@router.get("/metrics", summary="Prometheus metrics")
def metrics(request: Request) -> Response:
    state = request.app.state
    database = database_counts(state.auth_engine)
    return Response(
        state.metrics.render(database, websocket_connections(state.support_hub)),
        media_type=CONTENT_TYPE,
    )
