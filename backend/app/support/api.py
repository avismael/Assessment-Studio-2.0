"""HTTP and WebSocket surface for live support, incidents and commands."""

import asyncio
import json
from datetime import datetime
from typing import Annotated, Any
from uuid import UUID

from fastapi import (
    APIRouter,
    Depends,
    Header,
    Request,
    WebSocket,
    WebSocketDisconnect,
)
from pydantic import BaseModel, ConfigDict, Field, field_validator
from starlette.concurrency import run_in_threadpool

from app.assessments import store as assessments_store
from app.attempts import api as attempts_api
from app.attempts import domain as attempts_domain
from app.auth import store as auth_store
from app.auth.api import (
    COOKIE,
    StaffHTTPError,
    StaffRoute,
    auth_engine,
    permission_context,
    require_csrf,
    require_origin,
)
from app.auth.domain import session_digest
from app.auth.store import Staff
from app.support import domain, store
from app.support.hub import Subscriber

BROAD_ROLES = frozenset({"admin", "director", "supervisor"})


class StudentEvent(BaseModel):
    model_config = ConfigDict(extra="forbid")

    event_id: UUID
    type: Annotated[str, Field(min_length=1, max_length=32)]
    occurred_at: datetime
    payload: dict[str, Any] = Field(default_factory=dict)

    @field_validator("occurred_at")
    @classmethod
    def aware_timestamp(cls, value: datetime) -> datetime:
        return domain.aware(value)


class EventsInput(BaseModel):
    model_config = ConfigDict(extra="forbid")

    events: Annotated[
        list[StudentEvent], Field(min_length=1, max_length=domain.MAX_EVENTS)
    ]


class AckView(BaseModel):
    message_id: UUID
    acknowledged_at: datetime


class CommandInput(BaseModel):
    model_config = ConfigDict(extra="forbid")

    kind: Annotated[str, Field(min_length=1, max_length=32)]
    motive: Annotated[str, Field(min_length=1, max_length=500)]
    payload: dict[str, Any] = Field(default_factory=dict)


class ResolveInput(BaseModel):
    model_config = ConfigDict(extra="forbid")

    note: Annotated[str, Field(min_length=1, max_length=500)]


router = APIRouter(prefix="/api/v1", route_class=StaffRoute)
ws_router = APIRouter()


def assignment_not_found() -> StaffHTTPError:
    return StaffHTTPError(404, "assignment_not_found", "Assignment not found")


def attempt_not_found() -> StaffHTTPError:
    return StaffHTTPError(404, "attempt_not_found", "Attempt not found")


def incident_not_found() -> StaffHTTPError:
    return StaffHTTPError(404, "incident_not_found", "Incident not found")


def message_not_found() -> StaffHTTPError:
    return StaffHTTPError(404, "message_not_found", "Message not found")


def permission_denied() -> StaffHTTPError:
    return StaffHTTPError(403, "permission_denied", "Permission denied")


def _broad(staff: Staff) -> bool:
    return bool(BROAD_ROLES.intersection(staff.roles))


def require_assignment_read(staff: Staff, tenant_id: UUID, assignment) -> None:
    if tenant_id != staff.tenant_id or assignment is None:
        raise assignment_not_found()
    if _broad(staff):
        return
    if "teacher" in staff.roles and assignment.group_owner_id == staff.user_id:
        return
    if "teacher" in staff.roles:
        raise assignment_not_found()
    raise permission_denied()


def require_attempt_read(staff: Staff, tenant_id: UUID, owner_id: UUID | None) -> None:
    if tenant_id != staff.tenant_id:
        raise attempt_not_found()
    if _broad(staff):
        return
    if "teacher" in staff.roles and owner_id == staff.user_id:
        return
    if "teacher" in staff.roles:
        raise attempt_not_found()
    raise permission_denied()


def require_command(staff: Staff, tenant_id: UUID, owner_id: UUID | None) -> None:
    if tenant_id != staff.tenant_id:
        raise attempt_not_found()
    if {"admin", "supervisor"}.intersection(staff.roles):
        return
    if "teacher" in staff.roles and owner_id == staff.user_id:
        return
    if "teacher" in staff.roles:
        raise attempt_not_found()
    raise permission_denied()


