"""Persistence for live support events, incidents, messages and commands."""

import json
from dataclasses import dataclass
from datetime import datetime
from typing import Any
from uuid import UUID, uuid4

from sqlalchemy import text
from sqlalchemy.engine import Connection

from app.grading.store import insert_audit_event
from app.support import domain

_EFFECTIVE_DEADLINE = (
    "deadline_at + CASE WHEN paused_at IS NOT NULL "
    "THEN now() - paused_at ELSE interval '0' END"
)


class AttemptNotFound(Exception):
    """The attempt is not visible to the caller."""


class AttemptPaused(Exception):
    """The attempt is paused and rejects autosave."""


class CommandConflict(Exception):
    """The idempotency key was already used with a different request."""


class InvalidCommandState(Exception):
    def __init__(self, code: str, message: str):
        super().__init__(message)
        self.code = code
        self.message = message


class ItemAnswered(Exception):
    """The attempt item already has an answer."""


class ItemNotFound(Exception):
    """The attempt item is not part of this attempt."""


class QuestionVersionNotFound(Exception):
    """The replacement question version is not in the tenant."""


class QuestionTypeMismatch(Exception):
    """The replacement question type differs from the frozen item."""


class ItemConflict(Exception):
    """The replacement question version is already used by this attempt."""


class IncidentAlreadyResolved(Exception):
    """The incident is already resolved."""


@dataclass(frozen=True)
class EventInput:
    event_id: UUID
    type: str
    occurred_at: datetime
    payload: dict[str, Any]


@dataclass(frozen=True)
class AttemptRef:
    id: UUID
    tenant_id: UUID
    student_id: UUID
    assignment_id: UUID
    status: str
    deadline_at: datetime
    paused_at: datetime | None


@dataclass(frozen=True)
class IncidentRow:
    id: UUID
    attempt_id: UUID
    kind: str
    severity: str
    state: str
    occurrences: int
    first_occurred_at: datetime
    last_occurred_at: datetime
    resolved_by: UUID | None
    resolved_at: datetime | None
    resolution_note: str | None


@dataclass(frozen=True)
class MessageRow:
    id: UUID
    attempt_id: UUID
    author_user_id: UUID
    body: str
    created_at: datetime
    acknowledged_at: datetime | None


@dataclass(frozen=True)
class LiveAttemptRow:
    attempt_id: UUID
    assignment_id: UUID
    status: str
    external_id: str
    first_name: str
    last_name: str
    last_seen_at: datetime | None
    paused_at: datetime | None
    deadline_at: datetime
    answered: int
    total: int
    unread_messages: int


@dataclass(frozen=True)
class CommandScope:
    id: UUID
    status: str
    assignment_id: UUID
    group_owner_id: UUID | None
    deadline_at: datetime
    paused_at: datetime | None
    extra_attempts: int


@dataclass(frozen=True)
class IncidentScope:
    id: UUID
    state: str
    attempt_id: UUID
    assignment_id: UUID
    group_owner_id: UUID | None
    kind: str
    severity: str
    occurrences: int
    first_occurred_at: datetime
    last_occurred_at: datetime
    resolved_by: UUID | None
    resolved_at: datetime | None
    resolution_note: str | None


@dataclass(frozen=True)
class FrameNotification:
    assignment_id: UUID
    frame: dict[str, Any]


@dataclass(frozen=True)
class EventResult:
    accepted: int
    duplicates: int
    incidents: list[IncidentRow]
    notifications: list[FrameNotification]


@dataclass(frozen=True)
class CommandOutcome:
    id: UUID
    kind: str
    status: str
    result: dict[str, Any]
    created_at: datetime
    replayed: bool
    notification: FrameNotification | None


@dataclass(frozen=True)
class IncidentResolution:
    incident: IncidentRow
    notification: FrameNotification


@dataclass(frozen=True)
class SupportState:
    attempt_id: UUID
    status: str
    paused_at: datetime | None
    extra_attempts: int
    deadline_at: datetime
    messages: list[MessageRow]


@dataclass(frozen=True)
class TimelineData:
    attempt: dict[str, Any]
    events: list[dict[str, Any]]
    incidents: list[IncidentRow]
    messages: list[MessageRow]
    commands: list[dict[str, Any]]


@dataclass(frozen=True)
class Snapshot:
    sequence: int
    occurred_at: datetime
    payload: dict[str, Any]


def now(conn: Connection) -> datetime:
    return conn.scalar(text("SELECT now()"))


def allocate_sequence(
    conn: Connection,
    tenant_id: UUID,
    assignment_id: UUID,
    attempt_id: UUID | None = None,
) -> int:
    sequence = conn.scalar(
        text("""
            INSERT INTO assignment_sequences
                (tenant_id, assignment_id, last_sequence)
            VALUES (:tenant, :assignment, 1)
            ON CONFLICT (tenant_id, assignment_id) DO UPDATE
                SET last_sequence = assignment_sequences.last_sequence + 1
            RETURNING last_sequence
        """),
        {"tenant": tenant_id, "assignment": assignment_id},
    )
    if attempt_id is not None:
        conn.execute(
            text("""
                UPDATE attempts SET last_sequence = :sequence
                WHERE tenant_id = :tenant AND id = :attempt
            """),
            {
                "sequence": sequence,
                "tenant": tenant_id,
                "attempt": attempt_id,
            },
        )
    return int(sequence)


