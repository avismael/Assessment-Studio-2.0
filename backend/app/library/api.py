"""Curated library: authoring, review states and import into the bank."""

from decimal import Decimal
from typing import Annotated, Any
from uuid import UUID, uuid4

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
from app.grading.store import insert_audit_event
from app.library import domain, store
from app.questions import domain as questions_domain
from app.questions import store as questions_store
from app.questions.api import full_view as question_view

READ_ROLES = frozenset(
    {"admin", "director", "teacher", "curator", "supervisor", "committee"}
)
MAX_TAGS = 10


class LibraryContentInput(BaseModel):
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
    license: Annotated[str, Field(min_length=1, max_length=domain.MAX_LICENSE)]
    alt_text: Annotated[
        str | None, Field(min_length=1, max_length=domain.MAX_ALT_TEXT)
    ] = None
    source: Annotated[str | None, Field(min_length=1, max_length=domain.MAX_SOURCE)] = (
        None
    )

    @field_validator("points", mode="before")
    @classmethod
    def canonical_points(cls, value: Any) -> Decimal:
        if isinstance(value, bool):
            raise ValueError("invalid points")
        if isinstance(value, str) and "e" in value.lower():
            raise ValueError("invalid points")
        try:
            points = Decimal(str(value))
        except ValueError, ArithmeticError:
            raise ValueError("invalid points") from None
        if not points.is_finite() or not 0 < points <= 100:
            raise ValueError("invalid points")
        if points.as_tuple().exponent < -2:
            raise ValueError("invalid points")
        return points.quantize(Decimal("0.01"))


class LibraryUpdateInput(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)

    type: Annotated[str | None, Field(min_length=1, max_length=32)] = None
    stem: Annotated[str | None, Field(min_length=1, max_length=2000)] = None
    body: dict[str, Any] | None = None
    answer_key: dict[str, Any] | None = None
    points: Decimal | None = None
    bloom: Annotated[str | None, Field(min_length=1, max_length=16)] = None
    difficulty: Annotated[int | None, Field(strict=True)] = None
    tags: list[str] | None = None
    license: Annotated[
        str | None, Field(min_length=1, max_length=domain.MAX_LICENSE)
    ] = None
    alt_text: Annotated[
        str | None, Field(min_length=1, max_length=domain.MAX_ALT_TEXT)
    ] = None
    source: Annotated[str | None, Field(min_length=1, max_length=domain.MAX_SOURCE)] = (
        None
    )

    @field_validator("points", mode="before")
    @classmethod
    def canonical_points(cls, value: Any) -> Decimal | None:
        if value is None:
            return None
        return LibraryContentInput.canonical_points(value)


class ReviewInput(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)

    note: Annotated[
        str | None, Field(min_length=1, max_length=domain.MAX_REVIEW_NOTE)
    ] = None


class RejectInput(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)

    note: Annotated[str, Field(min_length=1, max_length=domain.MAX_REVIEW_NOTE)]


router = APIRouter(
    prefix="/api/v1/tenants/{tenant_id}",
    tags=["library"],
    route_class=StaffRoute,
)


def scoped_staff(tenant_id: UUID, staff: Staff) -> Staff:
    if tenant_id != staff.tenant_id:
        raise StaffHTTPError(404, "tenant_not_found", "Institution not found")
    return staff


def forbidden() -> StaffHTTPError:
    return StaffHTTPError(403, "permission_denied", "Permission denied")


def item_not_found() -> StaffHTTPError:
    return StaffHTTPError(404, "library_item_not_found", "Library item not found")


def subject_not_found() -> StaffHTTPError:
    return StaffHTTPError(404, "subject_not_found", "Subject not found")


def invalid_transition() -> StaffHTTPError:
    return StaffHTTPError(
        409, "invalid_transition", "Library item state does not allow this action"
    )


def writer(request: Request, context: tuple[Staff, str], tenant_id: UUID) -> Staff:
    staff = scoped_staff(tenant_id, context[0])
    require_origin(request)
    require_csrf(request, context[1])
    return staff


def _curator(staff: Staff) -> bool:
    return "curator" in staff.roles


def _owner_or_curator(staff: Staff, item: store.LibraryItem) -> bool:
    return item.created_by == staff.user_id or _curator(staff)


def _content(data: BaseModel, subject_id: UUID | None) -> dict[str, Any]:
    values = data.model_dump()
    values.pop("subject_id", None)
    return {"subject_id": subject_id, **values}


