"""Tenant-scoped grading, review, live panel, CSV grades and audit API."""

from datetime import datetime
from decimal import Decimal
from typing import Annotated, Any
from uuid import UUID, uuid4

from fastapi import APIRouter, Depends, Query, Request, Response
from pydantic import BaseModel, ConfigDict, Field, field_validator

from app.academics import store as academics_store
from app.assessments import store as assessments_store
from app.auth.api import (
    StaffHTTPError,
    StaffRoute,
    auth_engine,
    permission_context,
    require_csrf,
    require_origin,
)
from app.auth.store import Staff
from app.grading import domain, store

READ_ROLES = frozenset({"admin", "director", "teacher"})
SUMMARY_ROLES = frozenset({"admin", "director"})


class ManualGradeInput(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)

    points: Decimal | None = None
    rationale: Annotated[str, Field(min_length=1, max_length=500)]
    status: str

    @field_validator("points", mode="before")
    @classmethod
    def canonical_points(cls, value: Any) -> Decimal | None:
        if value is None:
            return None
        return domain.manual_points(value)


class AttemptTotalsView(BaseModel):
    attempt_id: UUID
    status: str
    earned_points: Decimal | None
    max_points: Decimal | None
    score: Decimal | None
    graded_at: datetime | None


class RevisionView(BaseModel):
    id: UUID
    answer_id: UUID
    source: str
    status: str
    points: Decimal | None
    rationale: str | None
    reviewer_id: UUID | None
    created_at: datetime


class LatestGradeView(BaseModel):
    source: str
    status: str
    points: Decimal | None
    rationale: str | None
    created_at: datetime


class ReviewItemView(BaseModel):
    item_id: UUID
    answer_id: UUID | None
    type: str
    stem: str
    max_points: Decimal
    response: Any
    latest: LatestGradeView | None


class ReviewView(BaseModel):
    attempt_id: UUID
    status: str
    items: list[ReviewItemView]


class ManualGradeView(BaseModel):
    revision: RevisionView
    attempt: AttemptTotalsView


class PanelRowView(BaseModel):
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


class AuditEventView(BaseModel):
    id: UUID
    actor_user_id: UUID | None
    action: str
    target_type: str
    target_id: UUID | None
    result: str
    correlation_id: UUID
    metadata: dict[str, Any]
    created_at: datetime


router = APIRouter(
    prefix="/api/v1/tenants/{tenant_id}",
    tags=["grading"],
    route_class=StaffRoute,
)


def scoped_staff(tenant_id: UUID, staff: Staff) -> Staff:
    if tenant_id != staff.tenant_id:
        raise StaffHTTPError(404, "tenant_not_found", "Institution not found")
    return staff


def forbidden() -> StaffHTTPError:
    return StaffHTTPError(403, "permission_denied", "Permission denied")


def attempt_not_found() -> StaffHTTPError:
    return StaffHTTPError(404, "attempt_not_found", "Attempt not found")


def answer_not_found() -> StaffHTTPError:
    return StaffHTTPError(404, "answer_not_found", "Answer not found")


def assignment_not_found() -> StaffHTTPError:
    return StaffHTTPError(404, "assignment_not_found", "Assignment not found")


def group_not_found() -> StaffHTTPError:
    return StaffHTTPError(404, "group_not_found", "Group not found")


def reader(staff: Staff) -> None:
    if not READ_ROLES.intersection(staff.roles):
        raise forbidden()


def teacher_writer(
    request: Request, context: tuple[Staff, str], tenant_id: UUID
) -> Staff:
    staff = scoped_staff(tenant_id, context[0])
    require_origin(request)
    require_csrf(request, context[1])
    if "teacher" not in staff.roles:
        raise forbidden()
    return staff


def owner_access(staff: Staff, group_owner_id: UUID | None) -> None:
    if SUMMARY_ROLES.intersection(staff.roles):
        return
    if group_owner_id != staff.user_id:
        raise attempt_not_found()


def totals_view(row: store.AttemptTotals) -> AttemptTotalsView:
    return AttemptTotalsView(
        attempt_id=row.attempt_id,
        status=row.status,
        earned_points=row.earned_points,
        max_points=row.max_points,
        score=row.score,
        graded_at=row.graded_at,
    )