def _frame(
    frame_type: str,
    sequence: int,
    occurred_at: datetime,
    payload: dict[str, Any],
) -> dict[str, Any]:
    return {
        "event_id": str(uuid4()),
        "type": frame_type,
        "sequence": int(sequence),
        "occurred_at": occurred_at.isoformat(),
        "payload": payload,
    }


def _iso(value: datetime | None) -> str | None:
    return value.isoformat() if value is not None else None


def incident_view(row: IncidentRow) -> dict[str, Any]:
    return {
        "id": str(row.id),
        "attempt_id": str(row.attempt_id),
        "kind": row.kind,
        "severity": row.severity,
        "state": row.state,
        "occurrences": row.occurrences,
        "first_occurred_at": _iso(row.first_occurred_at),
        "last_occurred_at": _iso(row.last_occurred_at),
        "resolved_by": str(row.resolved_by) if row.resolved_by else None,
        "resolved_at": _iso(row.resolved_at),
        "resolution_note": row.resolution_note,
    }


def incident_summary(row: IncidentRow) -> dict[str, Any]:
    return {
        "id": str(row.id),
        "kind": row.kind,
        "severity": row.severity,
        "state": row.state,
        "occurrences": row.occurrences,
        "last_occurred_at": _iso(row.last_occurred_at),
    }


def event_summary(row: IncidentRow) -> dict[str, Any]:
    return {
        "id": str(row.id),
        "kind": row.kind,
        "state": row.state,
        "occurrences": row.occurrences,
    }


def message_view(row: MessageRow) -> dict[str, Any]:
    return {
        "id": str(row.id),
        "attempt_id": str(row.attempt_id),
        "author_user_id": str(row.author_user_id),
        "body": row.body,
        "created_at": _iso(row.created_at),
        "acknowledged_at": _iso(row.acknowledged_at),
    }


def command_view(row: Any) -> dict[str, Any]:
    return {
        "id": str(row.id),
        "attempt_id": str(row.attempt_id),
        "kind": row.kind,
        "motive": row.motive,
        "actor_user_id": str(row.actor_user_id),
        "status": row.status,
        "result": row.result,
        "created_at": _iso(row.created_at),
    }


def _incident_rows(rows: Any) -> list[IncidentRow]:
    return [
        IncidentRow(
            id=row[0],
            attempt_id=row[1],
            kind=row[2],
            severity=row[3],
            state=row[4],
            occurrences=row[5],
            first_occurred_at=row[6],
            last_occurred_at=row[7],
            resolved_by=row[8],
            resolved_at=row[9],
            resolution_note=row[10],
        )
        for row in rows
    ]


_INCIDENT_COLUMNS = """
    id, attempt_id, kind, severity, state, occurrences, first_occurred_at,
    last_occurred_at, resolved_by, resolved_at, resolution_note
"""


def _open_incidents(
    conn: Connection, tenant_id: UUID, attempt_ids: list[UUID]
) -> dict[UUID, list[IncidentRow]]:
    if not attempt_ids:
        return {}
    rows = conn.execute(
        text(f"""
            SELECT {_INCIDENT_COLUMNS}
            FROM incidents
            WHERE tenant_id = :tenant
              AND attempt_id = ANY(CAST(:attempts AS uuid[]))
              AND state = 'open'
            ORDER BY kind, id
        """),
        {
            "tenant": tenant_id,
            "attempts": [str(attempt_id) for attempt_id in attempt_ids],
        },
    )
    grouped: dict[UUID, list[IncidentRow]] = {}
    for incident in _incident_rows(rows):
        grouped.setdefault(incident.attempt_id, []).append(incident)
    return grouped


def _live_attempt_row(row: Any) -> LiveAttemptRow:
    return LiveAttemptRow(
        attempt_id=row[0],
        assignment_id=row[1],
        status=row[2],
        external_id=row[3],
        first_name=row[4],
        last_name=row[5],
        last_seen_at=row[6],
        paused_at=row[7],
        deadline_at=row[8],
        answered=int(row[9]),
        total=int(row[10]),
        unread_messages=int(row[11]),
    )


_LIVE_COLUMNS = """
    att.id, att.assignment_id, att.status, s.external_id, s.first_name,
    s.last_name, att.last_seen_at, att.paused_at, att.deadline_at,
    (SELECT count(*)
       FROM answers AS ans
       JOIN attempt_items AS item
         ON item.tenant_id = ans.tenant_id AND item.id = ans.attempt_item_id
      WHERE item.tenant_id = att.tenant_id AND item.attempt_id = att.id) AS answered,
    (SELECT count(*)
       FROM attempt_items AS item
      WHERE item.tenant_id = att.tenant_id AND item.attempt_id = att.id) AS total,
    (SELECT count(*)
       FROM attempt_messages AS msg
      WHERE msg.tenant_id = att.tenant_id AND msg.attempt_id = att.id
        AND msg.acknowledged_at IS NULL) AS unread_messages
"""


def live_attempt(
    conn: Connection, tenant_id: UUID, attempt_id: UUID
) -> LiveAttemptRow | None:
    row = conn.execute(
        text(f"""
            SELECT {_LIVE_COLUMNS}
            FROM attempts AS att
            JOIN students AS s
              ON s.tenant_id = att.tenant_id AND s.id = att.student_id
            WHERE att.tenant_id = :tenant AND att.id = :attempt
        """),
        {"tenant": tenant_id, "attempt": attempt_id},
    ).one_or_none()
    return _live_attempt_row(row) if row is not None else None