def require_incident_command(
    staff: Staff, tenant_id: UUID, owner_id: UUID | None
) -> None:
    if tenant_id != staff.tenant_id:
        raise incident_not_found()
    if {"admin", "supervisor"}.intersection(staff.roles):
        return
    if "teacher" in staff.roles and owner_id == staff.user_id:
        return
    if "teacher" in staff.roles:
        raise incident_not_found()
    raise permission_denied()


def _live_allowed(staff: Staff, assignment) -> bool:
    if BROAD_ROLES.intersection(staff.roles):
        return True
    return (
        "teacher" in staff.roles
        and assignment is not None
        and assignment.group_owner_id == staff.user_id
    )


def _event_body(result: store.EventResult) -> dict[str, Any]:
    return {
        "accepted": result.accepted,
        "duplicates": result.duplicates,
        "incidents": [store.event_summary(incident) for incident in result.incidents],
    }


@router.post(
    "/student/attempts/{attempt_id}/events",
    tags=["student support"],
)
def ingest_events(
    attempt_id: UUID, data: EventsInput, request: Request
) -> dict[str, Any]:
    require_origin(request)
    notifications: list[store.FrameNotification] = []
    closed = False
    with auth_engine(request).begin() as conn:
        session, token = attempts_api.student_session(conn, request)
        require_csrf(request, token)
        events: list[store.EventInput] = []
        for item in data.events:
            try:
                domain.event_kind(item.type)
                domain.validate_event_payload(item.payload)
            except domain.InvalidSupport as error:
                raise StaffHTTPError(422, "invalid_event", str(error)) from None
            events.append(
                store.EventInput(
                    event_id=item.event_id,
                    type=item.type,
                    occurred_at=item.occurred_at,
                    payload=item.payload,
                )
            )
        try:
            result = store.record_events(
                conn,
                session.tenant_id,
                session.student_id,
                attempt_id,
                events,
            )
        except store.AttemptNotFound:
            raise attempts_api.attempt_not_found() from None
        if result is None:
            closed = True
        else:
            notifications = result.notifications
            body = _event_body(result)
    if closed:
        raise StaffHTTPError(409, "attempt_closed", "Attempt is no longer active")
    hub = request.app.state.support_hub
    for notification in notifications:
        hub.publish(notification.assignment_id, notification.frame)
    return body


@router.post(
    "/student/attempts/{attempt_id}/messages/{message_id}/ack",
    tags=["student support"],
)
def acknowledge_message(
    attempt_id: UUID, message_id: UUID, request: Request
) -> dict[str, Any]:
    require_origin(request)
    with auth_engine(request).begin() as conn:
        session, token = attempts_api.student_session(conn, request)
        require_csrf(request, token)
        acknowledged = store.acknowledge_message(
            conn,
            session.tenant_id,
            session.student_id,
            attempt_id,
            message_id,
        )
    if acknowledged is None:
        raise message_not_found()
    return AckView(
        message_id=acknowledged[0], acknowledged_at=acknowledged[1]
    ).model_dump(mode="json")


@router.get(
    "/tenants/{tenant_id}/assignments/{assignment_id}/live",
    tags=["support"],
)
def read_live(
    tenant_id: UUID,
    assignment_id: UUID,
    request: Request,
    context: Annotated[tuple[Staff, str], Depends(permission_context)],
) -> dict[str, Any]:
    staff = context[0]
    if tenant_id != staff.tenant_id:
        raise assignment_not_found()
    with auth_engine(request).connect() as conn:
        assignment = assessments_store.assignment(conn, staff.tenant_id, assignment_id)
        require_assignment_read(staff, tenant_id, assignment)
        current = store.now(conn)
        return store.live_payload(conn, staff.tenant_id, assignment, current)


@router.get(
    "/tenants/{tenant_id}/attempts/{attempt_id}/timeline",
    tags=["support"],
)
def read_timeline(
    tenant_id: UUID,
    attempt_id: UUID,
    request: Request,
    context: Annotated[tuple[Staff, str], Depends(permission_context)],
) -> dict[str, Any]:
    staff = context[0]
    if tenant_id != staff.tenant_id:
        raise attempt_not_found()
    with auth_engine(request).connect() as conn:
        owner_id = store.attempt_owner(conn, staff.tenant_id, attempt_id)
        if owner_id is None:
            raise attempt_not_found()
        require_attempt_read(staff, tenant_id, owner_id)
        data = store.timeline(conn, staff.tenant_id, attempt_id)
    if data is None:
        raise attempt_not_found()
    return {
        "attempt": data.attempt,
        "events": data.events,
        "incidents": [store.incident_view(row) for row in data.incidents],
        "messages": [store.message_view(row) for row in data.messages],
        "commands": data.commands,
    }


