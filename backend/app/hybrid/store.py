"""Persistence for print variants, paper sheets and idempotent entries."""

import json
from dataclasses import dataclass
from datetime import datetime
from decimal import Decimal
from typing import Any
from uuid import UUID, uuid4

from sqlalchemy import text
from sqlalchemy.engine import Connection

from app.grading import domain as grading_domain
from app.grading import store as grading_store
from app.hybrid import domain


class EntryConflict(Exception):
    """A different paper entry already used this idempotency key."""


class InvalidEntry(Exception):
    """The paper entry cannot be applied to the sheet."""


class SheetAlreadyEntered(Exception):
    """The sheet already has a paper entry and cannot be reassigned."""


class StudentSheetConflict(Exception):
    """The student already owns another sheet for this variant."""


@dataclass(frozen=True)
class Variant:
    id: UUID
    exam_version_id: UUID
    label: str
    item_count: int
    created_at: datetime


@dataclass(frozen=True)
class VariantItem:
    item_id: UUID
    position: int
    question_version_id: UUID
    type: str
    max_points: Decimal
    option_order: list[str] | None
    stem: str
    body: dict


@dataclass(frozen=True)
class VersionItem:
    question_version_id: UUID
    position: int
    max_points: Decimal
    type: str
    body: dict


@dataclass(frozen=True)
class StudentInfo:
    id: UUID
    external_id: str
    first_name: str
    last_name: str


@dataclass(frozen=True)
class AttemptInfo:
    id: UUID
    status: str
    earned_points: Decimal | None
    max_points: Decimal | None
    score: Decimal | None


@dataclass(frozen=True)
class PaperSheet:
    id: UUID
    code: str
    assignment_id: UUID
    assignment_code: str
    group_id: UUID
    group_owner_id: UUID
    duration_seconds: int
    variant_id: UUID
    variant_label: str
    exam_version_id: UUID
    student: StudentInfo | None
    attempt: AttemptInfo | None
    created_at: datetime


_SHEET_COLUMNS = """
    ps.id, ps.code, ps.assignment_id, a.code, a.group_id, g.owner_user_id,
    a.duration_seconds, ps.variant_id, v.label, v.exam_version_id,
    s.id, s.external_id, s.first_name, s.last_name,
    att.id, att.status, att.earned_points, att.max_points, att.score,
    ps.created_at
"""

_SHEET_JOINS = """
    FROM paper_sheets AS ps
    JOIN assignments AS a
      ON a.tenant_id = ps.tenant_id AND a.id = ps.assignment_id
    JOIN groups AS g
      ON g.tenant_id = a.tenant_id AND g.id = a.group_id
    JOIN print_variants AS v
      ON v.tenant_id = ps.tenant_id AND v.id = ps.variant_id
    LEFT JOIN students AS s
      ON s.tenant_id = ps.tenant_id AND s.id = ps.student_id
    LEFT JOIN LATERAL (
        SELECT att.id, att.status, att.earned_points, att.max_points,
               att.score
        FROM attempts AS att
        WHERE att.tenant_id = ps.tenant_id
          AND att.assignment_id = ps.assignment_id
          AND att.student_id = ps.student_id
        ORDER BY att.attempt_no DESC, att.id DESC
        LIMIT 1
    ) AS att ON true
"""


def _row_sheet(row) -> PaperSheet:
    student = (
        StudentInfo(
            id=row[10], external_id=row[11], first_name=row[12], last_name=row[13]
        )
        if row[10] is not None
        else None
    )
    attempt = (
        AttemptInfo(
            id=row[14],
            status=row[15],
            earned_points=row[16],
            max_points=row[17],
            score=row[18],
        )
        if row[14] is not None
        else None
    )
    return PaperSheet(
        id=row[0],
        code=row[1],
        assignment_id=row[2],
        assignment_code=row[3],
        group_id=row[4],
        group_owner_id=row[5],
        duration_seconds=row[6],
        variant_id=row[7],
        variant_label=row[8],
        exam_version_id=row[9],
        student=student,
        attempt=attempt,
        created_at=row[19],
    )