def live_attempts(
    conn: Connection, tenant_id: UUID, assignment_id: UUID, group_id: UUID
) -> list[LiveAttemptRow]:
    rows = conn.execute(
        text(f"""
            SELECT {_LIVE_COLUMNS}
            FROM enrollments AS e
            JOIN students AS s
              ON s.tenant_id = e.tenant_id AND s.id = e.student_id
            JOIN attempts AS att
              ON att.tenant_id = e.tenant_id
             AND att.assignment_id = :assignment
             AND att.student_id = e.student_id
             AND att.attempt_no = (
                 SELECT max(inner_att.attempt_no)
                 FROM attempts AS inner_att
                 WHERE inner_att.tenant_id = e.tenant_id
                   AND inner_att.assignment_id = :assignment
                   AND inner_att.student_id = e.student_id
             )
            WHERE e.tenant_id = :tenant AND e.group_id = :group
            ORDER BY s.last_name, s.first_name, s.external_id, s.id
        """),
        {
            "tenant": tenant_id,
            "assignment": assignment_id,
            "group": group_id,
        },
    )
    return [_live_attempt_row(row) for row in rows]


def live_attempt_payload(
    row: LiveAttemptRow,
    incidents: list[IncidentRow],
    current: datetime,
) -> dict[str, Any]:
    return {
        "attempt_id": str(row.attempt_id),
        "status": row.status,
        "student": {
            "external_id": row.external_id,
            "first_name": row.first_name,
            "last_name": row.last_name,
        },
        "connection": domain.connection_state(row.last_seen_at, row.status, current),
        "last_seen_at": _iso(row.last_seen_at),
        "paused": row.paused_at is not None,
        "paused_at": _iso(row.paused_at),
        "deadline_at": _iso(row.deadline_at),
        "answered": row.answered,
        "total": row.total,
        "open_incidents": [incident_summary(incident) for incident in incidents],
        "unread_messages": row.unread_messages,
    }


def live_payload(
    conn: Connection,
    tenant_id: UUID,
    assignment: Any,
    current: datetime,
) -> dict[str, Any]:
    rows = live_attempts(conn, tenant_id, assignment.id, assignment.group_id)
    incidents = _open_incidents(conn, tenant_id, [row.attempt_id for row in rows])
    return {
        "assignment": {
            "id": str(assignment.id),
            "code": assignment.code,
            "starts_at": _iso(assignment.starts_at),
            "ends_at": _iso(assignment.ends_at),
            "duration_seconds": assignment.duration_seconds,
            "max_attempts": assignment.max_attempts,
        },
        "generated_at": current.isoformat(),
        "attempts": [
            live_attempt_payload(row, incidents.get(row.attempt_id, []), current)
            for row in rows
        ],
    }


def snapshot(conn: Connection, tenant_id: UUID, assignment: Any) -> Snapshot:
    current = now(conn)
    sequence = allocate_sequence(conn, tenant_id, assignment.id)
    return Snapshot(
        sequence=sequence,
        occurred_at=current,
        payload=live_payload(conn, tenant_id, assignment, current),
    )


def snapshot_frame(snapshot_value: Snapshot) -> dict[str, Any]:
    return _frame(
        "snapshot",
        snapshot_value.sequence,
        snapshot_value.occurred_at,
        snapshot_value.payload,
    )


def _attempt_ref(
    conn: Connection,
    tenant_id: UUID,
    student_id: UUID,
    attempt_id: UUID,
) -> AttemptRef | None:
    row = conn.execute(
        text("""
            SELECT id, tenant_id, student_id, assignment_id, status,
                   deadline_at, paused_at
            FROM attempts
            WHERE tenant_id = :tenant
              AND student_id = :student
              AND id = :attempt
            FOR UPDATE
        """),
        {
            "tenant": tenant_id,
            "student": student_id,
            "attempt": attempt_id,
        },
    ).one_or_none()
    return AttemptRef(*row) if row is not None else None


