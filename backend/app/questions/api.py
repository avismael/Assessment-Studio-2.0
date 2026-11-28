from datetime import datetime
from decimal import Decimal
from typing import Annotated, Any
from uuid import UUID

from fastapi import APIRouter, Depends, Query, Request
from pydantic import BaseModel, ConfigDict, Field, field_validator
from sqlalchemy.exc import IntegrityError

from app.academics import store as academics_store
from app.auth.api import (
    StaffHTTPError,
    StaffRoute,
    auth_engine,
    permission_context,
    require_csrf,
    require_origin,
)
from app.auth.store import Staff
from app.questions import domain, store

READ_ROLES = frozenset({"admin", "director", "teacher"})
SUMMARY_ROLES = frozenset({"admin", "director"})


class QuestionContentInput(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)

    subject_id: UUID
    type: Annotated[str, Field(min_length=1, max_length=32)]
    stem: Annotated[str, Field(min_length=1, max_length=2000)]
    body: dict[str, Any]
    answer_key: dict[str, Any]
    points: Decimal
    bloom: Annotated[str, Field(min_length=1, max_length=16)]
    difficulty: Annotated[int, Field(strict=True)]
    tags: list[str]

    @field_validator("points", mode="before")
    @classmethod
    def canonical_points(cls, value: Any) -> Decimal:
        if isinstance(value, bool):
            raise ValueError("invalid points")
        if isinstance(value, str) and "e" in value.lower():
            raise ValueError("invalid points")
        try:
            points = Decimal(str(value))
        except Exception:
            raise ValueError("invalid points") from None
        if not points.is_finite() or not 0 < points <= 100:
            raise ValueError("invalid points")
        if points.as_tuple().exponent < -2:
            raise ValueError("invalid points")
        return points.quantize(Decimal("0.01"))


class QuestionSummaryView(BaseModel):
    id: UUID
    subject_id: UUID
    type: str
    stem: str
    points: Decimal
    bloom: str
    difficulty: int
    tags: list[str]
    version: int
    created_at: datetime


class QuestionVersionView(QuestionSummaryView):
    version_id: UUID
    body: dict[str, Any]
    answer_key: dict[str, Any]


router = APIRouter(
    prefix="/api/v1/tenants/{tenant_id}",
    tags=["question bank"],
    route_class=StaffRoute,
)


def scoped_staff(tenant_id: UUID, staff: Staff) -> Staff:
    if tenant_id != staff.tenant_id:
        raise StaffHTTPError(404, "tenant_not_found", "Institution not found")
    return staff


def forbidden() -> StaffHTTPError:
    return StaffHTTPError(403, "permission_denied", "Permission denied")


def not_found() -> StaffHTTPError:
    return StaffHTTPError(404, "question_not_found", "Question not found")


def subject_not_found() -> StaffHTTPError:
    return StaffHTTPError(404, "subject_not_found", "Subject not found")


def content(data: QuestionContentInput) -> dict[str, Any]:
    return {
        "type": data.type,
        "stem": data.stem,
        "body": data.body,
        "answer_key": data.answer_key,
        "points": data.points,
        "bloom": data.bloom,
        "difficulty": data.difficulty,
        "tags": data.tags,
    }


def validate(data: QuestionContentInput) -> None:
    try:
        domain.validate(**content(data))
    except domain.InvalidQuestion as error:
        raise StaffHTTPError(422, "invalid_question", str(error)) from None


def summary_view(row) -> dict[str, Any]:
    return QuestionSummaryView(
        id=row.id,
        subject_id=row.subject_id,
        type=row.type,
        stem=row.stem,
        points=row.points,
        bloom=row.bloom,
        difficulty=row.difficulty,
        tags=row.tags,
        version=row.version,
        created_at=row.created_at,
    ).model_dump(mode="json")


def full_view(row) -> dict[str, Any]:
    return QuestionVersionView(
        id=row.id,
        version_id=row.version_id,
        version=row.version,
        subject_id=row.subject_id,
        type=row.type,
        stem=row.stem,
        body=row.body,
        answer_key=row.answer_key,
        points=row.points,
        bloom=row.bloom,
        difficulty=row.difficulty,
        tags=row.tags,
        created_at=row.created_at,
    ).model_dump(mode="json")


