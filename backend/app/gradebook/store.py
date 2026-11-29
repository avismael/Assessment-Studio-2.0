"""Persistence for gradebook policies, entries and exports."""

import json
from dataclasses import dataclass
from datetime import datetime
from decimal import Decimal
from typing import Any
from uuid import UUID

from sqlalchemy import text
from sqlalchemy.engine import Connection


@dataclass(frozen=True)
class Policy:
    id: UUID
    period_label: str
    version: int
    status: str
    weights: list[dict[str, Any]]
    absent_as_zero: bool
    recovery_precedence: str
    created_by: UUID
    created_at: datetime
    published_at: datetime | None


@dataclass(frozen=True)
class Entry:
    id: UUID
    policy_id: UUID | None
    student_id: UUID
    period_label: str
    category: str
    source: str
    assignment_id: UUID | None
    attempt_id: UUID | None
    label: str
    points: Decimal | None
    max_points: Decimal
    status: str
    supersedes_id: UUID | None
    created_at: datetime
    external_id: str = ""
    first_name: str = ""
    last_name: str = ""


def _policy(row: Any) -> Policy:
    return Policy(
        id=row[0],
        period_label=row[1],
        version=row[2],
        status=row[3],
        weights=list(row[4]) if isinstance(row[4], list) else [],
        absent_as_zero=row[5],
        recovery_precedence=row[6],
        created_by=row[7],
        created_at=row[8],
        published_at=row[9],
    )


def policies(
    conn: Connection, tenant_id: UUID, period: str | None = None
) -> list[Policy]:
    rows = conn.execute(
        text("""
            SELECT id, period_label, version, status, weights, absent_as_zero,
                   recovery_precedence, created_by, created_at, published_at
            FROM grading_policies
            WHERE tenant_id = :tenant
              AND period_label = COALESCE(:period, period_label)
            ORDER BY period_label, version, id
        """),
        {"tenant": tenant_id, "period": period},
    )
    return [_policy(row) for row in rows]


def policy(conn: Connection, tenant_id: UUID, policy_id: UUID) -> Policy | None:
    row = conn.execute(
        text("""
            SELECT id, period_label, version, status, weights, absent_as_zero,
                   recovery_precedence, created_by, created_at, published_at
            FROM grading_policies
            WHERE tenant_id = :tenant AND id = :id
        """),
        {"tenant": tenant_id, "id": policy_id},
    ).one_or_none()
    return _policy(row) if row else None


def published_policy(conn: Connection, tenant_id: UUID, period: str) -> Policy | None:
    row = conn.execute(
        text("""
            SELECT id, period_label, version, status, weights, absent_as_zero,
                   recovery_precedence, created_by, created_at, published_at
            FROM grading_policies
            WHERE tenant_id = :tenant AND period_label = :period
              AND status = 'published'
            ORDER BY version DESC, id DESC
            LIMIT 1
        """),
        {"tenant": tenant_id, "period": period},
    ).one_or_none()
    return _policy(row) if row else None


def _lock_period(conn: Connection, tenant_id: UUID, period: str) -> None:
    conn.execute(
        text("SELECT pg_advisory_xact_lock(hashtext(:key))"),
        {"key": f"gradebook:{tenant_id}:{period}"},
    )


def create_policy(
    conn: Connection,
    tenant_id: UUID,
    period: str,
    weights: list[dict[str, Any]],
    absent_as_zero: bool,
    recovery_precedence: str,
    created_by: UUID,
) -> Policy:
    _lock_period(conn, tenant_id, period)
    version = conn.scalar(
        text("""
            SELECT COALESCE(max(version), 0) + 1 FROM grading_policies
            WHERE tenant_id = :tenant AND period_label = :period
        """),
        {"tenant": tenant_id, "period": period},
    )
    row = conn.execute(
        text("""
            INSERT INTO grading_policies
                (id, tenant_id, period_label, version, status, weights,
                 absent_as_zero, recovery_precedence, created_by)
            VALUES
                (gen_random_uuid(), :tenant, :period, :version, 'draft',
                 CAST(:weights AS jsonb), :absent, :precedence, :creator)
            RETURNING id, period_label, version, status, weights,
                      absent_as_zero, recovery_precedence, created_by,
                      created_at, published_at
        """),
        {
            "tenant": tenant_id,
            "period": period,
            "version": version,
            "weights": json.dumps(weights, separators=(",", ":")),
            "absent": absent_as_zero,
            "precedence": recovery_precedence,
            "creator": created_by,
        },
    ).one()
    return _policy(row)


