"""Persistence for enrollment PINs, access sessions, attempts and answers."""

import json
from dataclasses import dataclass
from datetime import datetime, timedelta
from decimal import Decimal
from typing import Any
from uuid import UUID

from sqlalchemy import text
from sqlalchemy.engine import Connection

from app.attempts import domain

ACCESS_SESSION_SECONDS = 30 * 60
IDEMPOTENCY_SECONDS = 24 * 60 * 60


class AttemptNotFound(Exception):
    """The attempt does not exist for this tenant and student."""


class ItemNotFound(Exception):
    """The item does not belong to this attempt."""


class WindowClosed(Exception):
    """The assignment window does not allow starting or accessing."""


class AttemptClosed(Exception):
    """The attempt is no longer active."""


class AttemptPaused(Exception):
    """The attempt is paused and rejects autosave."""


class RevisionConflict(Exception):
    def __init__(self, current: int):
        super().__init__("revision conflict")
        self.current = current


class SubmitConflict(Exception):
    """A different request already used this submit context."""


class ReceiptUnavailable(Exception):
    """The attempt has no submitted receipt yet."""


@dataclass(frozen=True)
class Session:
    id: UUID
    tenant_id: UUID
    assignment_id: UUID
    enrollment_id: UUID
    student_id: UUID
    expires_at: datetime


@dataclass(frozen=True)
class AccessGrant:
    session: Session
    first_name: str
    last_name: str
    starts_at: datetime
    ends_at: datetime


@dataclass(frozen=True)
class PinTarget:
    enrollment_id: UUID
    student_id: UUID
    external_id: str
    first_name: str
    last_name: str


@dataclass(frozen=True)
class AttemptHeader:
    id: UUID
    status: str
    started_at: datetime
    deadline_at: datetime
    submitted_at: datetime | None
    assignment_code: str
    exam_version: int
    paused_at: datetime | None = None
    extra_attempts: int = 0


@dataclass(frozen=True)
class AttemptItem:
    item_id: UUID
    position: int
    type: str
    stem: str
    body: dict
    points: Decimal
    max_points: Decimal


@dataclass(frozen=True)
class SavedAnswer:
    item_id: UUID
    response: Any
    revision: int
    server_received_at: datetime


@dataclass(frozen=True)
class AttemptState:
    header: AttemptHeader
    items: list[AttemptItem]
    answers: list[SavedAnswer]


def grant_access(
    conn: Connection,
    slug: str,
    code: str,
    nie: str,
    pin: bytes,
    token: bytes,
) -> AccessGrant | None:
    row = conn.execute(
        text("""
            SELECT t.id AS tenant_id, a.id AS assignment_id, a.starts_at,
                   a.ends_at, e.id AS enrollment_id, s.id AS student_id,
                   s.first_name, s.last_name
            FROM tenants AS t
            JOIN assignments AS a
              ON a.tenant_id = t.id AND a.code = :code
            JOIN enrollments AS e
              ON e.tenant_id = a.tenant_id AND e.group_id = a.group_id
            JOIN students AS s
              ON s.tenant_id = e.tenant_id AND s.id = e.student_id
             AND s.external_id = :nie
            JOIN enrollment_pins AS p
              ON p.tenant_id = e.tenant_id AND p.enrollment_id = e.id
             AND p.pin_digest = :pin
            WHERE t.slug = :slug AND t.status = 'active'
        """),
        {"slug": slug, "code": code, "nie": nie, "pin": pin},
    ).one_or_none()
    if row is None:
        return None
    now = conn.scalar(text("SELECT now()"))
    if not row.starts_at <= now < row.ends_at:
        raise WindowClosed
    expires_at = now + timedelta(seconds=ACCESS_SESSION_SECONDS)
    session_id = conn.scalar(
        text("""
            INSERT INTO access_sessions
                (id, tenant_id, assignment_id, enrollment_id, student_id,
                 token_digest, expires_at)
            VALUES
                (gen_random_uuid(), :tenant, :assignment, :enrollment,
                 :student, :token, :expires_at)
            RETURNING id
        """),
        {
            "tenant": row.tenant_id,
            "assignment": row.assignment_id,
            "enrollment": row.enrollment_id,
            "student": row.student_id,
            "token": token,
            "expires_at": expires_at,
        },
    )
    return AccessGrant(
        session=Session(
            id=session_id,
            tenant_id=row.tenant_id,
            assignment_id=row.assignment_id,
            enrollment_id=row.enrollment_id,
            student_id=row.student_id,
            expires_at=expires_at,
        ),
        first_name=row.first_name,
        last_name=row.last_name,
        starts_at=row.starts_at,
        ends_at=row.ends_at,
    )