def record_events(
    conn: Connection,
    tenant_id: UUID,
    student_id: UUID,
    attempt_id: UUID,
    events: list[EventInput],
) -> EventResult | None:
    attempt = _attempt_ref(conn, tenant_id, student_id, attempt_id)
    if attempt is None:
        raise AttemptNotFound
    current = now(conn)
    if attempt.status != "active":
        return None
    effective = (
        attempt.deadline_at + (current - attempt.paused_at)
        if attempt.paused_at is not None
        else attempt.deadline_at
    )
    if current >= effective:
        conn.execute(
            text("""
                UPDATE attempts SET status = 'expired'
                WHERE tenant_id = :tenant AND id = :attempt
                  AND status = 'active'
            """),
            {"tenant": tenant_id, "attempt": attempt_id},
        )
        return None

    accepted = 0
    duplicates = 0
    accepted_by_kind: dict[str, list[datetime]] = {}
    for event in events:
        inserted = conn.execute(
            text("""
                INSERT INTO attempt_events
                    (id, tenant_id, attempt_id, event_uuid, type, occurred_at,
                     payload)
                VALUES
                    (gen_random_uuid(), :tenant, :attempt, :event, :type,
                     :occurred, CAST(:payload AS jsonb))
                ON CONFLICT (tenant_id, attempt_id, event_uuid) DO NOTHING
                RETURNING id
            """),
            {
                "tenant": tenant_id,
                "attempt": attempt_id,
                "event": event.event_id,
                "type": event.type,
                "occurred": event.occurred_at,
                "payload": json.dumps(event.payload, separators=(",", ":")),
            },
        ).one_or_none()
        if inserted is None:
            duplicates += 1
            continue
        accepted += 1
        kind = domain.INCIDENT_BY_EVENT.get(event.type)
        if kind is not None:
            accepted_by_kind.setdefault(kind, []).append(event.occurred_at)

    created: list[IncidentRow] = []
    for kind, timestamps in accepted_by_kind.items():
        first = min(timestamps)
        last = max(timestamps)
        existing = conn.execute(
            text(f"""
                SELECT {_INCIDENT_COLUMNS}
                FROM incidents
                WHERE tenant_id = :tenant AND attempt_id = :attempt
                  AND kind = :kind AND state = 'open'
                FOR UPDATE
            """),
            {"tenant": tenant_id, "attempt": attempt_id, "kind": kind},
        ).one_or_none()
        if existing is not None:
            conn.execute(
                text("""
                    UPDATE incidents
                    SET occurrences = occurrences + :count,
                        first_occurred_at = LEAST(first_occurred_at, :first),
                        last_occurred_at = GREATEST(last_occurred_at, :last)
                    WHERE tenant_id = :tenant AND id = :incident
                """),
                {
                    "count": len(timestamps),
                    "first": first,
                    "last": last,
                    "tenant": tenant_id,
                    "incident": existing[0],
                },
            )
            continue
        row = conn.execute(
            text(f"""
                INSERT INTO incidents
                    (id, tenant_id, attempt_id, kind, severity,
                     first_occurred_at, last_occurred_at, occurrences, state)
                VALUES
                    (gen_random_uuid(), :tenant, :attempt, :kind, :severity,
                     :first, :last, :count, 'open')
                RETURNING {_INCIDENT_COLUMNS}
            """),
            {
                "tenant": tenant_id,
                "attempt": attempt_id,
                "kind": kind,
                "severity": domain.INCIDENT_SEVERITY[kind],
                "first": first,
                "last": last,
                "count": len(timestamps),
            },
        ).one()
        created.append(_incident_rows([row])[0])

    incidents = _open_incidents(conn, tenant_id, [attempt_id]).get(attempt_id, [])
    notifications: list[FrameNotification] = []
    if accepted:
        live = live_attempt(conn, tenant_id, attempt_id)
        if live is not None:
            if created:
                for incident in created:
                    sequence = allocate_sequence(
                        conn, tenant_id, attempt.assignment_id, attempt_id
                    )
                    notifications.append(
                        FrameNotification(
                            assignment_id=attempt.assignment_id,
                            frame=_frame(
                                "incident_open",
                                sequence,
                                current,
                                {
                                    "attempt_id": str(attempt_id),
                                    "incident": incident_summary(incident),
                                    "attempt": live_attempt_payload(
                                        live, incidents, current
                                    ),
                                },
                            ),
                        )
                    )
            else:
                sequence = allocate_sequence(
                    conn, tenant_id, attempt.assignment_id, attempt_id
                )
                notifications.append(
                    FrameNotification(
                        assignment_id=attempt.assignment_id,
                        frame=_frame(
                            "attempt_updated",
                            sequence,
                            current,
                            live_attempt_payload(live, incidents, current),
                        ),
                    )
                )
    return EventResult(
        accepted=accepted,
        duplicates=duplicates,
        incidents=incidents,
        notifications=notifications,
    )


def student_support(
    conn: Connection,
    tenant_id: UUID,
    student_id: UUID,
    attempt_id: UUID,
) -> SupportState | None:
    conn.execute(
        text(f"""
            UPDATE attempts
            SET last_seen_at = now(),
                status = CASE
                    WHEN status = 'active' AND now() >= {_EFFECTIVE_DEADLINE}
                    THEN 'expired' ELSE status END
            WHERE tenant_id = :tenant
              AND student_id = :student
              AND id = :attempt
        """),
        {
            "tenant": tenant_id,
            "student": student_id,
            "attempt": attempt_id,
        },
    )
    row = conn.execute(
        text("""
            SELECT id, status, paused_at, extra_attempts, deadline_at
            FROM attempts
            WHERE tenant_id = :tenant
              AND student_id = :student
              AND id = :attempt
        """),
        {
            "tenant": tenant_id,
            "student": student_id,
            "attempt": attempt_id,
        },
    ).one_or_none()
    if row is None:
        return None
    messages = conn.execute(
        text("""
            SELECT id, attempt_id, author_user_id, body, created_at,
                   acknowledged_at
            FROM (
                SELECT id, attempt_id, author_user_id, body, created_at,
                       acknowledged_at
                FROM attempt_messages
                WHERE tenant_id = :tenant AND attempt_id = :attempt
                ORDER BY created_at DESC, id DESC
                LIMIT :limit
            ) AS recent
            ORDER BY created_at, id
        """),
        {
            "tenant": tenant_id,
            "attempt": attempt_id,
            "limit": domain.MESSAGE_PAGE_SIZE,
        },
    )
    return SupportState(
        attempt_id=row.id,
        status=row.status,
        paused_at=row.paused_at,
        extra_attempts=row.extra_attempts,
        deadline_at=row.deadline_at,
        messages=[
            MessageRow(
                id=item.id,
                attempt_id=item.attempt_id,
                author_user_id=item.author_user_id,
                body=item.body,
                created_at=item.created_at,
                acknowledged_at=item.acknowledged_at,
            )
            for item in messages
        ],
    )


