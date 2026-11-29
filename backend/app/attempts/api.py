"""HTTP surface for enrollment PINs, student access and attempts."""

from datetime import datetime
from decimal import Decimal
from typing import Annotated, Any
from uuid import UUID

from fastapi import APIRouter, Depends, Header, Request, Response
from pydantic import BaseModel, ConfigDict, Field

from app.assessments import store as assessments_store
from app.attempts import domain, store
from app.auth import store as auth_store
from app.auth.api import (
    StaffHTTPError,
    StaffRoute,
    auth_engine,
    permission_context,
    require_csrf,
    require_origin,
)
from app.auth.domain import csrf_token, fresh_token, session_digest
from app.auth.store import Staff
from app.observability.clientip import client_ip
from app.support import store as support_store

STUDENT_COOKIE = "__Host-student_session"
ACCESS_DENIED = "Invalid access"


class AccessInput(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)

    tenant_slug: Annotated[str, Field(min_length=1, max_length=63)]
    assignment_code: Annotated[str, Field(min_length=1, max_length=16)]
    nie: Annotated[str, Field(min_length=1, max_length=32)]
    pin: Annotated[str, Field(min_length=1, max_length=128)]


class AnswerInput(BaseModel):
    model_config = ConfigDict(extra="forbid")

    response: Any
    expected_revision: Annotated[int, Field(strict=True, ge=0)] | None = None


class AccessView(BaseModel):
    first_name: str
    last_name: str
    assignment_id: UUID
    starts_at: datetime
    ends_at: datetime
    csrf_token: str
    expires_at: datetime


class AttemptItemView(BaseModel):
    item_id: UUID
    position: int
    type: str
    stem: str
    body: dict[str, Any]
    points: Decimal
    max_points: Decimal


class AnswerView(BaseModel):
    item_id: UUID
    response: Any
    revision: int
    server_received_at: datetime


class AttemptView(BaseModel):
    attempt_id: UUID
    status: str
    started_at: datetime
    deadline_at: datetime
    submitted_at: datetime | None
    assignment_code: str
    items: list[AttemptItemView]
    answers: list[AnswerView]


class SavedAnswerView(BaseModel):
    item_id: UUID
    revision: int
    server_received_at: datetime


class SupportMessageView(BaseModel):
    id: UUID
    body: str
    created_at: datetime
    acknowledged_at: datetime | None


class SupportStateView(BaseModel):
    attempt_id: UUID
    status: str
    paused: bool
    paused_at: datetime | None
    extra_attempts: int
    deadline_at: datetime
    messages: list[SupportMessageView]


class PinView(BaseModel):
    student_id: UUID
    external_id: str
    first_name: str
    last_name: str
    pin: str


router = APIRouter(prefix="/api/v1", route_class=StaffRoute)


def assignment_not_found() -> StaffHTTPError:
    return StaffHTTPError(404, "assignment_not_found", "Assignment not found")


def attempt_not_found() -> StaffHTTPError:
    return StaffHTTPError(404, "attempt_not_found", "Attempt not found")


def item_not_found() -> StaffHTTPError:
    return StaffHTTPError(404, "item_not_found", "Item not found")


def invalid_session() -> StaffHTTPError:
    return StaffHTTPError(401, "invalid_session", "Valid student session required")


def invalid_access() -> StaffHTTPError:
    return StaffHTTPError(401, "invalid_access", ACCESS_DENIED)


def student_session(conn, request: Request) -> tuple[store.Session, str]:
    token = request.cookies.get(STUDENT_COOKIE)
    if not token or len(token) != 43 or not token.isascii():
        raise invalid_session()
    session = store.read_session(conn, session_digest(token))
    if session is None:
        raise invalid_session()
    return session, token


def attempt_view(state: store.AttemptState) -> dict[str, Any]:
    return AttemptView(
        attempt_id=state.header.id,
        status=state.header.status,
        started_at=state.header.started_at,
        deadline_at=state.header.deadline_at,
        submitted_at=state.header.submitted_at,
        assignment_code=state.header.assignment_code,
        items=[
            AttemptItemView(
                item_id=item.item_id,
                position=item.position,
                type=item.type,
                stem=item.stem,
                body=item.body,
                points=item.points,
                max_points=item.max_points,
            )
            for item in state.items
        ],
        answers=[
            AnswerView(
                item_id=answer.item_id,
                response=answer.response,
                revision=answer.revision,
                server_received_at=answer.server_received_at,
            )
            for answer in state.answers
        ],
    ).model_dump(mode="json")