@router.post(
    "/tenants/{tenant_id}/attempts/{attempt_id}/commands",
    tags=["support"],
)
def run_command(
    tenant_id: UUID,
    attempt_id: UUID,
    data: CommandInput,
    request: Request,
    context: Annotated[tuple[Staff, str], Depends(permission_context)],
    idempotency_key: Annotated[str | None, Header(alias="Idempotency-Key")] = None,
) -> dict[str, Any]:
    staff = context[0]
    require_origin(request)
    require_csrf(request, context[1])
    try:
        key = attempts_domain.idempotency_key(idempotency_key)
    except attempts_domain.InvalidAttempt as error:
        raise StaffHTTPError(422, "invalid_idempotency_key", str(error)) from None
    if data.kind not in domain.COMMAND_KINDS:
        raise StaffHTTPError(422, "invalid_command_kind", "Unknown command kind")
    try:
        motive = domain.normalize_motive(data.motive)
        payload = domain.command_payload(data.kind, data.payload)
    except domain.InvalidSupport as error:
        raise StaffHTTPError(422, "invalid_command_payload", str(error)) from None
    request_hash = domain.command_request_hash(attempt_id, data.kind, motive, payload)
    notification: store.FrameNotification | None = None
    with auth_engine(request).begin() as conn:
        if tenant_id != staff.tenant_id:
            raise attempt_not_found()
        scope = store.command_scope(conn, staff.tenant_id, attempt_id)
        if scope is None:
            raise attempt_not_found()
        require_command(staff, tenant_id, scope.group_owner_id)
        try:
            outcome = store.apply_command(
                conn,
                staff.tenant_id,
                scope,
                staff.user_id,
                data.kind,
                motive,
                payload,
                key,
                request_hash,
            )
        except store.CommandConflict:
            raise StaffHTTPError(
                409, "command_conflict", "Command conflicts with a prior request"
            ) from None
        except store.InvalidCommandState as error:
            raise StaffHTTPError(409, error.code, error.message) from None
        except store.ItemAnswered:
            raise StaffHTTPError(
                409, "item_answered", "Item already has an answer"
            ) from None
        except store.QuestionTypeMismatch:
            raise StaffHTTPError(
                422,
                "question_type_mismatch",
                "Replacement question type does not match",
            ) from None
        except store.ItemNotFound:
            raise StaffHTTPError(404, "item_not_found", "Item not found") from None
        except store.QuestionVersionNotFound:
            raise StaffHTTPError(
                404, "question_version_not_found", "Question version not found"
            ) from None
        except store.ItemConflict:
            raise StaffHTTPError(
                409, "item_conflict", "Replacement question is already in use"
            ) from None
        notification = outcome.notification
        body = {
            "id": str(outcome.id),
            "attempt_id": str(attempt_id),
            "kind": outcome.kind,
            "status": outcome.status,
            "result": outcome.result,
            "created_at": outcome.created_at.isoformat(),
        }
    if notification is not None:
        request.app.state.support_hub.publish(
            notification.assignment_id, notification.frame
        )
    return body


@router.post(
    "/tenants/{tenant_id}/incidents/{incident_id}/resolve",
    tags=["support"],
)
def resolve_incident(
    tenant_id: UUID,
    incident_id: UUID,
    data: ResolveInput,
    request: Request,
    context: Annotated[tuple[Staff, str], Depends(permission_context)],
) -> dict[str, Any]:
    staff = context[0]
    require_origin(request)
    require_csrf(request, context[1])
    try:
        note = domain.normalize_note(data.note)
    except domain.InvalidSupport as error:
        raise StaffHTTPError(422, "invalid_note", str(error)) from None
    notification: store.FrameNotification | None = None
    with auth_engine(request).begin() as conn:
        if tenant_id != staff.tenant_id:
            raise incident_not_found()
        scope = store.incident_scope(conn, staff.tenant_id, incident_id)
        if scope is None:
            raise incident_not_found()
        require_incident_command(staff, tenant_id, scope.group_owner_id)
        try:
            resolution = store.resolve_incident(
                conn, staff.tenant_id, scope, staff.user_id, note
            )
        except store.IncidentAlreadyResolved:
            raise StaffHTTPError(
                409,
                "incident_already_resolved",
                "Incident is already resolved",
            ) from None
        notification = resolution.notification
        body = store.incident_view(resolution.incident)
    if notification is not None:
        request.app.state.support_hub.publish(
            notification.assignment_id, notification.frame
        )
    return body