def tenant_name(conn: Connection, tenant_id: UUID) -> str:
    return conn.scalar(
        text("SELECT name FROM tenants WHERE id = :tenant"),
        {"tenant": tenant_id},
    )


def version_items(
    conn: Connection, tenant_id: UUID, exam_version_id: UUID
) -> list[VersionItem]:
    rows = conn.execute(
        text("""
            SELECT i.question_version_id, i.position, i.max_points, qv.type,
                   qv.body
            FROM version_items AS i
            JOIN question_versions AS qv
              ON qv.tenant_id = i.tenant_id
             AND qv.id = i.question_version_id
            WHERE i.tenant_id = :tenant AND i.exam_version_id = :version
            ORDER BY i.position, i.id
        """),
        {"tenant": tenant_id, "version": exam_version_id},
    )
    return [
        VersionItem(
            question_version_id=row[0],
            position=row[1],
            max_points=row[2],
            type=row[3],
            body=row[4],
        )
        for row in rows
    ]


def create_variant(
    conn: Connection,
    tenant_id: UUID,
    exam_version_id: UUID,
    label: str,
    seed: int,
    created_by: UUID,
) -> tuple[UUID, bool]:
    row = conn.execute(
        text("""
            INSERT INTO print_variants
                (id, tenant_id, exam_version_id, label, seed, created_by)
            VALUES
                (gen_random_uuid(), :tenant, :version, :label, :seed, :created_by)
            ON CONFLICT (tenant_id, exam_version_id, label) DO NOTHING
            RETURNING id
        """),
        {
            "tenant": tenant_id,
            "version": exam_version_id,
            "label": label,
            "seed": seed,
            "created_by": created_by,
        },
    ).one_or_none()
    if row is not None:
        return row.id, True
    existing = conn.execute(
        text("""
            SELECT id FROM print_variants
            WHERE tenant_id = :tenant AND exam_version_id = :version
              AND label = :label
        """),
        {"tenant": tenant_id, "version": exam_version_id, "label": label},
    ).one()
    return existing.id, False


def insert_variant_items(
    conn: Connection,
    tenant_id: UUID,
    variant_id: UUID,
    seed: int,
    label: str,
    sources: list[VersionItem],
) -> None:
    if not sources:
        raise InvalidEntry("the exam version has no items")
    order = domain.item_order(seed, label, len(sources))
    rows: list[dict[str, Any]] = []
    for position, source_index in enumerate(order):
        source = sources[source_index]
        options = None
        if source.type in domain.CHOICE_TYPES and isinstance(source.body, dict):
            entries = source.body.get("options")
            if isinstance(entries, list) and entries:
                identifiers = [
                    entry["id"]
                    for entry in entries
                    if isinstance(entry, dict) and isinstance(entry.get("id"), str)
                ]
                if len(identifiers) == len(entries):
                    options = json.dumps(
                        domain.option_order(seed, label, position, identifiers),
                        separators=(",", ":"),
                    )
        rows.append(
            {
                "tenant": tenant_id,
                "variant": variant_id,
                "position": position,
                "question_version": source.question_version_id,
                "max_points": source.max_points,
                "option_order": options,
            }
        )
    conn.execute(
        text("""
            INSERT INTO print_variant_items
                (id, tenant_id, variant_id, position, question_version_id,
                 max_points, option_order)
            VALUES
                (gen_random_uuid(), :tenant, :variant, :position,
                 :question_version, :max_points,
                 CAST(:option_order AS jsonb))
        """),
        rows,
    )


