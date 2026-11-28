"""Persistence for objective grading, revisions, panels and audit events."""

import json
from dataclasses import dataclass
from datetime import datetime
from decimal import Decimal
from typing import Any
from uuid import UUID

from sqlalchemy import text
from sqlalchemy.engine import Connection

from app.grading import domain


@dataclass(frozen=True)
class AttemptScope:
    id: UUID
    status: str
    assignment_id: UUID
    group_owner_id: UUID | None
    assessment_owner_id: UUID


@dataclass(frozen=True)
class GradingItem:
    item_id: UUID
    position: int
    type: str
    stem: str
    max_points: Decimal
    answer_key: dict
    answer_id: UUID | None
    response: Any
    revision_count: int


@dataclass(frozen=True)
class GradeRevision:
    id: UUID
    answer_id: UUID
    source: str
    status: str
    points: Decimal | None
    rationale: str | None
    reviewer_id: UUID | None
    created_at: datetime


@dataclass(frozen=True)
class ReviewItem:
    item_id: UUID
    position: int
    type: str
    stem: str
    max_points: Decimal
    response: Any
    revision: GradeRevision | None


@dataclass(frozen=True)
class AttemptTotals:
    attempt_id: UUID
    status: str
    earned_points: Decimal | None
    max_points: Decimal | None
    score: Decimal | None
    graded_at: datetime | None


@dataclass(frozen=True)
class AnswerContext:
    answer_id: UUID
    attempt_id: UUID
    max_points: Decimal
    attempt_status: str
    group_owner_id: UUID | None
    assessment_owner_id: UUID


@dataclass(frozen=True)
class PanelRow:
    student_id: UUID
    external_id: str
    first_name: str
    last_name: str
    attempt_id: UUID | None
    status: str
    started_at: datetime | None
    submitted_at: datetime | None
    last_seen_at: datetime | None
    earned_points: Decimal | None
    max_points: Decimal | None
    score: Decimal | None


@dataclass(frozen=True)
class AuditEvent:
    id: UUID
    actor_user_id: UUID | None
    action: str
    target_type: str
    target_id: UUID | None
    result: str
    correlation_id: UUID
    metadata: dict
    created_at: datetime


def attempt_scope(
    conn: Connection, tenant_id: UUID, attempt_id: UUID, *, lock: bool
) -> AttemptScope | None:
    row = conn.execute(
        text(f"""
            SELECT att.id, att.status, att.assignment_id,
                   g.owner_user_id, a.owner_user_id
            FROM attempts AS att
            JOIN assignments AS asg
              ON asg.tenant_id = att.tenant_id AND asg.id = att.assignment_id
            JOIN groups AS g
              ON g.tenant_id = asg.tenant_id AND g.id = asg.group_id
            JOIN exam_versions AS v
              ON v.tenant_id = asg.tenant_id AND v.id = asg.exam_version_id
            JOIN assessments AS a
              ON a.tenant_id = v.tenant_id AND a.id = v.assessment_id
            WHERE att.tenant_id = :tenant AND att.id = :attempt
            {"FOR UPDATE OF att" if lock else ""}
        """),
        {"tenant": tenant_id, "attempt": attempt_id},
    ).one_or_none()
    return AttemptScope(*row) if row else None


def grading_items(
    conn: Connection, tenant_id: UUID, attempt_id: UUID
) -> list[GradingItem]:
    rows = conn.execute(
        text("""
            SELECT i.id, i.position, qv.type, qv.stem, i.max_points,
                   qv.answer_key, ans.id, ans.response,
                   COALESCE(rev.total, 0)
            FROM attempt_items AS i
            JOIN question_versions AS qv
              ON qv.tenant_id = i.tenant_id
             AND qv.id = i.question_version_id
            LEFT JOIN answers AS ans
              ON ans.tenant_id = i.tenant_id AND ans.attempt_item_id = i.id
            LEFT JOIN LATERAL (
                SELECT count(*) AS total
                FROM grade_revisions AS gr
                WHERE gr.tenant_id = i.tenant_id AND gr.answer_id = ans.id
            ) AS rev ON true
            WHERE i.tenant_id = :tenant AND i.attempt_id = :attempt
            ORDER BY i.position, i.id
        """),
        {"tenant": tenant_id, "attempt": attempt_id},
    )
    return [
        GradingItem(
            item_id=row[0],
            position=row[1],
            type=row[2],
            stem=row[3],
            max_points=row[4],
            answer_key=row[5],
            answer_id=row[6],
            response=row[7],
            revision_count=row[8],
        )
        for row in rows
    ]


