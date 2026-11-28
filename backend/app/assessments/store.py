"""Persistence for assessments, immutable versions and assignments."""

import json
from dataclasses import dataclass
from datetime import datetime
from decimal import Decimal
from uuid import UUID

from sqlalchemy import text
from sqlalchemy.engine import Connection

from app.assessments import domain


@dataclass(frozen=True)
class Assessment:
    id: UUID
    subject_id: UUID
    owner_user_id: UUID
    name: str
    created_at: datetime


@dataclass(frozen=True)
class AssessmentSummary:
    id: UUID
    subject_id: UUID
    name: str
    created_at: datetime
    latest_version: int | None
    latest_status: str | None


@dataclass(frozen=True)
class Version:
    id: UUID
    assessment_id: UUID
    assessment_name: str
    owner_user_id: UUID
    version: int
    status: str
    blueprint: dict
    feedback_policy: dict
    published_at: datetime | None
    created_at: datetime


@dataclass(frozen=True)
class VersionItem:
    question_id: UUID
    version_id: UUID
    type: str
    stem: str
    points: Decimal
    max_points: Decimal
    position: int


@dataclass(frozen=True)
class ExamVersionHeader:
    id: UUID
    assessment_id: UUID
    version: int
    status: str
    assessment_owner_id: UUID


@dataclass(frozen=True)
class Assignment:
    id: UUID
    group_id: UUID
    exam_version_id: UUID
    version: int
    group_owner_id: UUID | None
    code: str
    starts_at: datetime
    ends_at: datetime
    duration_seconds: int
    max_attempts: int
    policy: dict
    created_at: datetime


def create_assessment(
    conn: Connection,
    tenant_id: UUID,
    subject_id: UUID,
    owner_user_id: UUID,
    name: str,
) -> Assessment:
    row = conn.execute(
        text("""
            INSERT INTO assessments
                (id, tenant_id, subject_id, owner_user_id, name)
            VALUES
                (gen_random_uuid(), :tenant, :subject, :owner, :name)
            RETURNING id, subject_id, owner_user_id, name, created_at
        """),
        {
            "tenant": tenant_id,
            "subject": subject_id,
            "owner": owner_user_id,
            "name": name,
        },
    ).one()
    return Assessment(*row)


def assessment(
    conn: Connection, tenant_id: UUID, assessment_id: UUID
) -> Assessment | None:
    row = conn.execute(
        text("""
            SELECT id, subject_id, owner_user_id, name, created_at
            FROM assessments
            WHERE tenant_id = :tenant AND id = :assessment
        """),
        {"tenant": tenant_id, "assessment": assessment_id},
    ).one_or_none()
    return Assessment(*row) if row else None


def assessment_summaries(
    conn: Connection, tenant_id: UUID, owner_user_id: UUID | None = None
) -> list[AssessmentSummary]:
    rows = conn.execute(
        text("""
            SELECT a.id, a.subject_id, a.name, a.created_at,
                   v.version AS latest_version, v.status AS latest_status
            FROM assessments AS a
            LEFT JOIN LATERAL (
                SELECT version, status
                FROM exam_versions
                WHERE tenant_id = a.tenant_id AND assessment_id = a.id
                ORDER BY version DESC
                LIMIT 1
            ) AS v ON true
            WHERE a.tenant_id = :tenant
              AND a.owner_user_id = COALESCE(CAST(:owner AS uuid), a.owner_user_id)
            ORDER BY a.created_at, a.id
        """),
        {"tenant": tenant_id, "owner": owner_user_id},
    )
    return [
        AssessmentSummary(
            id=row.id,
            subject_id=row.subject_id,
            name=row.name,
            created_at=row.created_at,
            latest_version=row.latest_version,
            latest_status=row.latest_status,
        )
        for row in rows
    ]