def acknowledge_message(
    conn: Connection,
    tenant_id: UUID,
    student_id: UUID,
    attempt_id: UUID,
    message_id: UUID,
) -> tuple[UUID, datetime] | None:
    row = conn.execute(
        text("""
            UPDATE attempt_messages AS msg
            SET acknowledged_at = COALESCE(msg.acknowledged_at, now())
            WHERE msg.tenant_id = :tenant
              AND msg.attempt_id = :attempt
              AND msg.id = :message
              AND EXISTS (
                  SELECT 1 FROM attempts AS att
                  WHERE att.tenant_id = msg.tenant_id
                    AND att.id = msg.attempt_id
                    AND att.student_id = :student
              )
            RETURNING msg.id, msg.acknowledged_at
        """),
        {
            "tenant": tenant_id,
            "student": student_id,
            "attempt": attempt_id,
            "message": message_id,
        },
    ).one_or_none()
    if row is None:
        return None
    return row.id, row.acknowledged_at


def attempt_notification(
    conn: Connection, tenant_id: UUID, attempt_id: UUID
) -> FrameNotification | None:
    live = live_attempt(conn, tenant_id, attempt_id)
    if live is None:
        return None
    current = now(conn)
    sequence = allocate_sequence(conn, tenant_id, live.assignment_id, attempt_id)
    incidents = _open_incidents(conn, tenant_id, [attempt_id]).get(attempt_id, [])
    return FrameNotification(
        assignment_id=live.assignment_id,
        frame=_frame(
            "attempt_updated",
            sequence,
            current,
            live_attempt_payload(live, incidents, current),
        ),
    )


def _replacement_candidates(
    conn: Connection,
    tenant_id: UUID,
    item_type: str,
    current_version_id: UUID,
) -> list[dict[str, Any]]:
    rows = conn.execute(
        text("""
            SELECT version.id, version.question_id, version.version,
                   version.stem, version.type, version.points
            FROM (
                SELECT DISTINCT ON (question_id)
                       id, question_id, version, stem, type, points
                FROM question_versions
                WHERE tenant_id = :tenant AND type = :type
                ORDER BY question_id, version DESC
            ) AS version
            WHERE version.id <> :current
            ORDER BY version.question_id, version.version
            LIMIT :limit
        """),
        {
            "tenant": tenant_id,
            "type": item_type,
            "current": current_version_id,
            "limit": domain.REPLACEMENT_CANDIDATE_LIMIT,
        },
    )
    return [
        {
            "question_version_id": str(row.id),
            "question_id": str(row.question_id),
            "version": row.version,
            "stem": row.stem[: domain.REPLACEMENT_STEM_LIMIT],
            "type": row.type,
            "points": f"{row.points:.2f}",
        }
        for row in rows
    ]


def timeline(
    conn: Connection, tenant_id: UUID, attempt_id: UUID
) -> TimelineData | None:
    scope = conn.execute(
        text("""
            SELECT att.id
            FROM attempts AS att
            JOIN assignments AS asg
              ON asg.tenant_id = att.tenant_id AND asg.id = att.assignment_id
            JOIN groups AS g
              ON g.tenant_id = asg.tenant_id AND g.id = asg.group_id
            WHERE att.tenant_id = :tenant AND att.id = :attempt
        """),
        {"tenant": tenant_id, "attempt": attempt_id},
    ).one_or_none()
    if scope is None:
        return None
    live = live_attempt(conn, tenant_id, attempt_id)
    if live is None:
        return None
    current = now(conn)
    incidents = _open_incidents(conn, tenant_id, [attempt_id]).get(attempt_id, [])
    event_rows = conn.execute(
        text("""
            SELECT type, occurred_at, received_at, payload
            FROM (
                SELECT id, type, occurred_at, received_at, payload
                FROM attempt_events
                WHERE tenant_id = :tenant AND attempt_id = :attempt
                ORDER BY occurred_at DESC, received_at DESC, id DESC
                LIMIT :limit
            ) AS recent
            ORDER BY occurred_at, received_at, id
        """),
        {
            "tenant": tenant_id,
            "attempt": attempt_id,
            "limit": domain.TIMELINE_EVENT_LIMIT,
        },
    )
    incident_rows = conn.execute(
        text(f"""
            SELECT {_INCIDENT_COLUMNS}
            FROM incidents
            WHERE tenant_id = :tenant AND attempt_id = :attempt
            ORDER BY first_occurred_at, id
        """),
        {"tenant": tenant_id, "attempt": attempt_id},
    )
    message_rows = conn.execute(
        text("""
            SELECT id, attempt_id, author_user_id, body, created_at,
                   acknowledged_at
            FROM attempt_messages
            WHERE tenant_id = :tenant AND attempt_id = :attempt
            ORDER BY created_at, id
        """),
        {"tenant": tenant_id, "attempt": attempt_id},
    )
    command_rows = conn.execute(
        text("""
            SELECT id, attempt_id, kind, status, result, created_at, motive,
                   actor_user_id
            FROM attempt_commands
            WHERE tenant_id = :tenant AND attempt_id = :attempt
            ORDER BY created_at, id
        """),
        {"tenant": tenant_id, "attempt": attempt_id},
    )
    unanswered_rows = conn.execute(
        text("""
            SELECT item.id, item.position, item.question_version_id,
                   version.type, version.stem
            FROM attempt_items AS item
            JOIN question_versions AS version
              ON version.tenant_id = item.tenant_id
             AND version.id = item.question_version_id
            LEFT JOIN answers AS answer
              ON answer.tenant_id = item.tenant_id
             AND answer.attempt_item_id = item.id
            WHERE item.tenant_id = :tenant
              AND item.attempt_id = :attempt
              AND answer.id IS NULL
            ORDER BY item.position, item.id
        """),
        {"tenant": tenant_id, "attempt": attempt_id},
    )
    attempt = live_attempt_payload(live, incidents, current)
    attempt["unanswered_items"] = [
        {
            "item_id": str(row.id),
            "position": row.position,
            "type": row.type,
            "stem": row.stem[: domain.REPLACEMENT_STEM_LIMIT],
            "question_version_id": str(row.question_version_id),
            "replacement_candidates": _replacement_candidates(
                conn, tenant_id, row.type, row.question_version_id
            ),
        }
        for row in unanswered_rows
    ]
    return TimelineData(
        attempt=attempt,
        events=[
            {
                "type": row.type,
                "occurred_at": _iso(row.occurred_at),
                "received_at": _iso(row.received_at),
                "payload": row.payload,
            }
            for row in event_rows
        ],
        incidents=_incident_rows(incident_rows),
        messages=[
            MessageRow(
                id=row.id,
                attempt_id=row.attempt_id,
                author_user_id=row.author_user_id,
                body=row.body,
                created_at=row.created_at,
                acknowledged_at=row.acknowledged_at,
            )
            for row in message_rows
        ],
        commands=[command_view(row) for row in command_rows],
    )