def variants(conn: Connection, tenant_id: UUID, exam_version_id: UUID) -> list[Variant]:
    rows = conn.execute(
        text("""
            SELECT v.id, v.exam_version_id, v.label, count(i.id), v.created_at
            FROM print_variants AS v
            LEFT JOIN print_variant_items AS i
              ON i.tenant_id = v.tenant_id AND i.variant_id = v.id
            WHERE v.tenant_id = :tenant AND v.exam_version_id = :version
            GROUP BY v.id, v.exam_version_id, v.label, v.created_at
            ORDER BY v.label
        """),
        {"tenant": tenant_id, "version": exam_version_id},
    )
    return [
        Variant(
            id=row[0],
            exam_version_id=row[1],
            label=row[2],
            item_count=row[3],
            created_at=row[4],
        )
        for row in rows
    ]


def variant(conn: Connection, tenant_id: UUID, variant_id: UUID) -> Variant | None:
    row = conn.execute(
        text("""
            SELECT v.id, v.exam_version_id, v.label, count(i.id), v.created_at
            FROM print_variants AS v
            LEFT JOIN print_variant_items AS i
              ON i.tenant_id = v.tenant_id AND i.variant_id = v.id
            WHERE v.tenant_id = :tenant AND v.id = :variant
            GROUP BY v.id, v.exam_version_id, v.label, v.created_at
        """),
        {"tenant": tenant_id, "variant": variant_id},
    ).one_or_none()
    if row is None:
        return None
    return Variant(
        id=row[0],
        exam_version_id=row[1],
        label=row[2],
        item_count=row[3],
        created_at=row[4],
    )


def variant_by_label(
    conn: Connection, tenant_id: UUID, exam_version_id: UUID, label: str
) -> Variant | None:
    row = conn.execute(
        text("""
            SELECT v.id, v.exam_version_id, v.label, count(i.id), v.created_at
            FROM print_variants AS v
            LEFT JOIN print_variant_items AS i
              ON i.tenant_id = v.tenant_id AND i.variant_id = v.id
            WHERE v.tenant_id = :tenant AND v.exam_version_id = :version
              AND v.label = :label
            GROUP BY v.id, v.exam_version_id, v.label, v.created_at
        """),
        {"tenant": tenant_id, "version": exam_version_id, "label": label},
    ).one_or_none()
    if row is None:
        return None
    return Variant(
        id=row[0],
        exam_version_id=row[1],
        label=row[2],
        item_count=row[3],
        created_at=row[4],
    )


def variant_items(
    conn: Connection, tenant_id: UUID, variant_id: UUID
) -> list[VariantItem]:
    rows = conn.execute(
        text("""
            SELECT i.id, i.position, i.question_version_id, qv.type,
                   i.max_points, i.option_order, qv.stem, qv.body
            FROM print_variant_items AS i
            JOIN question_versions AS qv
              ON qv.tenant_id = i.tenant_id
             AND qv.id = i.question_version_id
            WHERE i.tenant_id = :tenant AND i.variant_id = :variant
            ORDER BY i.position, i.id
        """),
        {"tenant": tenant_id, "variant": variant_id},
    )
    return [
        VariantItem(
            item_id=row[0],
            position=row[1],
            question_version_id=row[2],
            type=row[3],
            max_points=row[4],
            option_order=row[5],
            stem=row[6],
            body=row[7],
        )
        for row in rows
    ]


def enrollment(
    conn: Connection,
    tenant_id: UUID,
    group_id: UUID,
    student_id: UUID,
) -> UUID | None:
    return conn.scalar(
        text("""
            SELECT id FROM enrollments
            WHERE tenant_id = :tenant AND group_id = :group
              AND student_id = :student
        """),
        {"tenant": tenant_id, "group": group_id, "student": student_id},
    )


def sheet_for_student(
    conn: Connection,
    tenant_id: UUID,
    assignment_id: UUID,
    variant_id: UUID,
    student_id: UUID,
) -> UUID | None:
    return conn.scalar(
        text("""
            SELECT id FROM paper_sheets
            WHERE tenant_id = :tenant AND assignment_id = :assignment
              AND variant_id = :variant AND student_id = :student
        """),
        {
            "tenant": tenant_id,
            "assignment": assignment_id,
            "variant": variant_id,
            "student": student_id,
        },
    )