def panel_view(row: store.PanelRow) -> PanelRowView:
    return PanelRowView(
        student_id=row.student_id,
        external_id=row.external_id,
        first_name=row.first_name,
        last_name=row.last_name,
        attempt_id=row.attempt_id,
        status=row.status,
        started_at=row.started_at,
        submitted_at=row.submitted_at,
        last_seen_at=row.last_seen_at,
        earned_points=row.earned_points,
        max_points=row.max_points,
        score=row.score,
    )


def revision_view(row: store.GradeRevision) -> RevisionView:
    return RevisionView(
        id=row.id,
        answer_id=row.answer_id,
        source=row.source,
        status=row.status,
        points=row.points,
        rationale=row.rationale,
        reviewer_id=row.reviewer_id,
        created_at=row.created_at,
    )


def review_view(scope: store.AttemptScope, items: list[store.ReviewItem]) -> ReviewView:
    return ReviewView(
        attempt_id=scope.id,
        status=scope.status,
        items=[
            ReviewItemView(
                item_id=item.item_id,
                answer_id=item.revision.answer_id if item.revision else None,
                type=item.type,
                stem=item.stem,
                max_points=item.max_points,
                response=item.response,
                latest=(
                    LatestGradeView(
                        source=item.revision.source,
                        status=item.revision.status,
                        points=item.revision.points,
                        rationale=item.revision.rationale,
                        created_at=item.revision.created_at,
                    )
                    if item.revision
                    else None
                ),
            )
            for item in items
        ],
    )


@router.post("/attempts/{attempt_id}/grade")
def grade_attempt(
    tenant_id: UUID,
    attempt_id: UUID,
    request: Request,
    context: Annotated[tuple[Staff, str], Depends(permission_context)],
) -> dict[str, Any]:
    staff = teacher_writer(request, context, tenant_id)
    correlation = uuid4()
    with auth_engine(request).begin() as conn:
        scope = store.attempt_scope(conn, staff.tenant_id, attempt_id, lock=True)
        if (
            scope is None
            or scope.group_owner_id != staff.user_id
            or scope.assessment_owner_id != staff.user_id
        ):
            raise attempt_not_found()
        if scope.status == "active":
            raise StaffHTTPError(
                409, "attempt_not_submitted", "Attempt has not been submitted"
            )
        if scope.status in ("graded", "under_review"):
            raise StaffHTTPError(
                409, "already_graded", "Attempt has already been graded"
            )
        items = store.grading_items(conn, staff.tenant_id, attempt_id)
        created = store.materialize_objective(conn, staff.tenant_id, items)
        result = store.recompute_attempt(conn, staff.tenant_id, attempt_id)
        store.insert_audit_event(
            conn,
            staff.tenant_id,
            staff.user_id,
            "attempt.grade",
            "attempt",
            attempt_id,
            "success",
            correlation,
            {
                "status": result.status,
                "objective_revisions": created,
                "earned_points": str(result.earned_points),
                "max_points": str(result.max_points),
            },
        )
    return totals_view(result).model_dump(mode="json")


@router.get("/attempts/{attempt_id}/review")
def review_attempt(
    tenant_id: UUID,
    attempt_id: UUID,
    request: Request,
    context: Annotated[tuple[Staff, str], Depends(permission_context)],
) -> dict[str, Any]:
    staff = scoped_staff(tenant_id, context[0])
    reader(staff)
    with auth_engine(request).connect() as conn:
        scope = store.attempt_scope(conn, staff.tenant_id, attempt_id, lock=False)
        if scope is None:
            raise attempt_not_found()
        owner_access(staff, scope.group_owner_id)
        items = store.review_items(conn, staff.tenant_id, attempt_id)
    return review_view(scope, items).model_dump(mode="json")