async def _reject(websocket: WebSocket, code: int) -> None:
    await websocket.accept()
    await websocket.close(code=code)


def _load_socket(
    engine,
    digest: bytes,
    assignment_id: UUID,
) -> tuple[Staff | None, Any]:
    with engine.connect() as conn:
        staff = auth_store.read_session(conn, digest)
        if staff is None:
            return None, None
        assignment = assessments_store.assignment(conn, staff.tenant_id, assignment_id)
        return staff, assignment


def _snapshot(engine, tenant_id: UUID, assignment) -> dict[str, Any]:
    with engine.begin() as conn:
        value = store.snapshot(conn, tenant_id, assignment)
    return store.snapshot_frame(value)


def _recheck(
    engine, digest: bytes, tenant_id: UUID, assignment_id: UUID
) -> tuple[bool, int]:
    with engine.connect() as conn:
        staff = auth_store.read_session(conn, digest)
        if staff is None or staff.tenant_id != tenant_id:
            return False, 4408
        assignment = assessments_store.assignment(conn, staff.tenant_id, assignment_id)
        if assignment is None:
            return False, 4404
        if not _live_allowed(staff, assignment):
            return False, 4403
        return True, 0


@ws_router.websocket("/ws/v1/assignments/{assignment_id}")
async def assignment_socket(websocket: WebSocket, assignment_id: UUID) -> None:
    app = websocket.app
    token = websocket.cookies.get(COOKIE)
    if not token or len(token) != 43 or not token.isascii():
        await _reject(websocket, 4401)
        return
    engine = app.state.auth_engine
    if engine is None:
        await _reject(websocket, 4401)
        return
    digest = session_digest(token)
    staff, assignment = await run_in_threadpool(
        _load_socket, engine, digest, assignment_id
    )
    if staff is None:
        await _reject(websocket, 4401)
        return
    if assignment is None:
        await _reject(websocket, 4404)
        return
    if not _live_allowed(staff, assignment):
        await _reject(websocket, 4403)
        return
    await websocket.accept()
    hub = app.state.support_hub
    subscriber = Subscriber(digest, staff.tenant_id, staff.user_id)
    subscriber.loop = asyncio.get_running_loop()
    hub.subscribe(assignment_id, subscriber)
    queue = subscriber.queue
    try:
        snapshot = await run_in_threadpool(
            _snapshot, engine, staff.tenant_id, assignment
        )
        await websocket.send_json(snapshot)
        last_sequence = int(snapshot["sequence"])

        async def reader() -> None:
            while True:
                raw = await websocket.receive_text()
                try:
                    message = json.loads(raw)
                except ValueError:
                    continue
                if isinstance(message, dict) and message.get("type") == "ping":
                    await queue.put({"kind": "pong"})

        async def writer() -> None:
            nonlocal last_sequence
            while True:
                frame = await queue.get()
                allowed, code = await run_in_threadpool(
                    _recheck,
                    engine,
                    digest,
                    staff.tenant_id,
                    assignment_id,
                )
                if not allowed:
                    await websocket.close(code=code)
                    return
                if frame.get("kind") == "pong":
                    await websocket.send_json(
                        {"type": "pong", "sequence": last_sequence}
                    )
                    continue
                sequence = int(frame["sequence"])
                if sequence <= last_sequence:
                    continue
                await websocket.send_json(frame)
                last_sequence = sequence

        reader_task = asyncio.create_task(reader())
        writer_task = asyncio.create_task(writer())
        done, pending = await asyncio.wait(
            {reader_task, writer_task},
            return_when=asyncio.FIRST_COMPLETED,
        )
        for task in pending:
            task.cancel()
        await asyncio.gather(*pending, return_exceptions=True)
        for task in done:
            if task.cancelled():
                continue
            error = task.exception()
            if error is not None and not isinstance(error, WebSocketDisconnect):
                raise error
    except WebSocketDisconnect:
        pass
    finally:
        hub.unsubscribe(assignment_id, subscriber)