def revoke_enrollment_sessions(
    conn: Connection, tenant_id: UUID, enrollment_ids: list[UUID]
) -> None:
    if not enrollment_ids:
        return
    conn.execute(
        text("""
            UPDATE access_sessions
            SET revoked_at = now()
            WHERE tenant_id = :tenant
              AND enrollment_id = ANY(CAST(:enrollments AS uuid[]))
              AND revoked_at IS NULL
        """),
        {
            "tenant": tenant_id,
            "enrollments": [str(enrollment) for enrollment in enrollment_ids],
        },
    )


def read_session(conn: Connection, token: bytes) -> Session | None:
    row = conn.execute(
        text("""
            SELECT s.id, s.tenant_id, s.assignment_id, s.enrollment_id,
                   s.student_id, s.expires_at
            FROM access_sessions AS s
            JOIN tenants AS t ON t.id = s.tenant_id AND t.status = 'active'
            WHERE s.token_digest = :token
              AND s.revoked_at IS NULL
              AND s.expires_at > now()
        """),
        {"token": token},
    ).one_or_none()
    return Session(*row) if row else None


def group_enrollments(
    conn: Connection, tenant_id: UUID, group_id: UUID
) -> list[PinTarget]:
    rows = conn.execute(
        text("""
            SELECT e.id, s.id, s.external_id, s.first_name, s.last_name
            FROM enrollments AS e
            JOIN students AS s
              ON s.tenant_id = e.tenant_id AND s.id = e.student_id
            WHERE e.tenant_id = :tenant AND e.group_id = :group
            ORDER BY s.last_name, s.first_name, s.external_id, e.id
        """),
        {"tenant": tenant_id, "group": group_id},
    )
    return [
        PinTarget(
            enrollment_id=row[0],
            student_id=row[1],
            external_id=row[2],
            first_name=row[3],
            last_name=row[4],
        )
        for row in rows
    ]


def upsert_pins(
    conn: Connection, tenant_id: UUID, entries: list[tuple[UUID, bytes]]
) -> None:
    if not entries:
        return
    conn.execute(
        text("""
            INSERT INTO enrollment_pins (id, tenant_id, enrollment_id, pin_digest)
            VALUES (gen_random_uuid(), :tenant, :enrollment, :digest)
            ON CONFLICT (tenant_id, enrollment_id) DO UPDATE
                SET pin_digest = EXCLUDED.pin_digest, rotated_at = now()
        """),
        [
            {"tenant": tenant_id, "enrollment": enrollment, "digest": digest}
            for enrollment, digest in entries
        ],
    )


def _assignment(conn: Connection, session: Session):
    return conn.execute(
        text("""
            SELECT a.id, a.exam_version_id, v.version, a.code, a.starts_at,
                   a.ends_at, a.duration_seconds, a.max_attempts, a.policy
            FROM assignments AS a
            JOIN exam_versions AS v
              ON v.tenant_id = a.tenant_id AND v.id = a.exam_version_id
            WHERE a.tenant_id = :tenant AND a.id = :assignment
            FOR UPDATE OF a
        """),
        {"tenant": session.tenant_id, "assignment": session.assignment_id},
    ).one_or_none()


def _header(
    conn: Connection, tenant_id: UUID, student_id: UUID, attempt_id: UUID
) -> AttemptHeader | None:
    row = conn.execute(
        text("""
            SELECT att.id, att.status, att.started_at, att.deadline_at,
                   att.submitted_at, a.code, v.version, att.paused_at,
                   att.extra_attempts
            FROM attempts AS att
            JOIN assignments AS a
              ON a.tenant_id = att.tenant_id AND a.id = att.assignment_id
            JOIN exam_versions AS v
              ON v.tenant_id = a.tenant_id AND v.id = a.exam_version_id
            WHERE att.tenant_id = :tenant
              AND att.student_id = :student
              AND att.id = :attempt
        """),
        {"tenant": tenant_id, "student": student_id, "attempt": attempt_id},
    ).one_or_none()
    return AttemptHeader(*row) if row else None


