"""Persistence for AI jobs, candidates and the daily tenant quota."""

import json
from dataclasses import dataclass
from datetime import datetime
from typing import Any
from uuid import UUID

from sqlalchemy import text
from sqlalchemy.engine import Connection


@dataclass(frozen=True)
class Job:
    id: UUID
    kind: str
    status: str
    actor_user_id: UUID
    request: dict
    result: dict | None
    error_code: str | None
    attempts: int
    latency_ms: int | None
    correlation_id: UUID
    created_at: datetime
    started_at: datetime | None
    finished_at: datetime | None


@dataclass(frozen=True)
class Candidate:
    id: UUID
    job_id: UUID
    position: int
    payload: dict
    status: str
    edited: bool
    question_id: UUID | None
    question_version_id: UUID | None
    decided_by: UUID | None
    decided_at: datetime | None
    rationale: str | None
    created_at: datetime


@dataclass(frozen=True)
class TenantSettings:
    """The stored per-tenant AI preferences; ``None`` means inherit."""

    provider: str | None
    daily_job_quota: int | None
    updated_by: UUID
    updated_at: datetime


_SETTINGS_COLUMNS = "provider, daily_job_quota, updated_by, updated_at"


_JOB_COLUMNS = """
    id, kind, status, actor_user_id, request, result, error_code, attempts,
    latency_ms, correlation_id, created_at, started_at, finished_at
"""

_CANDIDATE_COLUMNS = """
    id, job_id, position, payload, status, edited, question_id,
    question_version_id, decided_by, decided_at, rationale, created_at
"""


def _job(row) -> Job:
    return Job(
        id=row[0],
        kind=row[1],
        status=row[2],
        actor_user_id=row[3],
        request=row[4],
        result=row[5],
        error_code=row[6],
        attempts=row[7],
        latency_ms=row[8],
        correlation_id=row[9],
        created_at=row[10],
        started_at=row[11],
        finished_at=row[12],
    )


def _candidate(row) -> Candidate:
    return Candidate(
        id=row[0],
        job_id=row[1],
        position=row[2],
        payload=row[3],
        status=row[4],
        edited=row[5],
        question_id=row[6],
        question_version_id=row[7],
        decided_by=row[8],
        decided_at=row[9],
        rationale=row[10],
        created_at=row[11],
    )


def _settings(row) -> TenantSettings:
    return TenantSettings(
        provider=row[0],
        daily_job_quota=row[1],
        updated_by=row[2],
        updated_at=row[3],
    )


def ai_settings(conn: Connection, tenant_id: UUID) -> TenantSettings | None:
    """Return the tenant's stored preferences, or ``None`` when it inherits."""
    row = conn.execute(
        text(f"""
            SELECT {_SETTINGS_COLUMNS}
            FROM ai_settings
            WHERE tenant_id = :tenant
        """),
        {"tenant": tenant_id},
    ).one_or_none()
    return _settings(row) if row else None


def save_ai_settings(
    conn: Connection,
    tenant_id: UUID,
    provider: str | None,
    daily_job_quota: int | None,
    updated_by: UUID,
) -> TenantSettings:
    """Insert or replace the tenant's preferences and record who changed them."""
    row = conn.execute(
        text(f"""
            INSERT INTO ai_settings AS settings
                (tenant_id, provider, daily_job_quota, updated_by)
            VALUES
                (:tenant, :provider, :quota, :actor)
            ON CONFLICT ON CONSTRAINT pk_ai_settings DO UPDATE
            SET provider = EXCLUDED.provider,
                daily_job_quota = EXCLUDED.daily_job_quota,
                updated_by = EXCLUDED.updated_by,
                updated_at = now()
            RETURNING {_SETTINGS_COLUMNS}
        """),
        {
            "tenant": tenant_id,
            "provider": provider,
            "quota": daily_job_quota,
            "actor": updated_by,
        },
    ).one()
    return _settings(row)


def used_today(conn: Connection, tenant_id: UUID) -> int:
    """Jobs already reserved for the tenant in the current UTC day."""
    jobs = conn.scalar(
        text("""
            SELECT jobs
            FROM ai_quota_usage
            WHERE tenant_id = :tenant
              AND day = (now() AT TIME ZONE 'utc')::date
        """),
        {"tenant": tenant_id},
    )
    return int(jobs or 0)