def attempt_owner(conn: Connection, tenant_id: UUID, attempt_id: UUID) -> UUID | None:
    return conn.scalar(
        text("""
            SELECT g.owner_user_id
            FROM attempts AS att
            JOIN assignments AS asg
              ON asg.tenant_id = att.tenant_id AND asg.id = att.assignment_id
            JOIN groups AS g
              ON g.tenant_id = asg.tenant_id AND g.id = asg.group_id
            WHERE att.tenant_id = :tenant AND att.id = :attempt
        """),
        {"tenant": tenant_id, "attempt": attempt_id},
    )


def command_scope(
    conn: Connection, tenant_id: UUID, attempt_id: UUID
) -> CommandScope | None:
    row = conn.execute(
        text("""
            SELECT att.id, att.status, att.assignment_id, g.owner_user_id,
                   att.deadline_at, att.paused_at, att.extra_attempts
            FROM attempts AS att
            JOIN assignments AS asg
              ON asg.tenant_id = att.tenant_id AND asg.id = att.assignment_id
            JOIN groups AS g
              ON g.tenant_id = asg.tenant_id AND g.id = asg.group_id
            WHERE att.tenant_id = :tenant AND att.id = :attempt
            FOR UPDATE OF att
        """),
        {"tenant": tenant_id, "attempt": attempt_id},
    ).one_or_none()
    return CommandScope(*row) if row is not None else None


def _claim_command(
    conn: Connection,
    tenant_id: UUID,
    scope: CommandScope,
    actor_user_id: UUID,
    kind: str,
    motive: str,
    payload: dict[str, Any],
    key: str,
    request_hash: str,
) -> tuple[Any, bool] | CommandOutcome:
    claimed = conn.execute(
        text("""
            INSERT INTO attempt_commands
                (id, tenant_id, attempt_id, kind, motive, payload,
                 actor_user_id, status, result, idempotency_key, request_hash)
            VALUES
                (gen_random_uuid(), :tenant, :attempt, :kind, :motive,
                 CAST(:payload AS jsonb), :actor, 'applied', '{}'::jsonb,
                 :key, :request_hash)
            ON CONFLICT (tenant_id, idempotency_key) DO NOTHING
            RETURNING id, created_at
        """),
        {
            "tenant": tenant_id,
            "attempt": scope.id,
            "kind": kind,
            "motive": motive,
            "payload": json.dumps(payload, separators=(",", ":")),
            "actor": actor_user_id,
            "key": key,
            "request_hash": request_hash,
        },
    ).one_or_none()
    if claimed is not None:
        return claimed, True
    existing = conn.execute(
        text("""
            SELECT id, attempt_id, kind, status, result, created_at,
                   request_hash
            FROM attempt_commands
            WHERE tenant_id = :tenant AND idempotency_key = :key
            FOR UPDATE
        """),
        {"tenant": tenant_id, "key": key},
    ).one()
    if existing.request_hash != request_hash:
        raise CommandConflict
    return CommandOutcome(
        id=existing.id,
        kind=existing.kind,
        status=existing.status,
        result=existing.result,
        created_at=existing.created_at,
        replayed=True,
        notification=None,
    )