def start_attempt(conn: Connection, session: Session) -> AttemptHeader | None:
    assignment = _assignment(conn, session)
    if assignment is None:
        raise WindowClosed
    now = conn.scalar(text("SELECT now()"))
    if now < assignment.starts_at or now >= assignment.ends_at:
        raise WindowClosed
    accommodation = conn.scalar(
        text("""
            SELECT accommodation FROM enrollments
            WHERE tenant_id = :tenant AND id = :enrollment
            FOR UPDATE
        """),
        {"tenant": session.tenant_id, "enrollment": session.enrollment_id},
    )
    active = conn.execute(
        text("""
            SELECT id, deadline_at, paused_at FROM attempts
            WHERE tenant_id = :tenant
              AND assignment_id = :assignment
              AND student_id = :student
              AND status = 'active'
            ORDER BY attempt_no DESC
            LIMIT 1
            FOR UPDATE
        """),
        {
            "tenant": session.tenant_id,
            "assignment": session.assignment_id,
            "student": session.student_id,
        },
    ).one_or_none()
    if active is not None:
        effective = (
            active.deadline_at + (now - active.paused_at)
            if active.paused_at is not None
            else active.deadline_at
        )
        if now < effective:
            header = _header(conn, session.tenant_id, session.student_id, active.id)
            if header is not None:
                return header
            raise AttemptNotFound
        conn.execute(
            text("""
                UPDATE attempts SET status = 'expired'
                WHERE tenant_id = :tenant AND id = :attempt
                  AND status = 'active'
            """),
            {"tenant": session.tenant_id, "attempt": active.id},
        )
    used = conn.scalar(
        text("""
            SELECT count(*) FROM attempts
            WHERE tenant_id = :tenant
              AND assignment_id = :assignment
              AND student_id = :student
        """),
        {
            "tenant": session.tenant_id,
            "assignment": session.assignment_id,
            "student": session.student_id,
        },
    )
    if used >= assignment.max_attempts:
        extra = conn.scalar(
            text("""
                SELECT COALESCE(sum(extra_attempts), 0) FROM attempts
                WHERE tenant_id = :tenant
                  AND assignment_id = :assignment
                  AND student_id = :student
            """),
            {
                "tenant": session.tenant_id,
                "assignment": session.assignment_id,
                "student": session.student_id,
            },
        )
        if used >= assignment.max_attempts + int(extra or 0):
            # The expiry above is committed before the caller answers 409.
            return None
    attempt_no = conn.scalar(
        text("""
            SELECT COALESCE(max(attempt_no), 0) + 1 FROM attempts
            WHERE tenant_id = :tenant
              AND assignment_id = :assignment
              AND student_id = :student
        """),
        {
            "tenant": session.tenant_id,
            "assignment": session.assignment_id,
            "student": session.student_id,
        },
    )
    deadline_at = domain.deadline(
        now, assignment.duration_seconds, assignment.ends_at, accommodation
    )
    attempt_id = conn.scalar(
        text("""
            INSERT INTO attempts
                (id, tenant_id, assignment_id, enrollment_id, student_id,
                 attempt_no, status, started_at, deadline_at, last_seen_at)
            VALUES
                (gen_random_uuid(), :tenant, :assignment, :enrollment,
                 :student, :attempt_no, 'active', :started_at, :deadline_at,
                 :started_at)
            RETURNING id
        """),
        {
            "tenant": session.tenant_id,
            "assignment": session.assignment_id,
            "enrollment": session.enrollment_id,
            "student": session.student_id,
            "attempt_no": attempt_no,
            "started_at": now,
            "deadline_at": deadline_at,
        },
    )
    items = conn.execute(
        text("""
            SELECT question_version_id, max_points, position
            FROM version_items
            WHERE tenant_id = :tenant AND exam_version_id = :version
            ORDER BY position, id
        """),
        {"tenant": session.tenant_id, "version": assignment.exam_version_id},
    ).all()
    ordered = domain.ordered_items(list(items), assignment.policy)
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
                "tenant": session.tenant_id,
                "attempt": attempt_id,
                "question_version": item.question_version_id,
                "position": position,
                "max_points": item.max_points,
            }
            for position, item in enumerate(ordered)
        ],
    )
    return AttemptHeader(
        id=attempt_id,
        status="active",
        started_at=now,
        deadline_at=deadline_at,
        submitted_at=None,
        assignment_code=assignment.code,
        exam_version=assignment.version,
    )