def append_version(
    conn: Connection,
    tenant_id: UUID,
    assessment_id: UUID,
    blueprint: dict,
    feedback_policy: dict,
    items: list[dict],
) -> tuple[UUID, int] | None:
    header = conn.execute(
        text("""
            SELECT id FROM assessments
            WHERE tenant_id = :tenant AND id = :assessment
            FOR UPDATE
        """),
        {"tenant": tenant_id, "assessment": assessment_id},
    ).one_or_none()
    if header is None:
        return None
    number = conn.scalar(
        text("""
            SELECT COALESCE(max(version), 0) + 1
            FROM exam_versions
            WHERE tenant_id = :tenant AND assessment_id = :assessment
        """),
        {"tenant": tenant_id, "assessment": assessment_id},
    )
    version_id = conn.scalar(
        text("""
            INSERT INTO exam_versions
                (id, tenant_id, assessment_id, version, status, blueprint,
                 feedback_policy)
            VALUES
                (gen_random_uuid(), :tenant, :assessment, :version, 'draft',
                 CAST(:blueprint AS jsonb), CAST(:feedback_policy AS jsonb))
            RETURNING id
        """),
        {
            "tenant": tenant_id,
            "assessment": assessment_id,
            "version": number,
            "blueprint": json.dumps(blueprint, separators=(",", ":")),
            "feedback_policy": json.dumps(feedback_policy, separators=(",", ":")),
        },
    )
    conn.execute(
        text("""
            INSERT INTO version_items
                (id, tenant_id, exam_version_id, question_version_id, position,
                 max_points)
            VALUES
                (gen_random_uuid(), :tenant, :version, :question_version,
                 :position, :max_points)
        """),
        [
            {
                "tenant": tenant_id,
                "version": version_id,
                "question_version": item["question_version_id"],
                "position": item["position"],
                "max_points": item["max_points"],
            }
            for item in items
        ],
    )
    return version_id, number


def version(
    conn: Connection,
    tenant_id: UUID,
    assessment_id: UUID,
    number: int,
) -> Version | None:
    row = conn.execute(
        text("""
            SELECT v.id, v.assessment_id, a.name AS assessment_name,
                   a.owner_user_id, v.version, v.status, v.blueprint,
                   v.feedback_policy, v.published_at, v.created_at
            FROM exam_versions AS v
            JOIN assessments AS a
              ON a.tenant_id = v.tenant_id AND a.id = v.assessment_id
            WHERE v.tenant_id = :tenant
              AND v.assessment_id = :assessment
              AND v.version = :version
        """),
        {
            "tenant": tenant_id,
            "assessment": assessment_id,
            "version": number,
        },
    ).one_or_none()
    return Version(*row) if row else None


def version_items(
    conn: Connection, tenant_id: UUID, exam_version_id: UUID
) -> list[VersionItem]:
    rows = conn.execute(
        text("""
            SELECT qv.question_id, qv.id AS version_id, qv.type, qv.stem,
                   qv.points, i.max_points, i.position
            FROM version_items AS i
            JOIN question_versions AS qv
              ON qv.tenant_id = i.tenant_id
             AND qv.id = i.question_version_id
            WHERE i.tenant_id = :tenant
              AND i.exam_version_id = :version
            ORDER BY i.position, i.id
        """),
        {"tenant": tenant_id, "version": exam_version_id},
    )
    return [
        VersionItem(
            question_id=row.question_id,
            version_id=row.version_id,
            type=row.type,
            stem=row.stem,
            points=row.points,
            max_points=row.max_points,
            position=row.position,
        )
        for row in rows
    ]


def question_points(
    conn: Connection, tenant_id: UUID, version_ids: list[UUID]
) -> dict[UUID, Decimal]:
    if not version_ids:
        return {}
    rows = conn.execute(
        text("""
            SELECT id, points
            FROM question_versions
            WHERE tenant_id = :tenant
              AND id = ANY(CAST(:versions AS uuid[]))
        """),
        {
            "tenant": tenant_id,
            "versions": [str(version_id) for version_id in version_ids],
        },
    )
    return {row.id: row.points for row in rows}


def publish(
    conn: Connection,
    tenant_id: UUID,
    assessment_id: UUID,
    number: int,
) -> bool:
    row = conn.execute(
        text("""
            UPDATE exam_versions
            SET status = 'published', published_at = now()
            WHERE tenant_id = :tenant
              AND assessment_id = :assessment
              AND version = :version
              AND status = 'draft'
            RETURNING id
        """),
        {
            "tenant": tenant_id,
            "assessment": assessment_id,
            "version": number,
        },
    ).one_or_none()
    return row is not None