def update_policy(
    conn: Connection,
    tenant_id: UUID,
    policy_id: UUID,
    *,
    period: str,
    weights: list[dict[str, Any]],
    absent_as_zero: bool,
    recovery_precedence: str,
) -> Policy | None:
    row = conn.execute(
        text("""
            UPDATE grading_policies
            SET period_label = :period,
                weights = CAST(:weights AS jsonb),
                absent_as_zero = :absent,
                recovery_precedence = :precedence
            WHERE tenant_id = :tenant AND id = :id AND status = 'draft'
            RETURNING id, period_label, version, status, weights,
                      absent_as_zero, recovery_precedence, created_by,
                      created_at, published_at
        """),
        {
            "tenant": tenant_id,
            "id": policy_id,
            "period": period,
            "weights": json.dumps(weights, separators=(",", ":")),
            "absent": absent_as_zero,
            "precedence": recovery_precedence,
        },
    ).one_or_none()
    return _policy(row) if row else None


def publish_policy(
    conn: Connection, tenant_id: UUID, policy_id: UUID
) -> tuple[Policy | None, str | None]:
    current = policy(conn, tenant_id, policy_id)
    if current is None:
        return None, "not_found"
    if current.status == "published":
        return None, "already_published"
    _lock_period(conn, tenant_id, current.period_label)
    existing = published_policy(conn, tenant_id, current.period_label)
    if existing is not None and existing.id != policy_id:
        return None, "period_published"
    row = conn.execute(
        text("""
            UPDATE grading_policies
            SET status = 'published', published_at = now()
            WHERE tenant_id = :tenant AND id = :id AND status = 'draft'
            RETURNING id, period_label, version, status, weights,
                      absent_as_zero, recovery_precedence, created_by,
                      created_at, published_at
        """),
        {"tenant": tenant_id, "id": policy_id},
    ).one_or_none()
    if row is None:
        return None, "already_published"
    return _policy(row), None


def _entry(row: Any) -> Entry:
    return Entry(
        id=row[0],
        policy_id=row[1],
        student_id=row[2],
        period_label=row[3],
        category=row[4],
        source=row[5],
        assignment_id=row[6],
        attempt_id=row[7],
        label=row[8],
        points=row[9],
        max_points=row[10],
        status=row[11],
        supersedes_id=row[12],
        created_at=row[13],
        external_id=row[14],
        first_name=row[15],
        last_name=row[16],
    )


_ENTRY_SELECT = """
    SELECT e.id, e.policy_id, e.student_id, e.period_label, e.category,
           e.source, e.assignment_id, e.attempt_id, e.label, e.points,
           e.max_points, e.status, e.supersedes_id, e.created_at,
           s.external_id, s.first_name, s.last_name
    FROM gradebook_entries AS e
    JOIN students AS s
      ON s.tenant_id = e.tenant_id AND s.id = e.student_id
"""

_ENTRY_ORDER = """
    ORDER BY s.last_name, s.first_name, s.external_id, s.id,
             e.category, e.label, e.created_at, e.id
"""


def entries(
    conn: Connection,
    tenant_id: UUID,
    *,
    period: str,
    student_id: UUID | None = None,
    group_id: UUID | None = None,
    owner_user_id: UUID | None = None,
) -> list[Entry]:
    rows = conn.execute(
        text(
            _ENTRY_SELECT
            + """
            WHERE e.tenant_id = :tenant AND e.period_label = :period
              AND e.student_id = COALESCE(CAST(:student AS uuid), e.student_id)
              AND (
                    CAST(:group AS uuid) IS NULL
                    OR EXISTS (
                        SELECT 1 FROM enrollments AS en
                        WHERE en.tenant_id = e.tenant_id
                          AND en.student_id = e.student_id
                          AND en.group_id = CAST(:group AS uuid)
                    )
              )
              AND (
                    CAST(:owner AS uuid) IS NULL
                    OR EXISTS (
                        SELECT 1
                        FROM enrollments AS en
                        JOIN groups AS g
                          ON g.tenant_id = en.tenant_id AND g.id = en.group_id
                        WHERE en.tenant_id = e.tenant_id
                          AND en.student_id = e.student_id
                          AND g.owner_user_id = CAST(:owner AS uuid)
                    )
              )
            """
            + _ENTRY_ORDER
        ),
        {
            "tenant": tenant_id,
            "period": period,
            "student": student_id,
            "group": group_id,
            "owner": owner_user_id,
        },
    )
    return [_entry(row) for row in rows]


