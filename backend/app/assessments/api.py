"""Tenant-scoped assessment, version and assignment API."""

from datetime import datetime
from decimal import Decimal
from typing import Annotated, Any
from uuid import UUID

from fastapi import APIRouter, Depends, Request
from pydantic import BaseModel, ConfigDict, Field, field_validator

from app.academics import store as academics_store
from app.assessments import domain, store
from app.auth.api import (
    StaffHTTPError,
    StaffRoute,
    auth_engine,
    permission_context,
    require_csrf,
    require_origin,
)
from app.auth.store import Staff

READ_ROLES = frozenset({"admin", "director", "teacher"})
SUMMARY_ROLES = frozenset({"admin", "director"})


class AssessmentInput(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)

    subject_id: UUID
    name: Annotated[str, Field(min_length=1, max_length=200)]


class ItemInput(BaseModel):
    model_config = ConfigDict(extra="forbid")

    question_version_id: UUID
    position: Annotated[int, Field(strict=True, ge=0)]
    max_points: Decimal

    @field_validator("max_points", mode="before")
    @classmethod
    def canonical_points(cls, value: Any) -> Decimal:
        return domain.canonical_points(value)


class VersionInput(BaseModel):
    model_config = ConfigDict(extra="forbid")

    blueprint: dict[str, Any] = Field(default_factory=dict)
    feedback_policy: dict[str, Any] = Field(
        default_factory=lambda: {"show_score": True}
    )
    items: list[ItemInput]


class AssignmentInput(BaseModel):
    model_config = ConfigDict(extra="forbid")

    group_id: UUID
    exam_version_id: UUID
    starts_at: datetime
    ends_at: datetime
    duration_seconds: Annotated[int, Field(strict=True)]
    max_attempts: Annotated[int, Field(strict=True)]
    policy: dict[str, Any]


class AssessmentView(BaseModel):
    id: UUID
    subject_id: UUID
    name: str
    created_at: datetime


class AssessmentSummaryView(AssessmentView):
    latest_version: int | None
    latest_status: str | None


class VersionItemView(BaseModel):
    question_id: UUID
    version_id: UUID
    type: str
    stem: str
    points: Decimal
    max_points: Decimal
    position: int


class VersionView(BaseModel):
    id: UUID
    assessment_id: UUID
    assessment_name: str
    version: int
    status: str
    blueprint: dict[str, Any]
    feedback_policy: dict[str, Any]
    published_at: datetime | None
    created_at: datetime
    items: list[VersionItemView]


class AssignmentView(BaseModel):
    id: UUID
    group_id: UUID
    exam_version_id: UUID
    version: int
    code: str
    starts_at: datetime
    ends_at: datetime
    duration_seconds: int
    max_attempts: int
    policy: dict[str, Any]
    created_at: datetime


router = APIRouter(
    prefix="/api/v1/tenants/{tenant_id}",
    tags=["assessments"],
    route_class=StaffRoute,
)


def scoped_staff(tenant_id: UUID, staff: Staff) -> Staff:
    if tenant_id != staff.tenant_id:
        raise StaffHTTPError(404, "tenant_not_found", "Institution not found")
    return staff


def forbidden() -> StaffHTTPError:
    return StaffHTTPError(403, "permission_denied", "Permission denied")


def assessment_not_found() -> StaffHTTPError:
    return StaffHTTPError(404, "assessment_not_found", "Assessment not found")


def version_not_found() -> StaffHTTPError:
    return StaffHTTPError(404, "exam_version_not_found", "Exam version not found")


def group_not_found() -> StaffHTTPError:
    return StaffHTTPError(404, "group_not_found", "Group not found")


def subject_not_found() -> StaffHTTPError:
    return StaffHTTPError(404, "subject_not_found", "Subject not found")


def assignment_not_found() -> StaffHTTPError:
    return StaffHTTPError(404, "assignment_not_found", "Assignment not found")


def reader(staff: Staff) -> None:
    if not READ_ROLES.intersection(staff.roles):
        raise forbidden()


def writer(request: Request, context: tuple[Staff, str], tenant_id: UUID) -> Staff:
    staff = scoped_staff(tenant_id, context[0])
    require_origin(request)
    require_csrf(request, context[1])
    if "teacher" not in staff.roles:
        raise forbidden()
    return staff


def assessment_view(row: store.Assessment) -> dict[str, Any]:
    return AssessmentView(
        id=row.id,
        subject_id=row.subject_id,
        name=row.name,
        created_at=row.created_at,
    ).model_dump(mode="json")


