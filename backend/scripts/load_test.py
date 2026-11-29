"""Reproducible synthetic load probe for a running Assessment Studio instance.

Creates ``--students`` synthetic students through the public API, then runs the
access -> attempt -> autosave -> submit flow. It refuses production-looking
targets, never reads or writes real data, and prints measured numbers as JSON.

    uv run --locked python scripts/load_test.py \
        --base-url http://127.0.0.1:8000 \
        --origin http://127.0.0.1:8000 \
        --tenant-slug demo-north \
        --assignment-code F2DEMO26 \
        --staff-email docente@demo.test \
        --students 50 --concurrency 10

The staff password is read from ``LOAD_TEST_STAFF_PASSWORD`` so it never
appears in the process list. Access sessions are acquired at the server's own
rate limit (ten per minute per peer); only the attempt flow is measured.

Requires the dev dependencies (``httpx``) and a disposable database seeded with
``scripts/seed_demo.py``. Measured numbers are local numbers, not capacity
claims: 100 and 350 users require an authorized staging environment.
"""

import argparse
import asyncio
import json
import sys
from dataclasses import dataclass, field
from datetime import UTC, datetime
from ipaddress import ip_address
from math import ceil
from os import environ
from time import perf_counter
from typing import Any
from urllib.parse import urlparse
from uuid import uuid4

import httpx

API = "/api/v1"
MAX_STUDENTS = 1000
MAX_CONCURRENCY = 100
PASSWORD_ENV = "LOAD_TEST_STAFF_PASSWORD"
STAFF_COOKIE = "__Host-staff_session"
STUDENT_COOKIE = "__Host-student_session"


class LoadError(RuntimeError):
    """A setup problem that must stop the run before any measurement."""


@dataclass
class Stats:
    access_seconds: float = 0.0
    measured: list[float] = field(default_factory=list)
    flows: list[float] = field(default_factory=list)
    errors: list[dict[str, Any]] = field(default_factory=list)
    rate_limited: int = 0
    requests: int = 0

    def record(self, phase: str, status: int, seconds: float) -> None:
        self.requests += 1
        self.measured.append(seconds * 1000)
        if status >= 400:
            self.errors.append({"phase": phase, "status": status})

    def summary(self) -> list[dict[str, Any]]:
        counts: dict[tuple[str, int], int] = {}
        for error in self.errors:
            key = (error["phase"], error["status"])
            counts[key] = counts.get(key, 0) + 1
        return [
            {"phase": phase, "status": status, "count": count}
            for (phase, status), count in sorted(counts.items())
        ]


def percentile(values: list[float], fraction: float) -> float | None:
    if not values:
        return None
    ordered = sorted(values)
    index = min(len(ordered) - 1, max(0, ceil(fraction * len(ordered)) - 1))
    return round(ordered[index], 3)


def latency(values: list[float]) -> dict[str, float | None]:
    return {
        "p50": percentile(values, 0.50),
        "p95": percentile(values, 0.95),
        "p99": percentile(values, 0.99),
        "max": round(max(values), 3) if values else None,
    }


def ensure_safe_target(base_url: str, allow_nonlocal: bool) -> str:
    parsed = urlparse(base_url)
    host = (parsed.hostname or "").lower()
    if parsed.scheme not in {"http", "https"} or not host:
        raise LoadError("Base URL must be an absolute http(s) URL.")
    if environ.get("APP_ENV", "development").lower() in {"production", "prod"}:
        raise LoadError("Refusing to run with APP_ENV=production.")
    if "prod" in host or "prod" in base_url.lower():
        raise LoadError("Refusing to run against a production-looking host.")
    if host in {"localhost", "127.0.0.1", "::1"} or host.endswith(
        (".test", ".local", ".internal")
    ):
        return host
    try:
        address = ip_address(host)
    except ValueError:
        address = None
    if address is not None and (address.is_loopback or address.is_private):
        return host
    if not allow_nonlocal:
        raise LoadError(
            "Refusing a non-local host; pass --allow-nonlocal only for an "
            "authorized staging environment."
        )
    return host