def exam_version_header(
    conn: Connection, tenant_id: UUID, exam_version_id: UUID
) -> ExamVersionHeader | None:
    row = conn.execute(
        text("""
            SELECT v.id, v.assessment_id, v.version, v.status,
                   a.owner_user_id AS assessment_owner_id
            FROM exam_versions AS v
            JOIN assessments AS a
              ON a.tenant_id = v.tenant_id AND a.id = v.assessment_id
            WHERE v.tenant_id = :tenant AND v.id = :version
        """),
        {"tenant": tenant_id, "version": exam_version_id},
    ).one_or_none()
    return ExamVersionHeader(*row) if row else None


_ASSIGNMENT_COLUMNS = """
    a.id, a.group_id, a.exam_version_id, v.version, g.owner_user_id,
    a.code, a.starts_at, a.ends_at, a.duration_seconds, a.max_attempts,
    a.policy, a.created_at
"""


def assignment(
    conn: Connection, tenant_id: UUID, assignment_id: UUID
) -> Assignment | None:
    row = conn.execute(
        text(f"""
            SELECT {_ASSIGNMENT_COLUMNS}
            FROM assignments AS a
            JOIN exam_versions AS v
              ON v.tenant_id = a.tenant_id AND v.id = a.exam_version_id
            JOIN groups AS g
              ON g.tenant_id = a.tenant_id AND g.id = a.group_id
            WHERE a.tenant_id = :tenant AND a.id = :assignment
        """),
        {"tenant": tenant_id, "assignment": assignment_id},
    ).one_or_none()
    return Assignment(*row) if row else None


def assignment_summaries(
    conn: Connection, tenant_id: UUID, owner_user_id: UUID | None = None
) -> list[Assignment]:
    rows = conn.execute(
        text(f"""
            SELECT {_ASSIGNMENT_COLUMNS}
            FROM assignments AS a
            JOIN exam_versions AS v
              ON v.tenant_id = a.tenant_id AND v.id = a.exam_version_id
            JOIN groups AS g
              ON g.tenant_id = a.tenant_id AND g.id = a.group_id
            WHERE a.tenant_id = :tenant
              AND g.owner_user_id = COALESCE(
                  CAST(:owner AS uuid), g.owner_user_id
              )
            ORDER BY a.created_at, a.id
        """),
        {"tenant": tenant_id, "owner": owner_user_id},
    )
    return [Assignment(*row) for row in rows]


def create_assignment(
    conn: Connection,
    tenant_id: UUID,
    group_id: UUID,
    exam_version_id: UUID,
    version_number: int,
    starts_at: datetime,
    ends_at: datetime,
    duration_seconds: int,
    max_attempts: int,
    policy: dict,
) -> Assignment | None:
    for _ in range(8):
        code = domain.assignment_code()
        row = conn.execute(
            text("""
                INSERT INTO assignments
                    (id, tenant_id, group_id, exam_version_id, code, starts_at,
                     ends_at, duration_seconds, max_attempts, policy)
                VALUES
                    (gen_random_uuid(), :tenant, :group, :version, :code,
                     :starts_at, :ends_at, :duration, :attempts,
                     CAST(:policy AS jsonb))
                ON CONFLICT (tenant_id, code) DO NOTHING
                RETURNING id, created_at
            """),
            {
                "tenant": tenant_id,
                "group": group_id,
                "version": exam_version_id,
                "code": code,
                "starts_at": starts_at,
                "ends_at": ends_at,
                "duration": duration_seconds,
                "attempts": max_attempts,
                "policy": json.dumps(policy, separators=(",", ":")),
            },
        ).one_or_none()
        if row is not None:
            return Assignment(
                id=row.id,
                group_id=group_id,
                exam_version_id=exam_version_id,
                version=version_number,
                group_owner_id=None,
                code=code,
                starts_at=starts_at,
                ends_at=ends_at,
                duration_seconds=duration_seconds,
                max_attempts=max_attempts,
                policy=policy,
                created_at=row.created_at,
            )
    return None