def summary_view(row: store.AssessmentSummary) -> dict[str, Any]:
    return AssessmentSummaryView(
        id=row.id,
        subject_id=row.subject_id,
        name=row.name,
        created_at=row.created_at,
        latest_version=row.latest_version,
        latest_status=row.latest_status,
    ).model_dump(mode="json")


def version_view(conn, tenant_id: UUID, row: store.Version) -> dict[str, Any]:
    items = store.version_items(conn, tenant_id, row.id)
    return VersionView(
        id=row.id,
        assessment_id=row.assessment_id,
        assessment_name=row.assessment_name,
        version=row.version,
        status=row.status,
        blueprint=row.blueprint,
        feedback_policy=row.feedback_policy,
        published_at=row.published_at,
        created_at=row.created_at,
        items=[
            VersionItemView(
                question_id=item.question_id,
                version_id=item.version_id,
                type=item.type,
                stem=item.stem,
                points=item.points,
                max_points=item.max_points,
                position=item.position,
            )
            for item in items
        ],
    ).model_dump(mode="json")


def assignment_view(row: store.Assignment) -> dict[str, Any]:
    return AssignmentView(
        id=row.id,
        group_id=row.group_id,
        exam_version_id=row.exam_version_id,
        version=row.version,
        code=row.code,
        starts_at=row.starts_at,
        ends_at=row.ends_at,
        duration_seconds=row.duration_seconds,
        max_attempts=row.max_attempts,
        policy=row.policy,
        created_at=row.created_at,
    ).model_dump(mode="json")


def normalize_version(data: VersionInput) -> tuple[dict, dict]:
    try:
        return domain.blueprint(data.blueprint), domain.feedback_policy(
            data.feedback_policy
        )
    except domain.InvalidExam as error:
        raise StaffHTTPError(422, "invalid_exam_version", str(error)) from None


@router.post("/assessments", status_code=201)
def create_assessment(
    tenant_id: UUID,
    data: AssessmentInput,
    request: Request,
    context: Annotated[tuple[Staff, str], Depends(permission_context)],
) -> dict[str, Any]:
    staff = writer(request, context, tenant_id)
    with auth_engine(request).begin() as conn:
        if not academics_store.subject_in_tenant(
            conn, staff.tenant_id, data.subject_id
        ):
            raise subject_not_found()
        row = store.create_assessment(
            conn, staff.tenant_id, data.subject_id, staff.user_id, data.name
        )
    return assessment_view(row)


@router.get("/assessments")
def list_assessments(
    tenant_id: UUID,
    request: Request,
    context: Annotated[tuple[Staff, str], Depends(permission_context)],
) -> list[dict[str, Any]]:
    staff = scoped_staff(tenant_id, context[0])
    reader(staff)
    owner = None if SUMMARY_ROLES.intersection(staff.roles) else staff.user_id
    with auth_engine(request).connect() as conn:
        return [
            summary_view(row)
            for row in store.assessment_summaries(
                conn, staff.tenant_id, owner_user_id=owner
            )
        ]


@router.post("/assessments/{assessment_id}/versions", status_code=201)
def create_version(
    tenant_id: UUID,
    assessment_id: UUID,
    data: VersionInput,
    request: Request,
    context: Annotated[tuple[Staff, str], Depends(permission_context)],
) -> dict[str, Any]:
    staff = writer(request, context, tenant_id)
    blueprint, feedback = normalize_version(data)
    with auth_engine(request).begin() as conn:
        header = store.assessment(conn, staff.tenant_id, assessment_id)
        if header is None or header.owner_user_id != staff.user_id:
            raise assessment_not_found()
        points = store.question_points(
            conn,
            staff.tenant_id,
            [item.question_version_id for item in data.items],
        )
        try:
            items = domain.items([item.model_dump() for item in data.items], points)
        except domain.InvalidExam as error:
            raise StaffHTTPError(422, "invalid_exam_version", str(error)) from None
        created = store.append_version(
            conn, staff.tenant_id, assessment_id, blueprint, feedback, items
        )
        if created is None:
            raise assessment_not_found()
        row = store.version(conn, staff.tenant_id, assessment_id, created[1])
        if row is None:
            raise version_not_found()
        return version_view(conn, staff.tenant_id, row)