def parse_args(argv: list[str] | None = None) -> argparse.Namespace:
    parser = argparse.ArgumentParser(description="Synthetic load probe.")
    parser.add_argument("--base-url", required=True)
    parser.add_argument("--origin", default=None)
    parser.add_argument("--tenant-slug", required=True)
    parser.add_argument("--staff-tenant-id", required=True)
    parser.add_argument("--assignment-code", required=True)
    parser.add_argument("--staff-email", required=True)
    parser.add_argument(
        "--students", type=int, default=50, help="1 to 1000 synthetic students."
    )
    parser.add_argument("--concurrency", type=int, default=10)
    parser.add_argument("--run-tag", default=None)
    parser.add_argument("--allow-nonlocal", action="store_true")
    parser.add_argument("--output", default=None)
    return parser.parse_args(argv)


def synthetic_students(run_tag: str, count: int) -> list[tuple[str, str, str]]:
    return [
        (f"LT{run_tag}{index:05d}", "Carga", f"Estudiante {index:03d}")
        for index in range(1, count + 1)
    ]


class Probe:
    def __init__(self, args: argparse.Namespace, origin: str, stats: Stats) -> None:
        self.args = args
        self.origin = origin
        self.stats = stats
        self.client = httpx.AsyncClient(
            base_url=args.base_url, timeout=60, follow_redirects=False
        )
        self.csrf = ""
        self.cookie = ""
        self.tenant_id = ""
        self.assignment: dict[str, Any] = {}
        self.students: list[tuple[str, str, str]] = []
        self.sessions: list[tuple[str, str, str, httpx.AsyncClient]] = []

    async def request(
        self,
        phase: str,
        method: str,
        url: str,
        *,
        client: httpx.AsyncClient | None = None,
        headers: dict[str, str] | None = None,
        count: bool = True,
        **kwargs: Any,
    ) -> httpx.Response:
        started = perf_counter()
        try:
            response = await (client or self.client).request(
                method, url, headers=headers, **kwargs
            )
        except httpx.HTTPError as error:
            if count:
                self.stats.record(phase, 599, perf_counter() - started)
            raise LoadError(f"{phase} failed: {type(error).__name__}") from error
        if count:
            self.stats.record(phase, response.status_code, perf_counter() - started)
        return response

    def staff_headers(self, csrf: str, *, write: bool) -> dict[str, str]:
        headers = {"Origin": self.origin}
        if write:
            headers["X-CSRF-Token"] = csrf
        if self.cookie:
            # Session cookies are Secure; over plain loopback the probe
            # forwards them explicitly, exactly as an HTTPS browser would.
            headers["Cookie"] = f"{STAFF_COOKIE}={self.cookie}"
        return headers

    async def login(self) -> None:
        password = environ.get(PASSWORD_ENV)
        if not password:
            raise LoadError(f"Set {PASSWORD_ENV} with the synthetic staff password.")
        tenants = await self.request(
            "login",
            "POST",
            f"{API}/auth/login",
            headers={"Origin": self.origin},
            json={
                "email": self.args.staff_email,
                "password": password,
                "tenant_id": self.args.staff_tenant_id,
            },
        )
        if tenants.status_code != 200:
            raise LoadError(f"Staff login failed with {tenants.status_code}.")
        body = tenants.json()
        self.csrf = body["csrf_token"]
        self.tenant_id = body["tenant_id"]
        self.cookie = tenants.cookies.get(STAFF_COOKIE, "")

    async def prepare(self) -> None:
        listing = await self.request(
            "setup",
            "GET",
            f"{API}/tenants/{self.tenant_id}/assignments",
            headers=self.staff_headers(self.csrf, write=False),
        )
        if listing.status_code != 200:
            raise LoadError(f"Assignment listing failed with {listing.status_code}.")
        match = [
            row for row in listing.json() if row["code"] == self.args.assignment_code
        ]
        if len(match) != 1:
            raise LoadError("Assignment code must match exactly one assignment.")
        self.assignment = match[0]

        roster = "\n".join(
            [
                "nie,first_name,last_name",
                *(f"{nie},{first},{last}" for nie, first, last in self.students),
            ]
        )
        imported = await self.request(
            "setup",
            "POST",
            f"{API}/tenants/{self.tenant_id}/groups/"
            f"{self.assignment['group_id']}/imports?mode=confirm",
            headers={
                **self.staff_headers(self.csrf, write=True),
                "Content-Type": "text/csv",
            },
            content=roster.encode(),
        )
        if imported.status_code != 200:
            raise LoadError(f"Roster import failed with {imported.status_code}.")
        pins = await self.request(
            "setup",
            "POST",
            f"{API}/tenants/{self.tenant_id}/assignments/{self.assignment['id']}/pins",
            headers=self.staff_headers(self.csrf, write=True),
        )
        if pins.status_code != 200:
            raise LoadError(f"PIN rotation failed with {pins.status_code}.")
        by_nie = {row["external_id"]: row["pin"] for row in pins.json()}
        self.sessions = [
            (
                nie,
                by_nie[nie],
                httpx.AsyncClient(base_url=self.args.base_url, timeout=60),
            )
            for nie, _, _ in self.students
            if nie in by_nie
        ]
        if len(self.sessions) != len(self.students):
            raise LoadError("Every synthetic student must receive a PIN.")

    async def open_session(
        self, nie: str, pin: str, client: httpx.AsyncClient
    ) -> tuple[str, str]:
        delay = 1.0
        while True:
            started = perf_counter()
            # Access retries caused by the per-peer rate limit are reported as
            # rate_limited, not as flow errors that would inflate error_rate.
            response = await self.request(
                "access",
                "POST",
                f"{API}/student/access",
                client=client,
                headers={"Origin": self.origin},
                json={
                    "tenant_slug": self.args.tenant_slug,
                    "assignment_code": self.args.assignment_code,
                    "nie": nie,
                    "pin": pin,
                },
                count=False,
            )
            if response.status_code == 200:
                self.stats.record("access", 200, perf_counter() - started)
                return (
                    response.json()["csrf_token"],
                    response.cookies.get(STUDENT_COOKIE, ""),
                )
            if response.status_code == 429:
                self.stats.rate_limited += 1
                wait = float(response.headers.get("Retry-After", delay))
                await asyncio.sleep(max(1.0, min(wait, 120.0)))
                delay = min(delay * 2, 120.0)
                continue
            self.stats.record("access", response.status_code, perf_counter() - started)
            raise LoadError(f"Student access failed with {response.status_code}.")

    async def run_student(
        self,
        csrf: str,
        cookie: str,
        client: httpx.AsyncClient,
        semaphore: asyncio.Semaphore,
    ) -> None:
        async with semaphore:
            started = perf_counter()
            headers = {
                "Origin": self.origin,
                "X-CSRF-Token": csrf,
                "Cookie": f"{STUDENT_COOKIE}={cookie}",
            }
            started_attempt = await self.request(
                "attempt",
                "POST",
                f"{API}/student/attempts",
                client=client,
                headers=headers,
            )
            if started_attempt.status_code != 200:
                return
            attempt = started_attempt.json()
            attempt_id = attempt["attempt_id"]
            # Autosave twice per item: the first write has no revision and the
            # second one sends the revision the server just returned.
            for item in attempt["items"]:
                revision: int | None = None
                for _ in range(2):
                    saved = await self.request(
                        "autosave",
                        "PUT",
                        f"{API}/student/attempts/{attempt_id}/answers/"
                        f"{item['item_id']}",
                        client=client,
                        headers=headers,
                        json={
                            "response": {"value": "load-test"},
                            "expected_revision": revision,
                        },
                    )
                    if saved.status_code != 200:
                        break
                    revision = saved.json()["revision"]
            await self.request(
                "submit",
                "POST",
                f"{API}/student/attempts/{attempt_id}/submit",
                client=client,
                headers={**headers, "Idempotency-Key": uuid4().hex},
                content=b"{}",
            )
            self.stats.flows.append(round((perf_counter() - started) * 1000, 3))

    async def run(self) -> dict[str, Any]:
        started_at = datetime.now(UTC)
        started = perf_counter()
        await self.login()
        self.students = synthetic_students(
            self.args.run_tag or f"{int(started_at.timestamp()):010d}",
            self.args.students,
        )
        await self.prepare()
        try:
            setup_seconds = perf_counter() - started
            access_started = perf_counter()
            sessions = []
            for nie, pin, client in self.sessions:
                session = await self.open_session(nie, pin, client)
                sessions.append((session[0], session[1], client))
            self.stats.access_seconds = perf_counter() - access_started
            semaphore = asyncio.Semaphore(self.args.concurrency)
            flow_started = perf_counter()
            await asyncio.gather(
                *(
                    self.run_student(csrf, cookie, client, semaphore)
                    for csrf, cookie, client in sessions
                )
            )
            flow_seconds = perf_counter() - flow_started
        finally:
            for _, _, client in self.sessions:
                await client.aclose()
            await self.client.aclose()
        return report(
            self,
            started_at=started_at,
            setup_seconds=setup_seconds,
            flow_seconds=flow_seconds,
            total_seconds=perf_counter() - started,
        )


