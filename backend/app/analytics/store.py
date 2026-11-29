"""Persistence for assignment analytics: context, version items and attempts."""

from dataclasses import dataclass
from datetime import datetime
from decimal import Decimal
from typing import Any
from uuid import UUID

from sqlalchemy import text
from sqlalchemy.engine import Connection

from app.analytics import domain


@dataclass(frozen=True)
class AssignmentContext:
    id: UUID
    group_id: UUID
    exam_version_id: UUID
    version: int
    code: str
    starts_at: datetime
    ends_at: datetime
    group_owner_id: UUID | None
    assessment_id: UUID


@dataclass(frozen=True)
class ExamItem:
    id: UUID
    question_version_id: UUID
    position: int
    type: str
    max_points: Decimal
    body: dict


def assignment_context(
    conn: Connection, tenant_id: UUID, assignment_id: UUID
) -> AssignmentContext | None:
    row = conn.execute(
        text("""
            SELECT a.id, a.group_id, a.exam_version_id, v.version, a.code,
                   a.starts_at, a.ends_at, g.owner_user_id, v.assessment_id
            FROM assignments AS a
            JOIN exam_versions AS v
              ON v.tenant_id = a.tenant_id AND v.id = a.exam_version_id
            JOIN groups AS g
              ON g.tenant_id = a.tenant_id AND g.id = a.group_id
            WHERE a.tenant_id = :tenant AND a.id = :assignment
        """),
        {"tenant": tenant_id, "assignment": assignment_id},
    ).one_or_none()
    return AssignmentContext(*row) if row else None


def exam_items(
    conn: Connection, tenant_id: UUID, exam_version_id: UUID
) -> list[ExamItem]:
    rows = conn.execute(
        text("""
            SELECT i.id, i.question_version_id, i.position, qv.type,
                   i.max_points, qv.body
            FROM version_items AS i
            JOIN question_versions AS qv
              ON qv.tenant_id = i.tenant_id AND qv.id = i.question_version_id
            WHERE i.tenant_id = :tenant AND i.exam_version_id = :version
            ORDER BY i.position, i.id
        """),
        {"tenant": tenant_id, "version": exam_version_id},
    )
    return [
        ExamItem(
            id=row[0],
            question_version_id=row[1],
            position=row[2],
            type=row[3],
            max_points=row[4],
            body=row[5] if isinstance(row[5], dict) else {},
        )
        for row in rows
    ]


def enrolled_count(conn: Connection, tenant_id: UUID, group_id: UUID) -> int:
    return int(
        conn.scalar(
            text(
                "SELECT count(*) FROM enrollments "
                "WHERE tenant_id = :tenant AND group_id = :group"
            ),
            {"tenant": tenant_id, "group": group_id},
        )
        or 0
    )


_ATTEMPT_ROWS = """
    SELECT att.id, att.student_id, att.attempt_no, att.score,
           i.question_version_id, i.max_points,
           ans.id AS answer_id, ans.response, gr.points
    FROM attempts AS att
    JOIN attempt_items AS i
      ON i.tenant_id = att.tenant_id AND i.attempt_id = att.id
    LEFT JOIN answers AS ans
      ON ans.tenant_id = i.tenant_id AND ans.attempt_item_id = i.id
    LEFT JOIN LATERAL (
        SELECT points
        FROM grade_revisions
        WHERE tenant_id = i.tenant_id AND answer_id = ans.id
          AND status = 'confirmed'
        ORDER BY created_at DESC, id DESC
        LIMIT 1
    ) AS gr ON true
    WHERE att.tenant_id = :tenant AND att.assignment_id = :assignment
"""


def _records(rows: list[Any]) -> list[domain.AttemptRecord]:
    grouped: dict[UUID, dict[str, Any]] = {}
    for row in rows:
        entry = grouped.setdefault(
            row[0],
            {
                "student_id": row[1],
                "attempt_no": row[2],
                "score": row[3],
                "results": {},
            },
        )
        entry["results"][row[4]] = domain.ItemResult(
            answered=row[6] is not None,
            points=row[8] if row[8] is not None else None,
            response=row[7],
            max_points=row[5],
        )
    return [
        domain.AttemptRecord(
            id=attempt_id,
            student_id=entry["student_id"],
            attempt_no=entry["attempt_no"],
            score=entry["score"],
            results=entry["results"],
        )
        for attempt_id, entry in grouped.items()
    ]


def graded_attempts(
    conn: Connection, tenant_id: UUID, assignment_id: UUID
) -> list[domain.AttemptRecord]:
    rows = conn.execute(
        text(
            _ATTEMPT_ROWS
            + " AND att.status = 'graded' ORDER BY att.id, i.position, i.id"
        ),
        {"tenant": tenant_id, "assignment": assignment_id},
    ).all()
    return _records(list(rows))


def selected_attempt(
    conn: Connection, tenant_id: UUID, assignment_id: UUID, attempt_id: UUID
) -> domain.AttemptRecord | None:
    rows = conn.execute(
        text(_ATTEMPT_ROWS + " AND att.id = :attempt ORDER BY i.position, i.id"),
        {
            "tenant": tenant_id,
            "assignment": assignment_id,
            "attempt": attempt_id,
        },
    ).all()
    records = _records(list(rows))
    return records[0] if records else None