def create_sheet(
    conn: Connection,
    tenant_id: UUID,
    assignment_id: UUID,
    variant_id: UUID,
    student_id: UUID | None,
    created_by: UUID,
) -> UUID:
    if student_id is not None:
        existing = sheet_for_student(
            conn, tenant_id, assignment_id, variant_id, student_id
        )
        if existing is not None:
            return existing
    for _ in range(12):
        code = domain.sheet_code()
        row = conn.execute(
            text("""
                INSERT INTO paper_sheets
                    (id, tenant_id, assignment_id, variant_id, code,
                     student_id, created_by)
                VALUES
                    (gen_random_uuid(), :tenant, :assignment, :variant, :code,
                     :student, :created_by)
                ON CONFLICT (tenant_id, code) DO NOTHING
                RETURNING id
            """),
            {
                "tenant": tenant_id,
                "assignment": assignment_id,
                "variant": variant_id,
                "code": code,
                "student": student_id,
                "created_by": created_by,
            },
        ).one_or_none()
        if row is not None:
            return row.id
    raise InvalidEntry("could not allocate a sheet code")


def sheet(
    conn: Connection, tenant_id: UUID, sheet_id: UUID, *, lock: bool = False
) -> PaperSheet | None:
    row = conn.execute(
        text(f"""
            SELECT {_SHEET_COLUMNS}
            {_SHEET_JOINS}
            WHERE ps.tenant_id = :tenant AND ps.id = :sheet
            {"FOR UPDATE OF ps" if lock else ""}
        """),
        {"tenant": tenant_id, "sheet": sheet_id},
    ).one_or_none()
    return _row_sheet(row) if row else None


def sheet_by_code(
    conn: Connection, tenant_id: UUID, code: str, *, lock: bool = False
) -> PaperSheet | None:
    row = conn.execute(
        text(f"""
            SELECT {_SHEET_COLUMNS}
            {_SHEET_JOINS}
            WHERE ps.tenant_id = :tenant AND ps.code = :code
            {"FOR UPDATE OF ps" if lock else ""}
        """),
        {"tenant": tenant_id, "code": code},
    ).one_or_none()
    return _row_sheet(row) if row else None


def sheets_for_assignment(
    conn: Connection,
    tenant_id: UUID,
    assignment_id: UUID,
    *,
    variant_id: UUID | None = None,
    enrolled_only: bool = False,
) -> list[PaperSheet]:
    filters = "ps.tenant_id = :tenant AND ps.assignment_id = :assignment"
    parameters: dict[str, Any] = {
        "tenant": tenant_id,
        "assignment": assignment_id,
    }
    if variant_id is not None:
        filters += " AND ps.variant_id = :variant"
        parameters["variant"] = variant_id
    if enrolled_only:
        filters += " AND ps.student_id IS NOT NULL"
    rows = conn.execute(
        text(f"""
            SELECT {_SHEET_COLUMNS}
            {_SHEET_JOINS}
            WHERE {filters}
            ORDER BY s.last_name NULLS LAST, s.first_name NULLS LAST,
                     ps.code
        """),
        parameters,
    )
    return [_row_sheet(row) for row in rows]


def assign_sheet(
    conn: Connection,
    tenant_id: UUID,
    current: PaperSheet,
    student_id: UUID,
    actor: UUID,
) -> UUID | None:
    entered = conn.scalar(
        text("""
            SELECT EXISTS (
                SELECT 1 FROM paper_entries
                WHERE tenant_id = :tenant AND sheet_id = :sheet
            )
        """),
        {"tenant": tenant_id, "sheet": current.id},
    )
    if entered:
        raise SheetAlreadyEntered
    existing = sheet_for_student(
        conn,
        tenant_id,
        current.assignment_id,
        current.variant_id,
        student_id,
    )
    if existing is not None and existing != current.id:
        raise StudentSheetConflict
    previous = current.student.id if current.student is not None else None
    conn.execute(
        text("""
            UPDATE paper_sheets
            SET student_id = :student
            WHERE tenant_id = :tenant AND id = :sheet
        """),
        {"tenant": tenant_id, "student": student_id, "sheet": current.id},
    )
    grading_store.insert_audit_event(
        conn,
        tenant_id,
        actor,
        "paper.assign",
        "paper_sheet",
        current.id,
        "success",
        uuid4(),
        {
            "sheet_code": current.code,
            "student_id": str(student_id),
            "previous_student_id": str(previous) if previous is not None else None,
            "outcome": "reassigned" if previous is not None else "assigned",
        },
    )
    return previous