def entry(conn: Connection, tenant_id: UUID, entry_id: UUID) -> Entry | None:
    row = conn.execute(
        text(_ENTRY_SELECT + " WHERE e.tenant_id = :tenant AND e.id = :id"),
        {"tenant": tenant_id, "id": entry_id},
    ).one_or_none()
    return _entry(row) if row else None


def create_entry(
    conn: Connection,
    tenant_id: UUID,
    *,
    policy_id: UUID | None,
    student_id: UUID,
    period_label: str,
    category: str,
    source: str,
    assignment_id: UUID | None,
    attempt_id: UUID | None,
    label: str,
    points: Decimal | None,
    max_points: Decimal,
    status: str,
    supersedes_id: UUID | None,
    created_by: UUID,
) -> Entry:
    entry_id = conn.execute(
        text("""
            INSERT INTO gradebook_entries
                (id, tenant_id, policy_id, student_id, period_label, category,
                 source, assignment_id, attempt_id, label, points, max_points,
                 status, supersedes_id, created_by)
            VALUES
                (gen_random_uuid(), :tenant, :policy, :student, :period,
                 :category, :source, :assignment, :attempt, :label, :points,
                 :max_points, :status, :supersedes, :creator)
            RETURNING id
        """),
        {
            "tenant": tenant_id,
            "policy": policy_id,
            "student": student_id,
            "period": period_label,
            "category": category,
            "source": source,
            "assignment": assignment_id,
            "attempt": attempt_id,
            "label": label,
            "points": points,
            "max_points": max_points,
            "status": status,
            "supersedes": supersedes_id,
            "creator": created_by,
        },
    ).scalar_one()
    row = conn.execute(
        text(_ENTRY_SELECT + " WHERE e.tenant_id = :tenant AND e.id = :id"),
        {"tenant": tenant_id, "id": entry_id},
    ).one()
    return _entry(row)


def student_exists(conn: Connection, tenant_id: UUID, student_id: UUID) -> bool:
    return bool(
        conn.scalar(
            text(
                "SELECT EXISTS (SELECT 1 FROM students "
                "WHERE tenant_id = :tenant AND id = :student)"
            ),
            {"tenant": tenant_id, "student": student_id},
        )
    )


def student_in_owned_group(
    conn: Connection, tenant_id: UUID, student_id: UUID, owner_user_id: UUID
) -> bool:
    return bool(
        conn.scalar(
            text("""
                SELECT EXISTS (
                    SELECT 1
                    FROM enrollments AS en
                    JOIN groups AS g
                      ON g.tenant_id = en.tenant_id AND g.id = en.group_id
                    WHERE en.tenant_id = :tenant
                      AND en.student_id = :student
                      AND g.owner_user_id = :owner
                )
            """),
            {"tenant": tenant_id, "student": student_id, "owner": owner_user_id},
        )
    )


def assignment_owner(
    conn: Connection, tenant_id: UUID, assignment_id: UUID
) -> UUID | None | bool:
    row = conn.execute(
        text("""
            SELECT g.owner_user_id
            FROM assignments AS a
            JOIN groups AS g
              ON g.tenant_id = a.tenant_id AND g.id = a.group_id
            WHERE a.tenant_id = :tenant AND a.id = :assignment
        """),
        {"tenant": tenant_id, "assignment": assignment_id},
    ).one_or_none()
    return None if row is None else row[0]


def assignment_exists(conn: Connection, tenant_id: UUID, assignment_id: UUID) -> bool:
    return bool(
        conn.scalar(
            text(
                "SELECT EXISTS (SELECT 1 FROM assignments "
                "WHERE tenant_id = :tenant AND id = :assignment)"
            ),
            {"tenant": tenant_id, "assignment": assignment_id},
        )
    )


def attempt_exists(conn: Connection, tenant_id: UUID, attempt_id: UUID) -> bool:
    return bool(
        conn.scalar(
            text(
                "SELECT EXISTS (SELECT 1 FROM attempts "
                "WHERE tenant_id = :tenant AND id = :attempt)"
            ),
            {"tenant": tenant_id, "attempt": attempt_id},
        )
    )


def group_owner(
    conn: Connection, tenant_id: UUID, group_id: UUID
) -> UUID | None | bool:
    row = conn.execute(
        text(
            "SELECT owner_user_id FROM groups WHERE tenant_id = :tenant AND id = :group"
        ),
        {"tenant": tenant_id, "group": group_id},
    ).one_or_none()
    return None if row is None else row[0]