def validate(content: dict[str, Any]) -> None:
    try:
        questions_domain.validate(
            type=content["type"],
            stem=content["stem"],
            body=content["body"],
            answer_key=content["answer_key"],
            points=content["points"],
            bloom=content["bloom"],
            difficulty=content["difficulty"],
            tags=content["tags"],
        )
    except questions_domain.InvalidQuestion as error:
        raise StaffHTTPError(422, "invalid_question", str(error)) from None


def item_view(item: store.LibraryItem, *, include_answer_key: bool) -> dict[str, Any]:
    body: dict[str, Any] = {
        "id": item.id,
        "subject_id": item.subject_id,
        "type": item.type,
        "stem": item.stem,
        "body": item.body,
        "points": item.points,
        "bloom": item.bloom,
        "difficulty": item.difficulty,
        "tags": item.tags,
        "license": item.license,
        "alt_text": item.alt_text,
        "source": item.source,
        "status": item.status,
        "created_by": item.created_by,
        "reviewed_by": item.reviewed_by,
        "reviewed_at": item.reviewed_at,
        "review_note": item.review_note,
        "created_at": item.created_at,
        "updated_at": item.updated_at,
    }
    if include_answer_key:
        body["answer_key"] = item.answer_key
    return body


@router.get("/library")
def list_library(
    tenant_id: UUID,
    request: Request,
    context: Annotated[tuple[Staff, str], Depends(permission_context)],
    subject_id: UUID | None = Query(default=None),
    status: Annotated[str | None, Query(max_length=16)] = None,
) -> list[dict[str, Any]]:
    staff = scoped_staff(tenant_id, context[0])
    if not READ_ROLES.intersection(staff.roles):
        raise forbidden()
    if status is not None and status not in domain.STATUSES:
        raise StaffHTTPError(422, "invalid_request", "Invalid library status")
    with auth_engine(request).connect() as conn:
        rows = store.listed(
            conn,
            staff.tenant_id,
            viewer_id=staff.user_id,
            curator=_curator(staff),
            subject_id=subject_id,
            status=status,
        )
    return [
        item_view(
            row,
            include_answer_key=_curator(staff) or row.created_by == staff.user_id,
        )
        for row in rows
    ]


@router.post("/library", status_code=201)
def create_library_item(
    tenant_id: UUID,
    data: LibraryContentInput,
    request: Request,
    context: Annotated[tuple[Staff, str], Depends(permission_context)],
) -> dict[str, Any]:
    staff = writer(request, context, tenant_id)
    if "teacher" not in staff.roles:
        raise forbidden()
    content = _content(data, data.subject_id)
    validate(content)
    correlation = uuid4()
    try:
        with auth_engine(request).begin() as conn:
            if not academics_store.subject_in_tenant(
                conn, staff.tenant_id, data.subject_id
            ):
                raise subject_not_found()
            item = store.create(conn, staff.tenant_id, staff.user_id, content)
            insert_audit_event(
                conn,
                staff.tenant_id,
                staff.user_id,
                "library.create",
                "library_item",
                item.id,
                "success",
                correlation,
                {"status": item.status, "subject_id": str(item.subject_id)},
            )
    except IntegrityError as error:
        if getattr(error.orig, "sqlstate", None) == "23503":
            raise subject_not_found() from None
        raise
    return item_view(item, include_answer_key=True)


@router.patch("/library/{item_id}")
def update_library_item(
    tenant_id: UUID,
    item_id: UUID,
    data: LibraryUpdateInput,
    request: Request,
    context: Annotated[tuple[Staff, str], Depends(permission_context)],
) -> dict[str, Any]:
    staff = writer(request, context, tenant_id)
    changes = data.model_dump(exclude_unset=True)
    with auth_engine(request).begin() as conn:
        item = store.item(conn, staff.tenant_id, item_id, lock=True)
        if item is None or not _owner_or_curator(staff, item):
            raise item_not_found()
        if item.status != "draft":
            raise invalid_transition()
        merged = {
            "subject_id": item.subject_id,
            "type": item.type,
            "stem": item.stem,
            "body": item.body,
            "answer_key": item.answer_key,
            "points": item.points,
            "bloom": item.bloom,
            "difficulty": item.difficulty,
            "tags": item.tags,
            "license": item.license,
            "alt_text": item.alt_text,
            "source": item.source,
        }
        for field in (
            "type",
            "stem",
            "body",
            "answer_key",
            "points",
            "bloom",
            "difficulty",
            "tags",
            "license",
            "alt_text",
            "source",
        ):
            if field in changes:
                merged[field] = changes[field]
        validate(merged)
        updated = store.update_draft(conn, staff.tenant_id, item_id, merged)
        if updated is None:
            raise invalid_transition()
        insert_audit_event(
            conn,
            staff.tenant_id,
            staff.user_id,
            "library.update",
            "library_item",
            item_id,
            "success",
            uuid4(),
            {"status": updated.status, "fields": sorted(changes)},
        )
    return item_view(updated, include_answer_key=True)