def _create_attempt(conn: Connection, tenant_id: UUID, current: PaperSheet) -> UUID:
    if current.student is None:
        raise InvalidEntry("the sheet has no student assigned")
    enrollment_id = enrollment(conn, tenant_id, current.group_id, current.student.id)
    if enrollment_id is None:
        raise InvalidEntry("the student is not enrolled in the assignment group")
    attempt_no = conn.scalar(
        text("""
            SELECT COALESCE(max(attempt_no), 0) + 1 FROM attempts
            WHERE tenant_id = :tenant AND assignment_id = :assignment
              AND student_id = :student
        """),
        {
            "tenant": tenant_id,
            "assignment": current.assignment_id,
            "student": current.student.id,
        },
    )
    now = conn.scalar(text("SELECT now()"))
    attempt_id = conn.scalar(
        text("""
            INSERT INTO attempts
                (id, tenant_id, assignment_id, enrollment_id, student_id,
                 attempt_no, status, started_at, deadline_at, submitted_at,
                 last_seen_at)
            VALUES
                (gen_random_uuid(), :tenant, :assignment, :enrollment,
                 :student, :attempt_no, 'submitted', :now,
                 :now + :duration * interval '1 second', :now, :now)
            RETURNING id
        """),
        {
            "tenant": tenant_id,
            "assignment": current.assignment_id,
            "enrollment": enrollment_id,
            "student": current.student.id,
            "attempt_no": attempt_no,
            "now": now,
            "duration": current.duration_seconds,
        },
    )
    items = variant_items(conn, tenant_id, current.variant_id)
    conn.execute(
        text("""
            INSERT INTO attempt_items
                (id, tenant_id, attempt_id, question_version_id, position,
                 max_points)
            VALUES
                (gen_random_uuid(), :tenant, :attempt, :question_version,
                 :position, :max_points)
        """),
        [
            {
                "tenant": tenant_id,
                "attempt": attempt_id,
                "question_version": item.question_version_id,
                "position": item.position,
                "max_points": item.max_points,
            }
            for item in items
        ],
    )
    return attempt_id


def _attempt_for_sheet(
    conn: Connection, tenant_id: UUID, sheet_id: UUID
) -> UUID | None:
    return conn.scalar(
        text("""
            SELECT attempt_id FROM paper_entries
            WHERE tenant_id = :tenant AND sheet_id = :sheet
            ORDER BY created_at, id
            LIMIT 1
        """),
        {"tenant": tenant_id, "sheet": sheet_id},
    )