def materialize_objective(
    conn: Connection,
    tenant_id: UUID,
    items: list[GradingItem],
    *,
    skip_answer_id: UUID | None = None,
) -> int:
    created = 0
    for item in items:
        if item.answer_id is None or item.revision_count > 0:
            continue
        if item.answer_id == skip_answer_id:
            continue
        earned = domain.points(
            item.type, item.answer_key, item.response, item.max_points
        )
        conn.execute(
            text("""
                INSERT INTO grade_revisions
                    (id, tenant_id, answer_id, points, source, rationale,
                     reviewer_id, status)
                VALUES
                    (gen_random_uuid(), :tenant, :answer, :points, 'objective',
                     NULL, NULL, 'confirmed')
            """),
            {"tenant": tenant_id, "answer": item.answer_id, "points": earned},
        )
        created += 1
    return created


def review_items(
    conn: Connection, tenant_id: UUID, attempt_id: UUID
) -> list[ReviewItem]:
    rows = conn.execute(
        text("""
            SELECT i.id, i.position, qv.type, qv.stem, i.max_points,
                   ans.response, ans.id,
                   gr.id, gr.source, gr.status, gr.points, gr.rationale,
                   gr.reviewer_id, gr.created_at
            FROM attempt_items AS i
            JOIN question_versions AS qv
              ON qv.tenant_id = i.tenant_id
             AND qv.id = i.question_version_id
            LEFT JOIN answers AS ans
              ON ans.tenant_id = i.tenant_id AND ans.attempt_item_id = i.id
            LEFT JOIN LATERAL (
                SELECT id, source, status, points, rationale, reviewer_id,
                       created_at
                FROM grade_revisions
                WHERE tenant_id = i.tenant_id AND answer_id = ans.id
                ORDER BY created_at DESC, id DESC
                LIMIT 1
            ) AS gr ON true
            WHERE i.tenant_id = :tenant AND i.attempt_id = :attempt
            ORDER BY i.position, i.id
        """),
        {"tenant": tenant_id, "attempt": attempt_id},
    )
    return [
        ReviewItem(
            item_id=row[0],
            position=row[1],
            type=row[2],
            stem=row[3],
            max_points=row[4],
            response=row[5],
            revision=(
                GradeRevision(
                    id=row[7],
                    answer_id=row[6],
                    source=row[8],
                    status=row[9],
                    points=row[10],
                    rationale=row[11],
                    reviewer_id=row[12],
                    created_at=row[13],
                )
                if row[7] is not None
                else None
            ),
        )
        for row in rows
    ]


def answer_context(
    conn: Connection, tenant_id: UUID, answer_id: UUID, *, lock: bool
) -> AnswerContext | None:
    row = conn.execute(
        text(f"""
            SELECT ans.id, i.attempt_id, i.max_points, att.status,
                   g.owner_user_id, a.owner_user_id
            FROM answers AS ans
            JOIN attempt_items AS i
              ON i.tenant_id = ans.tenant_id AND i.id = ans.attempt_item_id
            JOIN attempts AS att
              ON att.tenant_id = i.tenant_id AND att.id = i.attempt_id
            JOIN assignments AS asg
              ON asg.tenant_id = att.tenant_id AND asg.id = att.assignment_id
            JOIN groups AS g
              ON g.tenant_id = asg.tenant_id AND g.id = asg.group_id
            JOIN exam_versions AS v
              ON v.tenant_id = asg.tenant_id AND v.id = asg.exam_version_id
            JOIN assessments AS a
              ON a.tenant_id = v.tenant_id AND a.id = v.assessment_id
            WHERE ans.tenant_id = :tenant AND ans.id = :answer
            {"FOR UPDATE OF att" if lock else ""}
        """),
        {"tenant": tenant_id, "answer": answer_id},
    ).one_or_none()
    return AnswerContext(*row) if row else None