@router.post("/library/{item_id}/submit")
def submit_library_item(
    tenant_id: UUID,
    item_id: UUID,
    request: Request,
    context: Annotated[tuple[Staff, str], Depends(permission_context)],
) -> dict[str, Any]:
    staff = writer(request, context, tenant_id)
    with auth_engine(request).begin() as conn:
        item = store.item(conn, staff.tenant_id, item_id, lock=True)
        if item is None or not _owner_or_curator(staff, item):
            raise item_not_found()
        updated = store.submit(conn, staff.tenant_id, item_id)
        if updated is None:
            raise invalid_transition()
        insert_audit_event(
            conn,
            staff.tenant_id,
            staff.user_id,
            "library.submit",
            "library_item",
            item_id,
            "success",
            uuid4(),
            {"status": updated.status},
        )
    return item_view(updated, include_answer_key=True)


@router.post("/library/{item_id}/approve")
def approve_library_item(
    tenant_id: UUID,
    item_id: UUID,
    data: ReviewInput,
    request: Request,
    context: Annotated[tuple[Staff, str], Depends(permission_context)],
) -> dict[str, Any]:
    staff = writer(request, context, tenant_id)
    if not _curator(staff):
        raise forbidden()
    with auth_engine(request).begin() as conn:
        item = store.item(conn, staff.tenant_id, item_id, lock=True)
        if item is None:
            raise item_not_found()
        updated = store.approve(
            conn, staff.tenant_id, item_id, staff.user_id, data.note
        )
        if updated is None:
            raise invalid_transition()
        insert_audit_event(
            conn,
            staff.tenant_id,
            staff.user_id,
            "library.approve",
            "library_item",
            item_id,
            "success",
            uuid4(),
            {"status": updated.status, "note": data.note},
        )
    return item_view(updated, include_answer_key=True)


@router.post("/library/{item_id}/reject")
def reject_library_item(
    tenant_id: UUID,
    item_id: UUID,
    data: RejectInput,
    request: Request,
    context: Annotated[tuple[Staff, str], Depends(permission_context)],
) -> dict[str, Any]:
    staff = writer(request, context, tenant_id)
    if not _curator(staff):
        raise forbidden()
    with auth_engine(request).begin() as conn:
        item = store.item(conn, staff.tenant_id, item_id, lock=True)
        if item is None:
            raise item_not_found()
        updated = store.reject(conn, staff.tenant_id, item_id, staff.user_id, data.note)
        if updated is None:
            raise invalid_transition()
        insert_audit_event(
            conn,
            staff.tenant_id,
            staff.user_id,
            "library.reject",
            "library_item",
            item_id,
            "success",
            uuid4(),
            {"status": updated.status, "note": data.note},
        )
    return item_view(updated, include_answer_key=True)


@router.post("/library/{item_id}/import-into-bank", status_code=201)
def import_library_item(
    tenant_id: UUID,
    item_id: UUID,
    request: Request,
    context: Annotated[tuple[Staff, str], Depends(permission_context)],
) -> dict[str, Any]:
    staff = writer(request, context, tenant_id)
    if "teacher" not in staff.roles:
        raise forbidden()
    with auth_engine(request).begin() as conn:
        item = store.item(conn, staff.tenant_id, item_id, lock=True)
        if item is None:
            raise item_not_found()
        if item.status != "approved":
            raise invalid_transition()
        tags = list(item.tags)
        if domain.ATTRIBUTION_TAG not in tags and len(tags) < MAX_TAGS:
            tags.append(domain.ATTRIBUTION_TAG)
        content = {
            "type": item.type,
            "stem": item.stem,
            "body": item.body,
            "answer_key": item.answer_key,
            "points": item.points,
            "bloom": item.bloom,
            "difficulty": item.difficulty,
            "tags": tags,
        }
        try:
            created = questions_store.create(
                conn, staff.tenant_id, item.subject_id, staff.user_id, content
            )
        except IntegrityError as error:
            if getattr(error.orig, "sqlstate", None) == "23503":
                raise subject_not_found() from None
            raise
        insert_audit_event(
            conn,
            staff.tenant_id,
            staff.user_id,
            "library.import",
            "library_item",
            item_id,
            "success",
            uuid4(),
            {
                "library_item_id": str(item.id),
                "source": item.source,
                "license": item.license,
                "question_id": str(created.id),
                "question_version_id": str(created.version_id),
            },
        )
    return question_view(created)