def support_view(state: support_store.SupportState) -> dict[str, Any]:
    return SupportStateView(
        attempt_id=state.attempt_id,
        status=state.status,
        paused=state.paused_at is not None,
        paused_at=state.paused_at,
        extra_attempts=state.extra_attempts,
        deadline_at=state.deadline_at,
        messages=[
            SupportMessageView(
                id=message.id,
                body=message.body,
                created_at=message.created_at,
                acknowledged_at=message.acknowledged_at,
            )
            for message in state.messages
        ],
    ).model_dump(mode="json")


@router.post(
    "/tenants/{tenant_id}/assignments/{assignment_id}/pins",
    tags=["student access"],
)
def rotate_pins(
    tenant_id: UUID,
    assignment_id: UUID,
    request: Request,
    context: Annotated[tuple[Staff, str], Depends(permission_context)],
) -> list[dict[str, Any]]:
    staff = context[0]
    if tenant_id != staff.tenant_id:
        raise StaffHTTPError(404, "tenant_not_found", "Institution not found")
    require_origin(request)
    require_csrf(request, context[1])
    if "teacher" not in staff.roles:
        raise StaffHTTPError(403, "permission_denied", "Permission denied")
    with auth_engine(request).begin() as conn:
        assignment = assessments_store.assignment(conn, staff.tenant_id, assignment_id)
        if assignment is None or assignment.group_owner_id != staff.user_id:
            raise assignment_not_found()
        targets = store.group_enrollments(conn, staff.tenant_id, assignment.group_id)
        pins = [(target, domain.new_pin()) for target in targets]
        if len({pin for _, pin in pins}) != len(pins):
            raise StaffHTTPError(409, "pin_conflict", "Could not allocate PINs, retry")
        store.upsert_pins(
            conn,
            staff.tenant_id,
            [(target.enrollment_id, domain.pin_digest(pin)) for target, pin in pins],
        )
        store.revoke_enrollment_sessions(
            conn, staff.tenant_id, [target.enrollment_id for target, _ in pins]
        )
    return [
        PinView(
            student_id=target.student_id,
            external_id=target.external_id,
            first_name=target.first_name,
            last_name=target.last_name,
            pin=pin,
        ).model_dump(mode="json")
        for target, pin in pins
    ]


@router.post("/student/access", tags=["student attempts"])
def access(data: AccessInput, request: Request, response: Response) -> dict[str, Any]:
    engine = auth_engine(request)
    peer = client_ip(request)
    retry = auth_store.consume_login_attempt(
        engine, session_digest(f"student-access:{peer}")
    )
    if retry is not None:
        raise StaffHTTPError(
            429, "access_limited", "Too many access attempts", retry=retry
        )
    token = fresh_token()
    with engine.begin() as conn:
        try:
            grant = store.grant_access(
                conn,
                data.tenant_slug,
                data.assignment_code,
                data.nie,
                domain.pin_digest(data.pin),
                session_digest(token),
            )
        except store.WindowClosed:
            raise StaffHTTPError(
                403, "assignment_closed", "Access is not available"
            ) from None
    if grant is None:
        raise invalid_access()
    response.set_cookie(
        STUDENT_COOKIE,
        token,
        max_age=store.ACCESS_SESSION_SECONDS,
        path="/",
        secure=True,
        httponly=True,
        samesite="strict",
    )
    return AccessView(
        first_name=grant.first_name,
        last_name=grant.last_name,
        assignment_id=grant.session.assignment_id,
        starts_at=grant.starts_at,
        ends_at=grant.ends_at,
        csrf_token=csrf_token(token),
        expires_at=grant.session.expires_at,
    ).model_dump(mode="json")


@router.post("/student/attempts", tags=["student attempts"])
def start_attempt(request: Request) -> dict[str, Any]:
    require_origin(request)
    with auth_engine(request).begin() as conn:
        session, token = student_session(conn, request)
        require_csrf(request, token)
        try:
            header = store.start_attempt(conn, session)
        except store.WindowClosed:
            raise StaffHTTPError(
                403, "assignment_closed", "Access is not available"
            ) from None
        state = (
            store.attempt_state(
                conn, session.tenant_id, session.student_id, header.id, touch=False
            )
            if header is not None
            else None
        )
    if header is None:
        raise StaffHTTPError(409, "attempt_limit_reached", "No attempts left")
    if state is None:
        raise attempt_not_found()
    return attempt_view(state)