@router.post("/assessments/{assessment_id}/versions/{number}/publish")
def publish_version(
    tenant_id: UUID,
    assessment_id: UUID,
    number: int,
    request: Request,
    context: Annotated[tuple[Staff, str], Depends(permission_context)],
) -> dict[str, Any]:
    staff = writer(request, context, tenant_id)
    with auth_engine(request).begin() as conn:
        header = store.assessment(conn, staff.tenant_id, assessment_id)
        if header is None or header.owner_user_id != staff.user_id:
            raise assessment_not_found()
        row = store.version(conn, staff.tenant_id, assessment_id, number)
        if row is None:
            raise version_not_found()
        if row.status == "published":
            raise StaffHTTPError(
                409, "already_published", "Exam version is already published"
            )
        if not store.version_items(conn, staff.tenant_id, row.id):
            raise StaffHTTPError(
                422, "invalid_exam_version", "At least one item is required"
            )
        if not store.publish(conn, staff.tenant_id, assessment_id, number):
            raise StaffHTTPError(
                409, "already_published", "Exam version is already published"
            )
        updated = store.version(conn, staff.tenant_id, assessment_id, number)
        if updated is None:
            raise version_not_found()
        return version_view(conn, staff.tenant_id, updated)


@router.get("/assessments/{assessment_id}/versions/{number}")
def read_version(
    tenant_id: UUID,
    assessment_id: UUID,
    number: int,
    request: Request,
    context: Annotated[tuple[Staff, str], Depends(permission_context)],
) -> dict[str, Any]:
    staff = scoped_staff(tenant_id, context[0])
    reader(staff)
    with auth_engine(request).connect() as conn:
        row = store.version(conn, staff.tenant_id, assessment_id, number)
        if row is None:
            raise version_not_found()
        if not SUMMARY_ROLES.intersection(staff.roles):
            if row.owner_user_id != staff.user_id:
                raise version_not_found()
        return version_view(conn, staff.tenant_id, row)


@router.post("/assignments", status_code=201)
def create_assignment(
    tenant_id: UUID,
    data: AssignmentInput,
    request: Request,
    context: Annotated[tuple[Staff, str], Depends(permission_context)],
) -> dict[str, Any]:
    staff = writer(request, context, tenant_id)
    with auth_engine(request).begin() as conn:
        group = academics_store.group_for_import(conn, staff.tenant_id, data.group_id)
        if group is None or group.owner_user_id != staff.user_id:
            raise group_not_found()
        version = store.exam_version_header(conn, staff.tenant_id, data.exam_version_id)
        if version is None or version.assessment_owner_id != staff.user_id:
            raise version_not_found()
        if version.status != "published":
            raise StaffHTTPError(
                422,
                "invalid_assignment",
                "Exam version must be published before assigning",
            )
        try:
            policy = domain.assignment_policy(data.policy)
            starts_at, ends_at = domain.window(
                data.starts_at, data.ends_at, data.duration_seconds
            )
            max_attempts = domain.attempts(data.max_attempts)
        except domain.InvalidExam as error:
            raise StaffHTTPError(422, "invalid_assignment", str(error)) from None
        row = store.create_assignment(
            conn,
            staff.tenant_id,
            group.id,
            version.id,
            version.version,
            starts_at,
            ends_at,
            data.duration_seconds,
            max_attempts,
            policy,
        )
        if row is None:
            raise StaffHTTPError(
                409, "code_conflict", "Could not allocate an assignment code"
            )
        return assignment_view(row)


@router.get("/assignments")
def list_assignments(
    tenant_id: UUID,
    request: Request,
    context: Annotated[tuple[Staff, str], Depends(permission_context)],
) -> list[dict[str, Any]]:
    staff = scoped_staff(tenant_id, context[0])
    reader(staff)
    owner = None if SUMMARY_ROLES.intersection(staff.roles) else staff.user_id
    with auth_engine(request).connect() as conn:
        return [
            assignment_view(row)
            for row in store.assignment_summaries(
                conn, staff.tenant_id, owner_user_id=owner
            )
        ]


@router.get("/assignments/{assignment_id}")
def read_assignment(
    tenant_id: UUID,
    assignment_id: UUID,
    request: Request,
    context: Annotated[tuple[Staff, str], Depends(permission_context)],
) -> dict[str, Any]:
    staff = scoped_staff(tenant_id, context[0])
    reader(staff)
    with auth_engine(request).connect() as conn:
        row = store.assignment(conn, staff.tenant_id, assignment_id)
        if row is None:
            raise assignment_not_found()
        if not SUMMARY_ROLES.intersection(staff.roles):
            if row.group_owner_id != staff.user_id:
                raise assignment_not_found()
        return assignment_view(row)