def insert_manual_revision(
    conn: Connection,
    tenant_id: UUID,
    answer_id: UUID,
    reviewer_id: UUID,
    points: Decimal | None,
    rationale: str,
    status: str,
) -> GradeRevision:
    row = conn.execute(
        text("""
            INSERT INTO grade_revisions
                (id, tenant_id, answer_id, points, source, rationale,
                 reviewer_id, status)
            VALUES
                (gen_random_uuid(), :tenant, :answer, :points, 'manual',
                 :rationale, :reviewer, :status)
            RETURNING id, answer_id, source, status, points, rationale,
                      reviewer_id, created_at
        """),
        {
            "tenant": tenant_id,
            "answer": answer_id,
            "points": points,
            "rationale": rationale,
            "reviewer": reviewer_id,
            "status": status,
        },
    ).one()
    return GradeRevision(*row)


def recompute_attempt(
    conn: Connection, tenant_id: UUID, attempt_id: UUID
) -> AttemptTotals:
    rows = conn.execute(
        text("""
            SELECT i.max_points, gr.status, gr.points
            FROM attempt_items AS i
            LEFT JOIN answers AS ans
              ON ans.tenant_id = i.tenant_id AND ans.attempt_item_id = i.id
            LEFT JOIN LATERAL (
                SELECT status, points
                FROM grade_revisions
                WHERE tenant_id = i.tenant_id AND answer_id = ans.id
                ORDER BY created_at DESC, id DESC
                LIMIT 1
            ) AS gr ON true
            WHERE i.tenant_id = :tenant AND i.attempt_id = :attempt
        """),
        {"tenant": tenant_id, "attempt": attempt_id},
    ).all()
    earned = Decimal(0)
    total = Decimal(0)
    pending = False
    for row in rows:
        total += Decimal(row.max_points)
        if row.status == "pending":
            pending = True
        elif row.status == "confirmed" and row.points is not None:
            earned += Decimal(row.points)
    earned = earned.quantize(domain.POINT_QUANTUM)
    total = total.quantize(domain.POINT_QUANTUM)
    if total > 0:
        max_value: Decimal | None = total
        score = None if pending else domain.attempt_score(earned, total)
    else:
        # An attempt always has items; keep the row consistent if one does not.
        max_value = None
        score = None
    status = "under_review" if pending else "graded"
    row = conn.execute(
        text("""
            UPDATE attempts
            SET status = :status,
                earned_points = :earned,
                max_points = :max_points,
                score = :score,
                graded_at = now()
            WHERE tenant_id = :tenant AND id = :attempt
            RETURNING graded_at
        """),
        {
            "tenant": tenant_id,
            "attempt": attempt_id,
            "status": status,
            "earned": earned if max_value is not None else None,
            "max_points": max_value,
            "score": score,
        },
    ).one()
    return AttemptTotals(
        attempt_id=attempt_id,
        status=status,
        earned_points=earned if max_value is not None else None,
        max_points=max_value,
        score=score,
        graded_at=row.graded_at,
    )


def latest_assignment(conn: Connection, tenant_id: UUID, group_id: UUID) -> UUID | None:
    return conn.scalar(
        text("""
            SELECT id FROM assignments
            WHERE tenant_id = :tenant AND group_id = :group
            ORDER BY created_at DESC, id DESC
            LIMIT 1
        """),
        {"tenant": tenant_id, "group": group_id},
    )