def create_job(
    conn: Connection,
    tenant_id: UUID,
    actor_user_id: UUID,
    kind: str,
    request: dict[str, Any],
    correlation_id: UUID,
) -> Job:
    row = conn.execute(
        text(f"""
            INSERT INTO ai_jobs
                (id, tenant_id, kind, status, actor_user_id, request,
                 correlation_id)
            VALUES
                (gen_random_uuid(), :tenant, :kind, 'queued', :actor,
                 CAST(:request AS jsonb), :correlation)
            RETURNING {_JOB_COLUMNS}
        """),
        {
            "tenant": tenant_id,
            "actor": actor_user_id,
            "kind": kind,
            "request": json.dumps(request, separators=(",", ":")),
            "correlation": correlation_id,
        },
    ).one()
    return _job(row)


def job(
    conn: Connection, tenant_id: UUID, job_id: UUID, *, lock: bool = False
) -> Job | None:
    row = conn.execute(
        text(f"""
            SELECT {_JOB_COLUMNS}
            FROM ai_jobs
            WHERE tenant_id = :tenant AND id = :job
            {"FOR UPDATE" if lock else ""}
        """),
        {"tenant": tenant_id, "job": job_id},
    ).one_or_none()
    return _job(row) if row else None


def jobs(
    conn: Connection,
    tenant_id: UUID,
    *,
    kind: str | None = None,
    status: str | None = None,
    actor_user_id: UUID | None = None,
    limit: int = 50,
) -> list[Job]:
    rows = conn.execute(
        text(f"""
            SELECT {_JOB_COLUMNS}
            FROM ai_jobs
            WHERE tenant_id = :tenant
              AND (CAST(:kind AS text) IS NULL OR kind = CAST(:kind AS text))
              AND (CAST(:status AS text) IS NULL OR status = CAST(:status AS text))
              AND (
                  CAST(:actor AS uuid) IS NULL
                  OR actor_user_id = CAST(:actor AS uuid)
              )
            ORDER BY created_at DESC, id DESC
            LIMIT :limit
        """),
        {
            "tenant": tenant_id,
            "kind": kind,
            "status": status,
            "actor": actor_user_id,
            "limit": limit,
        },
    )
    return [_job(row) for row in rows]


def mark_running(conn: Connection, tenant_id: UUID, job_id: UUID) -> bool:
    return (
        conn.execute(
            text("""
                UPDATE ai_jobs
                SET status = 'running', started_at = now()
                WHERE tenant_id = :tenant AND id = :job AND status = 'queued'
            """),
            {"tenant": tenant_id, "job": job_id},
        ).rowcount
        == 1
    )


def finish_succeeded(
    conn: Connection,
    tenant_id: UUID,
    job_id: UUID,
    result: dict[str, Any],
    latency_ms: int,
) -> bool:
    return (
        conn.execute(
            text("""
                UPDATE ai_jobs
                SET status = 'succeeded',
                    result = CAST(:result AS jsonb),
                    latency_ms = :latency,
                    finished_at = now()
                WHERE tenant_id = :tenant AND id = :job AND status = 'running'
            """),
            {
                "tenant": tenant_id,
                "job": job_id,
                "result": json.dumps(result, separators=(",", ":")),
                "latency": latency_ms,
            },
        ).rowcount
        == 1
    )


def finish_failed(
    conn: Connection,
    tenant_id: UUID,
    job_id: UUID,
    error_code: str,
    latency_ms: int,
) -> bool:
    return (
        conn.execute(
            text("""
                UPDATE ai_jobs
                SET status = 'failed',
                    error_code = :error,
                    latency_ms = :latency,
                    finished_at = now()
                WHERE tenant_id = :tenant AND id = :job AND status = 'running'
            """),
            {
                "tenant": tenant_id,
                "job": job_id,
                "error": error_code,
                "latency": latency_ms,
            },
        ).rowcount
        == 1
    )


def cancel_job(conn: Connection, tenant_id: UUID, job_id: UUID) -> bool:
    return (
        conn.execute(
            text("""
                UPDATE ai_jobs
                SET status = 'cancelled', finished_at = now()
                WHERE tenant_id = :tenant AND id = :job
                  AND status IN ('queued', 'running')
            """),
            {"tenant": tenant_id, "job": job_id},
        ).rowcount
        == 1
    )