@router.get("/student/attempts/{attempt_id}", tags=["student attempts"])
def read_attempt(attempt_id: UUID, request: Request) -> dict[str, Any]:
    with auth_engine(request).begin() as conn:
        session, _ = student_session(conn, request)
        state = store.attempt_state(
            conn, session.tenant_id, session.student_id, attempt_id, touch=True
        )
    if state is None:
        raise attempt_not_found()
    return attempt_view(state)


@router.get("/student/attempts/{attempt_id}/support", tags=["student support"])
def read_support(attempt_id: UUID, request: Request) -> dict[str, Any]:
    with auth_engine(request).begin() as conn:
        session, _ = student_session(conn, request)
        state = support_store.student_support(
            conn, session.tenant_id, session.student_id, attempt_id
        )
    if state is None:
        raise attempt_not_found()
    return support_view(state)


@router.put(
    "/student/attempts/{attempt_id}/answers/{item_id}",
    tags=["student attempts"],
)
def save_answer(
    attempt_id: UUID,
    item_id: UUID,
    data: AnswerInput,
    request: Request,
) -> dict[str, Any]:
    require_origin(request)
    with auth_engine(request).begin() as conn:
        session, token = student_session(conn, request)
        require_csrf(request, token)
        try:
            domain.answer_response(data.response)
        except domain.InvalidAttempt as error:
            raise StaffHTTPError(422, "invalid_answer", str(error)) from None
        try:
            saved = store.save_answer(
                conn,
                session.tenant_id,
                session.student_id,
                attempt_id,
                item_id,
                data.response,
                data.expected_revision,
            )
        except store.AttemptNotFound:
            raise attempt_not_found() from None
        except store.ItemNotFound:
            raise item_not_found() from None
        except store.AttemptClosed:
            raise StaffHTTPError(
                409, "attempt_closed", "Attempt is no longer active"
            ) from None
        except store.AttemptPaused:
            raise StaffHTTPError(409, "attempt_paused", "Attempt is paused") from None
        except store.RevisionConflict:
            raise StaffHTTPError(
                409, "revision_conflict", "Answer revision conflict"
            ) from None
        notification = (
            support_store.attempt_notification(conn, session.tenant_id, attempt_id)
            if saved is not None
            else None
        )
    if saved is None:
        raise StaffHTTPError(409, "attempt_expired", "Attempt expired")
    if notification is not None:
        request.app.state.support_hub.publish(
            notification.assignment_id, notification.frame
        )
    revision, received_at = saved
    return SavedAnswerView(
        item_id=item_id,
        revision=revision,
        server_received_at=received_at,
    ).model_dump(mode="json")


@router.post("/student/attempts/{attempt_id}/submit", tags=["student attempts"])
async def submit_attempt(
    attempt_id: UUID,
    request: Request,
    idempotency_key: Annotated[str | None, Header(alias="Idempotency-Key")] = None,
) -> dict[str, Any]:
    require_origin(request)
    raw_body = await request.body()
    with auth_engine(request).begin() as conn:
        session, token = student_session(conn, request)
        require_csrf(request, token)
        try:
            key = domain.idempotency_key(idempotency_key)
        except domain.InvalidAttempt as error:
            raise StaffHTTPError(422, "invalid_idempotency_key", str(error)) from None
        try:
            receipt = store.submit_attempt(
                conn,
                session.tenant_id,
                session.student_id,
                attempt_id,
                key,
                domain.submit_request_hash(attempt_id, raw_body),
            )
        except store.AttemptNotFound:
            raise attempt_not_found() from None
        except store.SubmitConflict:
            raise StaffHTTPError(
                409, "submit_conflict", "Submission conflicts with a prior request"
            ) from None
        notification = (
            support_store.attempt_notification(conn, session.tenant_id, attempt_id)
            if receipt is not None
            else None
        )
    if receipt is None:
        raise StaffHTTPError(409, "attempt_expired", "Attempt expired")
    if notification is not None:
        request.app.state.support_hub.publish(
            notification.assignment_id, notification.frame
        )
    return receipt


@router.get("/student/attempts/{attempt_id}/receipt", tags=["student attempts"])
def read_receipt(attempt_id: UUID, request: Request) -> dict[str, Any]:
    with auth_engine(request).connect() as conn:
        session, _ = student_session(conn, request)
        try:
            return store.receipt(
                conn, session.tenant_id, session.student_id, attempt_id
            )
        except store.AttemptNotFound:
            raise attempt_not_found() from None
        except store.ReceiptUnavailable:
            raise StaffHTTPError(
                409, "receipt_unavailable", "Receipt is not available yet"
            ) from None