def _run_command(
    conn: Connection,
    tenant_id: UUID,
    scope: CommandScope,
    kind: str,
    payload: dict[str, Any],
) -> tuple[dict[str, Any], MessageRow | None]:
    current = now(conn)
    if kind == "pause":
        if scope.status != "active" or scope.paused_at is not None:
            raise InvalidCommandState(
                "invalid_command_state", "Attempt cannot be paused"
            )
        row = conn.execute(
            text("""
                UPDATE attempts SET paused_at = :current
                WHERE tenant_id = :tenant AND id = :attempt
                RETURNING paused_at
            """),
            {
                "current": current,
                "tenant": tenant_id,
                "attempt": scope.id,
            },
        ).one()
        return {"paused_at": _iso(row.paused_at)}, None
    if kind == "resume":
        if scope.status != "active":
            raise InvalidCommandState("attempt_not_active", "Attempt is not active")
        if scope.paused_at is None:
            raise InvalidCommandState("invalid_command_state", "Attempt is not paused")
        elapsed = max(0, int((current - scope.paused_at).total_seconds()))
        row = conn.execute(
            text("""
                UPDATE attempts
                SET paused_seconds = paused_seconds + :elapsed,
                    deadline_at = deadline_at
                        + make_interval(secs => CAST(:elapsed AS integer)),
                    paused_at = NULL
                WHERE tenant_id = :tenant AND id = :attempt
                RETURNING deadline_at, paused_seconds
            """),
            {
                "elapsed": elapsed,
                "tenant": tenant_id,
                "attempt": scope.id,
            },
        ).one()
        return {
            "deadline_at": _iso(row.deadline_at),
            "paused_seconds": int(row.paused_seconds),
        }, None
    if kind == "extend":
        if scope.status != "active":
            raise InvalidCommandState("invalid_command_state", "Attempt is not active")
        row = conn.execute(
            text("""
                UPDATE attempts
                SET deadline_at = deadline_at
                    + make_interval(secs => CAST(:seconds AS integer))
                WHERE tenant_id = :tenant AND id = :attempt
                RETURNING deadline_at
            """),
            {
                "seconds": payload["seconds"],
                "tenant": tenant_id,
                "attempt": scope.id,
            },
        ).one()
        return {"deadline_at": _iso(row.deadline_at)}, None
    if kind == "new_attempt":
        row = conn.execute(
            text("""
                UPDATE attempts
                SET extra_attempts = extra_attempts + 1
                WHERE tenant_id = :tenant AND id = :attempt
                RETURNING extra_attempts
            """),
            {"tenant": tenant_id, "attempt": scope.id},
        ).one()
        return {"extra_attempts": int(row.extra_attempts)}, None
    if scope.status != "active":
        raise InvalidCommandState("invalid_command_state", "Attempt is not active")
    item_id = UUID(payload["item_id"])
    version_id = UUID(payload["question_version_id"])
    item = conn.execute(
        text("""
            SELECT id, question_version_id
            FROM attempt_items
            WHERE tenant_id = :tenant AND attempt_id = :attempt AND id = :item
            FOR UPDATE
        """),
        {
            "tenant": tenant_id,
            "attempt": scope.id,
            "item": item_id,
        },
    ).one_or_none()
    if item is None:
        raise ItemNotFound
    answered = conn.execute(
        text("""
            SELECT 1 FROM answers
            WHERE tenant_id = :tenant AND attempt_item_id = :item
        """),
        {"tenant": tenant_id, "item": item_id},
    ).one_or_none()
    if answered is not None:
        raise ItemAnswered
    replacement = conn.execute(
        text("""
            SELECT id, type, points
            FROM question_versions
            WHERE tenant_id = :tenant AND id = :version
            FOR SHARE
        """),
        {"tenant": tenant_id, "version": version_id},
    ).one_or_none()
    if replacement is None:
        raise QuestionVersionNotFound
    original = conn.execute(
        text("""
            SELECT type FROM question_versions
            WHERE tenant_id = :tenant AND id = :version
        """),
        {"tenant": tenant_id, "version": item.question_version_id},
    ).one()
    if original.type != replacement.type:
        raise QuestionTypeMismatch
    used = conn.execute(
        text("""
            SELECT 1 FROM attempt_items
            WHERE tenant_id = :tenant AND attempt_id = :attempt
              AND question_version_id = :version AND id <> :item
        """),
        {
            "tenant": tenant_id,
            "attempt": scope.id,
            "version": version_id,
            "item": item_id,
        },
    ).one_or_none()
    if used is not None:
        raise ItemConflict
    row = conn.execute(
        text("""
            UPDATE attempt_items
            SET question_version_id = :version, max_points = :points
            WHERE tenant_id = :tenant AND attempt_id = :attempt AND id = :item
            RETURNING id, question_version_id
        """),
        {
            "tenant": tenant_id,
            "attempt": scope.id,
            "item": item_id,
            "version": replacement.id,
            "points": replacement.points,
        },
    ).one()
    return {
        "item_id": str(row.id),
        "question_version_id": str(row.question_version_id),
    }, None