@router.post("/answers/{answer_id}/grade")
def grade_answer(
    tenant_id: UUID,
    answer_id: UUID,
    data: ManualGradeInput,
    request: Request,
    context: Annotated[tuple[Staff, str], Depends(permission_context)],
) -> dict[str, Any]:
    staff = teacher_writer(request, context, tenant_id)
    correlation = uuid4()
    with auth_engine(request).begin() as conn:
        answer = store.answer_context(conn, staff.tenant_id, answer_id, lock=True)
        if (
            answer is None
            or answer.group_owner_id != staff.user_id
            or answer.assessment_owner_id != staff.user_id
        ):
            raise answer_not_found()
        if answer.attempt_status == "active":
            raise StaffHTTPError(
                409, "attempt_not_submitted", "Attempt has not been submitted"
            )
        try:
            status, points = domain.manual_revision(
                data.status, data.points, answer.max_points
            )
        except domain.InvalidGrade as error:
            raise StaffHTTPError(422, "invalid_grade", str(error)) from None
        items = store.grading_items(conn, staff.tenant_id, answer.attempt_id)
        store.materialize_objective(
            conn, staff.tenant_id, items, skip_answer_id=answer_id
        )
        revision = store.insert_manual_revision(
            conn,
            staff.tenant_id,
            answer_id,
            staff.user_id,
            points,
            data.rationale,
            status,
        )
        result = store.recompute_attempt(conn, staff.tenant_id, answer.attempt_id)
        store.insert_audit_event(
            conn,
            staff.tenant_id,
            staff.user_id,
            "answer.grade",
            "answer",
            answer_id,
            "success",
            correlation,
            {
                "revision_id": str(revision.id),
                "status": status,
                "source": "manual",
                "attempt_status": result.status,
            },
        )
    return ManualGradeView(
        revision=revision_view(revision),
        attempt=totals_view(result),
    ).model_dump(mode="json")


@router.get("/assignments/{assignment_id}/attempts")
def attempt_panel(
    tenant_id: UUID,
    assignment_id: UUID,
    request: Request,
    context: Annotated[tuple[Staff, str], Depends(permission_context)],
) -> list[dict[str, Any]]:
    staff = scoped_staff(tenant_id, context[0])
    reader(staff)
    with auth_engine(request).connect() as conn:
        assignment = assessments_store.assignment(conn, staff.tenant_id, assignment_id)
        if assignment is None:
            raise assignment_not_found()
        if not SUMMARY_ROLES.intersection(staff.roles):
            if assignment.group_owner_id != staff.user_id:
                raise assignment_not_found()
        rows = store.panel_rows(
            conn, staff.tenant_id, assignment_id, assignment.group_id
        )
    return [panel_view(row).model_dump(mode="json") for row in rows]


@router.get("/groups/{group_id}/grades")
def group_grades(
    tenant_id: UUID,
    group_id: UUID,
    request: Request,
    context: Annotated[tuple[Staff, str], Depends(permission_context)],
) -> Response:
    staff = scoped_staff(tenant_id, context[0])
    reader(staff)
    with auth_engine(request).connect() as conn:
        group = academics_store.group_for_import(conn, staff.tenant_id, group_id)
        if group is None:
            raise group_not_found()
        if not SUMMARY_ROLES.intersection(staff.roles):
            if group.owner_user_id != staff.user_id:
                raise group_not_found()
        assignment_id = store.latest_assignment(conn, staff.tenant_id, group_id)
        rows = store.grade_rows(conn, staff.tenant_id, group_id, assignment_id)
    return Response(
        content=domain.grades_csv(rows),
        media_type="text/csv; charset=utf-8",
        headers={
            "Content-Disposition": f'attachment; filename="grades-{group_id}.csv"'
        },
    )


@router.get("/audit")
def audit_log(
    tenant_id: UUID,
    request: Request,
    context: Annotated[tuple[Staff, str], Depends(permission_context)],
    limit: Annotated[int, Query(ge=1, le=200)] = 100,
) -> list[dict[str, Any]]:
    staff = scoped_staff(tenant_id, context[0])
    if not SUMMARY_ROLES.intersection(staff.roles):
        raise forbidden()
    with auth_engine(request).connect() as conn:
        events = store.audit_events(conn, staff.tenant_id, limit)
    return [
        AuditEventView(
            id=event.id,
            actor_user_id=event.actor_user_id,
            action=event.action,
            target_type=event.target_type,
            target_id=event.target_id,
            result=event.result,
            correlation_id=event.correlation_id,
            metadata=event.metadata,
            created_at=event.created_at,
        ).model_dump(mode="json")
        for event in events
    ]