def record_entry(
    conn: Connection,
    tenant_id: UUID,
    current: PaperSheet,
    *,
    key: str,
    request_hash: str,
    answers: list[dict[str, Any]],
    entered_by: UUID,
) -> dict[str, Any]:
    existing = conn.execute(
        text("""
            SELECT request_hash, result FROM paper_entries
            WHERE tenant_id = :tenant AND sheet_id = :sheet
              AND idempotency_key = :key
            FOR UPDATE
        """),
        {"tenant": tenant_id, "sheet": current.id, "key": key},
    ).one_or_none()
    if existing is not None:
        if existing.request_hash == request_hash:
            return existing.result
        raise EntryConflict

    items = variant_items(conn, tenant_id, current.variant_id)
    by_id = {item.item_id: item for item in items}
    seen: set[UUID] = set()
    normalized: list[tuple[VariantItem, Any]] = []
    for answer in answers:
        item = by_id.get(answer["item_id"])
        if item is None:
            raise InvalidEntry("unknown item for this variant")
        if item.item_id in seen:
            raise InvalidEntry("duplicate item in the entry")
        seen.add(item.item_id)
        normalized.append((item, answer["response"]))

    attempt_id = _attempt_for_sheet(conn, tenant_id, current.id)
    outcome = "corrected"
    if attempt_id is None:
        attempt_id = _create_attempt(conn, tenant_id, current)
        outcome = "created"

    attempt_items = conn.execute(
        text("""
            SELECT id, question_version_id FROM attempt_items
            WHERE tenant_id = :tenant AND attempt_id = :attempt
        """),
        {"tenant": tenant_id, "attempt": attempt_id},
    ).all()
    mapping = {row[1]: row[0] for row in attempt_items}
    existing_answers = {
        row[0]: row[1]
        for row in conn.execute(
            text("""
                SELECT a.attempt_item_id, a.response
                FROM answers AS a
                JOIN attempt_items AS i
                  ON i.tenant_id = a.tenant_id AND i.id = a.attempt_item_id
                WHERE a.tenant_id = :tenant AND i.attempt_id = :attempt
            """),
            {"tenant": tenant_id, "attempt": attempt_id},
        )
    }
    written: list[UUID] = []
    for item, response in normalized:
        attempt_item_id = mapping.get(item.question_version_id)
        if attempt_item_id is None:
            raise InvalidEntry("the attempt is missing a variant item")
        if (
            attempt_item_id in existing_answers
            and existing_answers[attempt_item_id] == response
        ):
            continue
        conn.execute(
            text("""
                INSERT INTO answers
                    (id, tenant_id, attempt_item_id, response, revision,
                     server_received_at, updated_at)
                VALUES
                    (gen_random_uuid(), :tenant, :item,
                     CAST(:response AS jsonb), 1, now(), now())
                ON CONFLICT (attempt_item_id) DO UPDATE
                    SET response = EXCLUDED.response,
                        revision = answers.revision + 1,
                        server_received_at = now(),
                        updated_at = now()
            """),
            {
                "tenant": tenant_id,
                "item": attempt_item_id,
                "response": json.dumps(response, separators=(",", ":")),
            },
        )
        written.append(attempt_item_id)

    graded = grading_store.grading_items(conn, tenant_id, attempt_id)
    by_attempt_item = {item.item_id: item for item in graded}
    for attempt_item_id in written:
        item = by_attempt_item[attempt_item_id]
        earned = grading_domain.points(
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
            {
                "tenant": tenant_id,
                "answer": item.answer_id,
                "points": earned,
            },
        )
    totals = grading_store.recompute_attempt(conn, tenant_id, attempt_id)
    result = {
        "sheet_code": current.code,
        "attempt_id": str(attempt_id),
        "status": totals.status,
        "earned_points": domain.decimal_text(totals.earned_points),
        "max_points": domain.decimal_text(totals.max_points),
        "score": domain.decimal_text(totals.score),
        "graded_at": totals.graded_at.isoformat() if totals.graded_at else None,
        "item_count": len(normalized),
        "outcome": outcome,
    }
    conn.execute(
        text("""
            INSERT INTO paper_entries
                (id, tenant_id, sheet_id, attempt_id, entered_by,
                 idempotency_key, request_hash, result)
            VALUES
                (gen_random_uuid(), :tenant, :sheet, :attempt, :entered_by,
                 :key, :request_hash, CAST(:result AS jsonb))
        """),
        {
            "tenant": tenant_id,
            "sheet": current.id,
            "attempt": attempt_id,
            "entered_by": entered_by,
            "key": key,
            "request_hash": request_hash,
            "result": json.dumps(result, separators=(",", ":")),
        },
    )
    grading_store.insert_audit_event(
        conn,
        tenant_id,
        entered_by,
        "paper.entry",
        "paper_sheet",
        current.id,
        "success",
        uuid4(),
        {
            "sheet_code": current.code,
            "item_count": len(normalized),
            "outcome": outcome,
            "attempt_id": str(attempt_id),
        },
    )
    return result