def report(
    probe: Probe,
    *,
    started_at: datetime,
    setup_seconds: float,
    flow_seconds: float,
    total_seconds: float,
) -> dict[str, Any]:
    stats = probe.stats
    measured = stats.measured
    failures = stats.summary()
    return {
        "environment": {
            "base_url": probe.args.base_url,
            "origin": probe.origin,
            "tenant_slug": probe.args.tenant_slug,
            "assignment_code": probe.args.assignment_code,
            "students": probe.args.students,
            "concurrency": probe.args.concurrency,
            "run_tag": probe.args.run_tag,
            "kind": "local synthetic probe; not a capacity claim",
        },
        "started_at": started_at.isoformat(),
        "finished_at": datetime.now(UTC).isoformat(),
        "setup_seconds": round(setup_seconds, 3),
        "access_seconds": round(stats.access_seconds, 3),
        "flow_seconds": round(flow_seconds, 3),
        "duration_seconds": round(total_seconds, 3),
        "requests": {
            "total": stats.requests,
            "measured": len(measured),
            "errors": len(stats.errors),
            "rate_limited": stats.rate_limited,
        },
        "error_rate": (
            None if not measured else round(len(stats.errors) / len(measured), 6)
        ),
        "throughput_requests_per_second": (
            None if not flow_seconds else round(len(measured) / flow_seconds, 3)
        ),
        "latency_ms": latency(measured),
        "student_flow_ms": latency(stats.flows),
        "completed_students": len(stats.flows),
        "failures": failures,
        "notes": [
            "Student access is rate limited per peer address; sessions are "
            "acquired before the measured flow and the wait is reported in "
            "access_seconds.",
            "100 and 350 users require an authorized staging environment and a "
            "baseline measured there; this run is local evidence only.",
        ],
    }


async def main(argv: list[str] | None = None) -> int:
    args = parse_args(argv)
    try:
        if not 1 <= args.students <= MAX_STUDENTS:
            raise LoadError(f"--students must be between 1 and {MAX_STUDENTS}.")
        if not 1 <= args.concurrency <= MAX_CONCURRENCY:
            raise LoadError(f"--concurrency must be between 1 and {MAX_CONCURRENCY}.")
        ensure_safe_target(args.base_url, args.allow_nonlocal)
        if args.staff_tenant_id is None:
            raise LoadError("--staff-tenant-id is required.")
        probe = Probe(args, args.origin or args.base_url, Stats())
        payload = await probe.run()
    except LoadError as error:
        print(json.dumps({"error": str(error)}), file=sys.stderr)
        return 2
    rendered = json.dumps(payload, indent=2, sort_keys=True)
    print(rendered)
    if args.output:
        with open(args.output, "w", encoding="utf-8") as handle:
            handle.write(rendered + "\n")
    return 1 if payload["requests"]["errors"] else 0


if __name__ == "__main__":
    raise SystemExit(asyncio.run(main()))