def attempt_state(
    conn: Connection,
    tenant_id: UUID,
    student_id: UUID,
    attempt_id: UUID,
    *,
    touch: bool,
) -> AttemptState | None:
    if touch:
        conn.execute(
            text("""
                UPDATE attempts
                SET last_seen_at = now(),
                    status = CASE
                        WHEN status = 'active' AND now() >= deadline_at
                             + CASE WHEN paused_at IS NOT NULL
                                    THEN now() - paused_at
                                    ELSE interval '0' END
                        THEN 'expired' ELSE status END
                WHERE tenant_id = :tenant
                  AND student_id = :student
                  AND id = :attempt
            """),
            {"tenant": tenant_id, "student": student_id, "attempt": attempt_id},
        )
    header = _header(conn, tenant_id, student_id, attempt_id)
    if header is None:
        return None
    item_rows = conn.execute(
        text("""
            SELECT i.id, i.position, qv.type, qv.stem, qv.body, qv.points,
                   i.max_points
            FROM attempt_items AS i
            JOIN question_versions AS qv
              ON qv.tenant_id = i.tenant_id
             AND qv.id = i.question_version_id
            WHERE i.tenant_id = :tenant AND i.attempt_id = :attempt
            ORDER BY i.position, i.id
        """),
        {"tenant": tenant_id, "attempt": attempt_id},
    )
    answer_rows = conn.execute(
        text("""
            SELECT i.id, a.response, a.revision, a.server_received_at
            FROM answers AS a
            JOIN attempt_items AS i
              ON i.tenant_id = a.tenant_id AND i.id = a.attempt_item_id
            WHERE i.tenant_id = :tenant AND i.attempt_id = :attempt
            ORDER BY i.position, i.id
        """),
        {"tenant": tenant_id, "attempt": attempt_id},
    )
    return AttemptState(
        header=header,
        items=[
            AttemptItem(
                item_id=row[0],
                position=row[1],
                type=row[2],
                stem=row[3],
                body=row[4],
                points=row[5],
                max_points=row[6],
            )
            for row in item_rows
        ],
        answers=[
            SavedAnswer(
                item_id=row[0],
                response=row[1],
                revision=row[2],
                server_received_at=row[3],
            )
            for row in answer_rows
        ],
    )


def save_answer(
    conn: Connection,
    tenant_id: UUID,
    student_id: UUID,
    attempt_id: UUID,
    item_id: UUID,
    response: Any,
    expected_revision: int | None,
) -> tuple[int, datetime] | None:
    attempt = conn.execute(
        text("""
            SELECT status, deadline_at, paused_at FROM attempts
            WHERE tenant_id = :tenant
              AND student_id = :student
              AND id = :attempt
            FOR UPDATE
        """),
        {"tenant": tenant_id, "student": student_id, "attempt": attempt_id},
    ).one_or_none()
    if attempt is None:
        raise AttemptNotFound
    if attempt.status == "expired":
        return None
    if attempt.status != "active":
        raise AttemptClosed
    if attempt.paused_at is not None:
        raise AttemptPaused
    now = conn.scalar(text("SELECT now()"))
    if now >= attempt.deadline_at:
        conn.execute(
            text("""
                UPDATE attempts SET status = 'expired'
                WHERE tenant_id = :tenant AND id = :attempt
                  AND status = 'active'
            """),
            {"tenant": tenant_id, "attempt": attempt_id},
        )
        return None
    item = conn.execute(
        text("""
            SELECT id FROM attempt_items
            WHERE tenant_id = :tenant
              AND attempt_id = :attempt
              AND id = :item
        """),
        {"tenant": tenant_id, "attempt": attempt_id, "item": item_id},
    ).one_or_none()
    if item is None:
        raise ItemNotFound
    payload = json.dumps(response, separators=(",", ":"))
    current = conn.execute(
        text("""
            SELECT revision FROM answers
            WHERE tenant_id = :tenant AND attempt_item_id = :item
            FOR UPDATE
        """),
        {"tenant": tenant_id, "item": item_id},
    ).one_or_none()
    if current is None:
        if expected_revision not in (None, 0):
            raise RevisionConflict(0)
        row = conn.execute(
            text("""
                INSERT INTO answers
                    (id, tenant_id, attempt_item_id, response, revision,
                     server_received_at, updated_at)
                VALUES
                    (gen_random_uuid(), :tenant, :item,
                     CAST(:response AS jsonb), 1, now(), now())
                RETURNING revision, server_received_at
            """),
            {"tenant": tenant_id, "item": item_id, "response": payload},
        ).one()
    else:
        if expected_revision is not None and expected_revision != current.revision:
            raise RevisionConflict(current.revision)
        row = conn.execute(
            text("""
                UPDATE answers
                SET response = CAST(:response AS jsonb),
                    revision = revision + 1,
                    server_received_at = now(),
                    updated_at = now()
                WHERE tenant_id = :tenant AND attempt_item_id = :item
                RETURNING revision, server_received_at
            """),
            {"tenant": tenant_id, "item": item_id, "response": payload},
        ).one()
    conn.execute(
        text("""
            UPDATE attempts SET last_seen_at = now()
            WHERE tenant_id = :tenant AND id = :attempt
        """),
        {"tenant": tenant_id, "attempt": attempt_id},
    )
    return row.revision, row.server_received_at