def next_quota_reset(conn: Connection) -> int:
    """Seconds until the tenant's UTC quota day resets."""
    return int(
        conn.scalar(
            text("""
                SELECT greatest(
                    1,
                    ceil(
                        extract(
                            epoch FROM (
                                date_trunc('day', now() AT TIME ZONE 'utc')
                                + interval '1 day'
                                - (now() AT TIME ZONE 'utc')
                            )
                        )
                    )
                )::int
            """)
        )
    )


def consume_quota(conn: Connection, tenant_id: UUID, limit: int) -> int | None:
    """Reserve one job for the tenant's UTC day; return retry seconds when full."""
    row = conn.execute(
        text("""
            INSERT INTO ai_quota_usage AS usage (tenant_id, day, jobs)
            VALUES (:tenant, (now() AT TIME ZONE 'utc')::date, 1)
            ON CONFLICT ON CONSTRAINT pk_ai_quota_usage DO UPDATE
            SET jobs = usage.jobs + 1
            WHERE usage.jobs < :limit
            RETURNING jobs
        """),
        {"tenant": tenant_id, "limit": limit},
    ).one_or_none()
    if row is not None:
        return None
    return next_quota_reset(conn)


def insert_candidates(
    conn: Connection,
    tenant_id: UUID,
    job_id: UUID,
    payloads: list[dict[str, Any]],
) -> list[Candidate]:
    created: list[Candidate] = []
    for position, payload in enumerate(payloads):
        row = conn.execute(
            text(f"""
                INSERT INTO ai_candidates
                    (id, tenant_id, job_id, position, payload)
                VALUES
                    (gen_random_uuid(), :tenant, :job, :position,
                     CAST(:payload AS jsonb))
                RETURNING {_CANDIDATE_COLUMNS}
            """),
            {
                "tenant": tenant_id,
                "job": job_id,
                "position": position,
                "payload": json.dumps(payload, separators=(",", ":")),
            },
        ).one()
        created.append(_candidate(row))
    return created


def candidates(conn: Connection, tenant_id: UUID, job_id: UUID) -> list[Candidate]:
    rows = conn.execute(
        text(f"""
            SELECT {_CANDIDATE_COLUMNS}
            FROM ai_candidates
            WHERE tenant_id = :tenant AND job_id = :job
            ORDER BY position, id
        """),
        {"tenant": tenant_id, "job": job_id},
    )
    return [_candidate(row) for row in rows]


def candidate(
    conn: Connection, tenant_id: UUID, candidate_id: UUID
) -> Candidate | None:
    row = conn.execute(
        text(f"""
            SELECT {_CANDIDATE_COLUMNS}
            FROM ai_candidates
            WHERE tenant_id = :tenant AND id = :candidate
        """),
        {"tenant": tenant_id, "candidate": candidate_id},
    ).one_or_none()
    return _candidate(row) if row else None


def set_candidate_payload(
    conn: Connection,
    tenant_id: UUID,
    candidate_id: UUID,
    payload: dict[str, Any],
) -> Candidate | None:
    row = conn.execute(
        text(f"""
            UPDATE ai_candidates
            SET payload = CAST(:payload AS jsonb), edited = true
            WHERE tenant_id = :tenant AND id = :candidate
              AND status = 'proposed'
            RETURNING {_CANDIDATE_COLUMNS}
        """),
        {
            "tenant": tenant_id,
            "candidate": candidate_id,
            "payload": json.dumps(payload, separators=(",", ":")),
        },
    ).one_or_none()
    return _candidate(row) if row else None


def decide_candidate(
    conn: Connection,
    tenant_id: UUID,
    candidate_id: UUID,
    *,
    status: str,
    decided_by: UUID,
    rationale: str | None,
    question_id: UUID | None = None,
    question_version_id: UUID | None = None,
) -> Candidate | None:
    row = conn.execute(
        text(f"""
            UPDATE ai_candidates
            SET status = :status,
                decided_by = :actor,
                decided_at = now(),
                rationale = :rationale,
                question_id = :question,
                question_version_id = :version
            WHERE tenant_id = :tenant AND id = :candidate
              AND status = 'proposed'
            RETURNING {_CANDIDATE_COLUMNS}
        """),
        {
            "tenant": tenant_id,
            "candidate": candidate_id,
            "status": status,
            "actor": decided_by,
            "rationale": rationale,
            "question": question_id,
            "version": question_version_id,
        },
    ).one_or_none()
    return _candidate(row) if row else None