def attempt_status(
    conn: Connection, tenant_id: UUID, assignment_id: UUID, attempt_id: UUID
) -> str | None:
    return conn.scalar(
        text(
            "SELECT status FROM attempts WHERE tenant_id = :tenant "
            "AND assignment_id = :assignment AND id = :attempt"
        ),
        {
            "tenant": tenant_id,
            "assignment": assignment_id,
            "attempt": attempt_id,
        },
    )


def version_matches(record: domain.AttemptRecord, items: list[ExamItem]) -> bool:
    """An attempt belongs to the current version only with identical items."""
    expected = {(item.question_version_id, Decimal(item.max_points)) for item in items}
    if not expected or len(record.results) != len(expected):
        return False
    actual = {
        (question_version_id, Decimal(result.max_points or 0))
        for question_version_id, result in record.results.items()
    }
    return actual == expected


def item_options(item: ExamItem) -> tuple[str, ...]:
    options = item.body.get("options") if isinstance(item.body, dict) else None
    if not isinstance(options, list):
        return ()
    return tuple(
        option["id"]
        for option in options
        if isinstance(option, dict) and isinstance(option.get("id"), str)
    )


def spec(item: ExamItem) -> domain.ItemSpec:
    return domain.ItemSpec(
        id=item.id,
        question_version_id=item.question_version_id,
        position=item.position,
        type=item.type,
        max_points=item.max_points,
        options=item_options(item),
    )


@dataclass(frozen=True)
class ReviewSource:
    assignment_id: UUID
    group_id: UUID
    group_owner_id: UUID | None
    assessment_id: UUID
    subject_id: UUID
    assessment_name: str
    exam_version_id: UUID


@dataclass(frozen=True)
class ReviewDraft:
    review_draft_id: UUID
    assessment_id: UUID
    item_count: int
    selection_hash: str


def lock_assignment(conn: Connection, tenant_id: UUID, assignment_id: UUID) -> bool:
    return bool(
        conn.execute(
            text(
                "SELECT id FROM assignments "
                "WHERE tenant_id = :tenant AND id = :assignment FOR UPDATE"
            ),
            {"tenant": tenant_id, "assignment": assignment_id},
        ).one_or_none()
    )


def review_source(
    conn: Connection, tenant_id: UUID, assignment_id: UUID
) -> ReviewSource | None:
    row = conn.execute(
        text("""
            SELECT a.id, a.group_id, g.owner_user_id, v.assessment_id,
                   asm.subject_id, asm.name, a.exam_version_id
            FROM assignments AS a
            JOIN exam_versions AS v
              ON v.tenant_id = a.tenant_id AND v.id = a.exam_version_id
            JOIN assessments AS asm
              ON asm.tenant_id = v.tenant_id AND asm.id = v.assessment_id
            JOIN groups AS g
              ON g.tenant_id = a.tenant_id AND g.id = a.group_id
            WHERE a.tenant_id = :tenant AND a.id = :assignment
        """),
        {"tenant": tenant_id, "assignment": assignment_id},
    ).one_or_none()
    return ReviewSource(*row) if row else None


def existing_review_draft(
    conn: Connection,
    tenant_id: UUID,
    assignment_id: UUID,
    selection_hash: str,
) -> ReviewDraft | None:
    row = conn.execute(
        text("""
            SELECT id, assessment_id, item_count, selection_hash
            FROM review_drafts
            WHERE tenant_id = :tenant AND assignment_id = :assignment
              AND selection_hash = :selection_hash
        """),
        {
            "tenant": tenant_id,
            "assignment": assignment_id,
            "selection_hash": selection_hash,
        },
    ).one_or_none()
    return ReviewDraft(*row) if row else None


def insert_review_draft(
    conn: Connection,
    tenant_id: UUID,
    assignment_id: UUID,
    assessment_id: UUID,
    created_by: UUID,
    item_count: int,
    selection_hash: str,
) -> UUID:
    return conn.execute(
        text("""
            INSERT INTO review_drafts
                (id, tenant_id, assignment_id, assessment_id, variant_id,
                 created_by, item_count, selection_hash)
            VALUES
                (gen_random_uuid(), :tenant, :assignment, :assessment, NULL,
                 :creator, :item_count, :selection_hash)
            RETURNING id
        """),
        {
            "tenant": tenant_id,
            "assignment": assignment_id,
            "assessment": assessment_id,
            "creator": created_by,
            "item_count": item_count,
            "selection_hash": selection_hash,
        },
    ).scalar_one()


def review_draft_item_ids(
    conn: Connection,
    tenant_id: UUID,
    assessment_id: UUID,
    source_exam_version_id: UUID,
) -> list[UUID]:
    """Source version item ids actually referenced by a draft assessment."""
    rows = conn.execute(
        text("""
            SELECT src.id
            FROM exam_versions AS v
            JOIN version_items AS item
              ON item.tenant_id = v.tenant_id AND item.exam_version_id = v.id
            JOIN version_items AS src
              ON src.tenant_id = item.tenant_id
             AND src.exam_version_id = :source
             AND src.question_version_id = item.question_version_id
            WHERE v.tenant_id = :tenant AND v.assessment_id = :assessment
            ORDER BY item.position, item.id
        """),
        {
            "tenant": tenant_id,
            "assessment": assessment_id,
            "source": source_exam_version_id,
        },
    )
    return [row[0] for row in rows]