def reader(staff: Staff) -> None:
    if not READ_ROLES.intersection(staff.roles):
        raise forbidden()


def visible(conn, staff: Staff, question_id: UUID, number: int | None = None):
    row = store.version(conn, staff.tenant_id, question_id, number)
    if row is None:
        raise not_found()
    if SUMMARY_ROLES.intersection(staff.roles):
        return summary_view(row)
    if row.owner_user_id != staff.user_id:
        raise not_found()
    return full_view(row)


def writer(request: Request, context: tuple[Staff, str], tenant_id: UUID) -> Staff:
    staff = scoped_staff(tenant_id, context[0])
    require_origin(request)
    require_csrf(request, context[1])
    if "teacher" not in staff.roles:
        raise forbidden()
    return staff


@router.get("/questions")
def list_questions(
    tenant_id: UUID,
    request: Request,
    context: Annotated[tuple[Staff, str], Depends(permission_context)],
    subject_id: UUID | None = Query(default=None),
    type: Annotated[str | None, Query(max_length=32)] = None,
    bloom: Annotated[str | None, Query(max_length=16)] = None,
    difficulty: int | None = Query(default=None),
    tag: Annotated[str | None, Query(max_length=32)] = None,
) -> list[dict[str, Any]]:
    staff = scoped_staff(tenant_id, context[0])
    reader(staff)
    owner = None if SUMMARY_ROLES.intersection(staff.roles) else staff.user_id
    with auth_engine(request).connect() as conn:
        return [
            summary_view(row)
            for row in store.summaries(
                conn,
                staff.tenant_id,
                owner_user_id=owner,
                subject_id=subject_id,
                question_type=type,
                bloom=bloom,
                difficulty=difficulty,
                tag=tag,
            )
        ]


@router.post("/questions", status_code=201)
def create_question(
    tenant_id: UUID,
    data: QuestionContentInput,
    request: Request,
    context: Annotated[tuple[Staff, str], Depends(permission_context)],
) -> dict[str, Any]:
    staff = writer(request, context, tenant_id)
    validate(data)
    try:
        with auth_engine(request).begin() as conn:
            if not academics_store.subject_in_tenant(
                conn, staff.tenant_id, data.subject_id
            ):
                raise subject_not_found()
            row = store.create(
                conn,
                staff.tenant_id,
                data.subject_id,
                staff.user_id,
                content(data),
            )
    except IntegrityError as error:
        if getattr(error.orig, "sqlstate", None) == "23503":
            raise subject_not_found() from None
        raise
    return full_view(row)


@router.get("/questions/{question_id}")
def read_question(
    tenant_id: UUID,
    question_id: UUID,
    request: Request,
    context: Annotated[tuple[Staff, str], Depends(permission_context)],
) -> dict[str, Any]:
    staff = scoped_staff(tenant_id, context[0])
    reader(staff)
    with auth_engine(request).connect() as conn:
        return visible(conn, staff, question_id)


@router.post("/questions/{question_id}/versions", status_code=201)
def create_question_version(
    tenant_id: UUID,
    question_id: UUID,
    data: QuestionContentInput,
    request: Request,
    context: Annotated[tuple[Staff, str], Depends(permission_context)],
) -> dict[str, Any]:
    staff = writer(request, context, tenant_id)
    validate(data)
    with auth_engine(request).begin() as conn:
        header = store.question(conn, staff.tenant_id, question_id)
        if header is None or header.owner_user_id != staff.user_id:
            raise not_found()
        if data.subject_id != header.subject_id:
            raise StaffHTTPError(
                422, "invalid_question", "Subject cannot change between versions"
            )
        if not academics_store.subject_in_tenant(
            conn, staff.tenant_id, data.subject_id
        ):
            raise subject_not_found()
        row = store.append_version(conn, staff.tenant_id, question_id, content(data))
    return full_view(row)


@router.get("/questions/{question_id}/versions/{number}")
def read_question_version(
    tenant_id: UUID,
    question_id: UUID,
    number: int,
    request: Request,
    context: Annotated[tuple[Staff, str], Depends(permission_context)],
) -> dict[str, Any]:
    staff = scoped_staff(tenant_id, context[0])
    reader(staff)
    with auth_engine(request).connect() as conn:
        return visible(conn, staff, question_id, number)