def apply_command(
    conn: Connection,
    tenant_id: UUID,
    scope: CommandScope,
    actor_user_id: UUID,
    kind: str,
    motive: str,
    payload: dict[str, Any],
    key: str,
    request_hash: str,
) -> CommandOutcome:
    claimed = _claim_command(
        conn,
        tenant_id,
        scope,
        actor_user_id,
        kind,
        motive,
        payload,
        key,
        request_hash,
    )
    if isinstance(claimed, CommandOutcome):
        return claimed
    row, _ = claimed
    if kind == "message":
        result, message = _run_message(
            conn, tenant_id, scope, actor_user_id, payload["body"]
        )
    else:
        result, message = _run_command(conn, tenant_id, scope, kind, payload)
    conn.execute(
        text("""
            UPDATE attempt_commands SET result = CAST(:result AS jsonb)
            WHERE tenant_id = :tenant AND id = :command
        """),
        {
            "result": json.dumps(result, separators=(",", ":")),
            "tenant": tenant_id,
            "command": row.id,
        },
    )
    insert_audit_event(
        conn,
        tenant_id,
        actor_user_id,
        f"attempt.{kind}",
        "attempt",
        scope.id,
        "success",
        uuid4(),
        {"motive": motive, "command_id": str(row.id), **result},
    )
    current = now(conn)
    sequence = allocate_sequence(conn, tenant_id, scope.assignment_id, scope.id)
    live = live_attempt(conn, tenant_id, scope.id)
    incidents = _open_incidents(conn, tenant_id, [scope.id]).get(scope.id, [])
    if live is None:
        notification = None
    else:
        command_payload_view = {
            "id": str(row.id),
            "attempt_id": str(scope.id),
            "kind": kind,
            "status": "applied",
            "result": result,
            "created_at": _iso(row.created_at),
        }
        payload_view: dict[str, Any] = {
            "attempt_id": str(scope.id),
            "attempt": live_attempt_payload(live, incidents, current),
        }
        if message is not None:
            payload_view["message"] = message_view(message)
            frame_type = "message"
        else:
            payload_view["command"] = command_payload_view
            frame_type = "command"
        notification = FrameNotification(
            assignment_id=scope.assignment_id,
            frame=_frame(frame_type, sequence, current, payload_view),
        )
    return CommandOutcome(
        id=row.id,
        kind=kind,
        status="applied",
        result=result,
        created_at=row.created_at,
        replayed=False,
        notification=notification,
    )


def _run_message(
    conn: Connection,
    tenant_id: UUID,
    scope: CommandScope,
    actor_user_id: UUID,
    body: str,
) -> tuple[dict[str, Any], MessageRow]:
    row = conn.execute(
        text("""
            INSERT INTO attempt_messages
                (id, tenant_id, attempt_id, author_user_id, body)
            VALUES
                (gen_random_uuid(), :tenant, :attempt, :actor, :body)
            RETURNING id, attempt_id, author_user_id, body, created_at,
                      acknowledged_at
        """),
        {
            "tenant": tenant_id,
            "attempt": scope.id,
            "actor": actor_user_id,
            "body": body,
        },
    ).one()
    message = MessageRow(
        id=row.id,
        attempt_id=row.attempt_id,
        author_user_id=row.author_user_id,
        body=row.body,
        created_at=row.created_at,
        acknowledged_at=row.acknowledged_at,
    )
    return {"message_id": str(message.id)}, message


def incident_scope(
    conn: Connection, tenant_id: UUID, incident_id: UUID
) -> IncidentScope | None:
    row = conn.execute(
        text("""
            SELECT inc.id, inc.state, inc.attempt_id, att.assignment_id,
                   g.owner_user_id, inc.kind, inc.severity, inc.occurrences,
                   inc.first_occurred_at, inc.last_occurred_at,
                   inc.resolved_by, inc.resolved_at, inc.resolution_note
            FROM incidents AS inc
            JOIN attempts AS att
              ON att.tenant_id = inc.tenant_id AND att.id = inc.attempt_id
            JOIN assignments AS asg
              ON asg.tenant_id = att.tenant_id AND asg.id = att.assignment_id
            JOIN groups AS g
              ON g.tenant_id = asg.tenant_id AND g.id = asg.group_id
            WHERE inc.tenant_id = :tenant AND inc.id = :incident
            FOR UPDATE OF inc
        """),
        {"tenant": tenant_id, "incident": incident_id},
    ).one_or_none()
    return IncidentScope(*row) if row is not None else None


def resolve_incident(
    conn: Connection,
    tenant_id: UUID,
    scope: IncidentScope,
    actor_user_id: UUID,
    note: str,
) -> IncidentResolution:
    if scope.state != "open":
        raise IncidentAlreadyResolved
    current = now(conn)
    row = conn.execute(
        text(f"""
            UPDATE incidents
            SET state = 'resolved', resolved_by = :actor,
                resolved_at = :current, resolution_note = :note
            WHERE tenant_id = :tenant AND id = :incident
            RETURNING {_INCIDENT_COLUMNS}
        """),
        {
            "actor": actor_user_id,
            "current": current,
            "note": note,
            "tenant": tenant_id,
            "incident": scope.id,
        },
    ).one()
    incident = _incident_rows([row])[0]
    insert_audit_event(
        conn,
        tenant_id,
        actor_user_id,
        "incident.resolve",
        "incident",
        scope.id,
        "success",
        uuid4(),
        {"attempt_id": str(scope.attempt_id), "note": note},
    )
    sequence = allocate_sequence(conn, tenant_id, scope.assignment_id, scope.attempt_id)
    live = live_attempt(conn, tenant_id, scope.attempt_id)
    incidents = _open_incidents(conn, tenant_id, [scope.attempt_id]).get(
        scope.attempt_id, []
    )
    payload: dict[str, Any] = {
        "attempt_id": str(scope.attempt_id),
        "incident": incident_view(incident),
    }
    if live is not None:
        payload["attempt"] = live_attempt_payload(live, incidents, current)
    return IncidentResolution(
        incident=incident,
        notification=FrameNotification(
            assignment_id=scope.assignment_id,
            frame=_frame("incident_resolved", sequence, current, payload),
        ),
    )