def _panel_rows(
    conn: Connection, tenant_id: UUID, group_id: UUID, assignment_id: UUID | None
) -> list[PanelRow]:
    rows = conn.execute(
        text("""
            SELECT s.id, s.external_id, s.first_name, s.last_name,
                   att.id, att.status, att.started_at, att.submitted_at,
                   att.last_seen_at, att.earned_points, att.max_points,
                   att.score
            FROM enrollments AS e
            JOIN students AS s
              ON s.tenant_id = e.tenant_id AND s.id = e.student_id
            LEFT JOIN LATERAL (
                SELECT id, status, started_at, submitted_at, last_seen_at,
                       earned_points, max_points, score
                FROM attempts
                WHERE tenant_id = e.tenant_id
                  AND assignment_id = CAST(:assignment AS uuid)
                  AND student_id = e.student_id
                ORDER BY attempt_no DESC
                LIMIT 1
            ) AS att ON true
            WHERE e.tenant_id = :tenant AND e.group_id = :group
            ORDER BY s.last_name, s.first_name, s.external_id, s.id
        """),
        {"tenant": tenant_id, "group": group_id, "assignment": assignment_id},
    )
    result: list[PanelRow] = []
    for row in rows:
        status = row[5] or "absent"
        expose = status not in ("absent", "under_review") and row[9] is not None
        result.append(
            PanelRow(
                student_id=row[0],
                external_id=row[1],
                first_name=row[2],
                last_name=row[3],
                attempt_id=row[4],
                status=status,
                started_at=row[6],
                submitted_at=row[7],
                last_seen_at=row[8],
                earned_points=row[9] if expose else None,
                max_points=row[10] if expose else None,
                score=row[11] if expose else None,
            )
        )
    return result


def panel_rows(
    conn: Connection, tenant_id: UUID, assignment_id: UUID, group_id: UUID
) -> list[PanelRow]:
    return _panel_rows(conn, tenant_id, group_id, assignment_id)


def grade_rows(
    conn: Connection, tenant_id: UUID, group_id: UUID, assignment_id: UUID | None
) -> list[PanelRow]:
    return _panel_rows(conn, tenant_id, group_id, assignment_id)


def insert_audit_event(
    conn: Connection,
    tenant_id: UUID,
    actor_user_id: UUID | None,
    action: str,
    target_type: str,
    target_id: UUID | None,
    result: str,
    correlation_id: UUID,
    metadata: dict[str, Any],
) -> None:
    conn.execute(
        text("""
            INSERT INTO audit_events
                (id, tenant_id, actor_user_id, action, target_type, target_id,
                 result, correlation_id, metadata)
            VALUES
                (gen_random_uuid(), :tenant, :actor, :action, :target_type,
                 :target_id, :result, :correlation, CAST(:metadata AS jsonb))
        """),
        {
            "tenant": tenant_id,
            "actor": actor_user_id,
            "action": action,
            "target_type": target_type,
            "target_id": target_id,
            "result": result,
            "correlation": correlation_id,
            "metadata": json.dumps(domain.sanitize_metadata(metadata)),
        },
    )


def audit_events(conn: Connection, tenant_id: UUID, limit: int) -> list[AuditEvent]:
    rows = conn.execute(
        text("""
            SELECT id, actor_user_id, action, target_type, target_id, result,
                   correlation_id, metadata, created_at
            FROM audit_events
            WHERE tenant_id = :tenant
            ORDER BY created_at DESC, id DESC
            LIMIT :limit
        """),
        {"tenant": tenant_id, "limit": limit},
    )
    return [
        AuditEvent(
            id=row[0],
            actor_user_id=row[1],
            action=row[2],
            target_type=row[3],
            target_id=row[4],
            result=row[5],
            correlation_id=row[6],
            metadata=domain.sanitize_metadata(row[7]),
            created_at=row[8],
        )
        for row in rows
    ]