def receipt_payload(
    attempt_id: UUID,
    submitted_at: datetime,
    exam_version: int,
    status: str,
    assignment_code: str,
) -> dict[str, Any]:
    return {
        "attempt_id": str(attempt_id),
        "submitted_at": submitted_at.isoformat(),
        "exam_version": exam_version,
        "status": status,
        "assignment_code": assignment_code,
    }


def submit_attempt(
    conn: Connection,
    tenant_id: UUID,
    student_id: UUID,
    attempt_id: UUID,
    key: str,
    request_hash: str,
) -> dict[str, Any] | None:
    attempt = conn.execute(
        text("""
            SELECT att.id, att.status, att.deadline_at, att.paused_at,
                   a.code, v.version
            FROM attempts AS att
            JOIN assignments AS a
              ON a.tenant_id = att.tenant_id AND a.id = att.assignment_id
            JOIN exam_versions AS v
              ON v.tenant_id = a.tenant_id AND v.id = a.exam_version_id
            WHERE att.tenant_id = :tenant
              AND att.student_id = :student
              AND att.id = :attempt
            FOR UPDATE OF att
        """),
        {"tenant": tenant_id, "student": student_id, "attempt": attempt_id},
    ).one_or_none()
    if attempt is None:
        raise AttemptNotFound
    record = conn.execute(
        text("""
            SELECT request_hash, response FROM idempotency_records
            WHERE tenant_id = :tenant AND scope = :scope AND key = :key
            FOR UPDATE
        """),
        {"tenant": tenant_id, "scope": f"submit:{attempt_id}", "key": key},
    ).one_or_none()
    if record is not None:
        if record.request_hash == request_hash:
            return record.response
        raise SubmitConflict
    if attempt.status in ("submitted", "graded"):
        raise SubmitConflict
    now = conn.scalar(text("SELECT now()"))
    paused_elapsed = (
        max(0, int((now - attempt.paused_at).total_seconds()))
        if attempt.paused_at is not None
        else 0
    )
    effective = (
        attempt.deadline_at + (now - attempt.paused_at)
        if attempt.paused_at is not None
        else attempt.deadline_at
    )
    if attempt.status == "expired" or now >= effective:
        if attempt.status == "active":
            conn.execute(
                text("""
                    UPDATE attempts SET status = 'expired'
                    WHERE tenant_id = :tenant AND id = :attempt
                      AND status = 'active'
                """),
                {"tenant": tenant_id, "attempt": attempt_id},
            )
        return None
    submitted_at = conn.scalar(
        text("""
            UPDATE attempts
            SET status = 'submitted', submitted_at = now(), last_seen_at = now(),
                paused_seconds = paused_seconds + :elapsed,
                paused_at = NULL
            WHERE tenant_id = :tenant AND id = :attempt
            RETURNING submitted_at
        """),
        {
            "elapsed": paused_elapsed,
            "tenant": tenant_id,
            "attempt": attempt_id,
        },
    )
    receipt = receipt_payload(
        attempt.id,
        submitted_at,
        attempt.version,
        "submitted",
        attempt.code,
    )
    conn.execute(
        text("""
            INSERT INTO idempotency_records
                (id, tenant_id, scope, key, request_hash, response, expires_at)
            VALUES
                (gen_random_uuid(), :tenant, :scope, :key, :request_hash,
                 CAST(:response AS jsonb), :expires_at)
        """),
        {
            "tenant": tenant_id,
            "scope": f"submit:{attempt_id}",
            "key": key,
            "request_hash": request_hash,
            "response": json.dumps(receipt, separators=(",", ":")),
            "expires_at": now + timedelta(seconds=IDEMPOTENCY_SECONDS),
        },
    )
    return receipt


def receipt(
    conn: Connection,
    tenant_id: UUID,
    student_id: UUID,
    attempt_id: UUID,
) -> dict[str, Any]:
    header = _header(conn, tenant_id, student_id, attempt_id)
    if header is None:
        raise AttemptNotFound
    if header.status not in ("submitted", "graded") or header.submitted_at is None:
        raise ReceiptUnavailable
    return receipt_payload(
        header.id,
        header.submitted_at,
        header.exam_version,
        header.status,
        header.assignment_code,
    )
