"""Tenant-scoped assignment analytics with guarded indicators."""

from datetime import datetime, timezone
from typing import Annotated, Any
from uuid import UUID, uuid4

from fastapi import APIRouter, Depends, Query, Request
from pydantic import BaseModel, ConfigDict, Field

from app.analytics import domain, store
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
from app.grading import store as grading_store

ANALYTICS_ROLES = frozenset({"admin", "director", "supervisor", "teacher"})
SUMMARY_ROLES = frozenset({"admin", "director", "supervisor"})

router = APIRouter(
    prefix="/api/v1/tenants/{tenant_id}",
    tags=["analytics"],
    route_class=StaffRoute,
)


def scoped_staff(tenant_id: UUID, staff: Staff) -> Staff:
    if tenant_id != staff.tenant_id:
        raise StaffHTTPError(404, "tenant_not_found", "Institution not found")
    return staff


def forbidden() -> StaffHTTPError:
    return StaffHTTPError(403, "permission_denied", "Permission denied")


def invalid_policy(message: str) -> StaffHTTPError:
    return StaffHTTPError(422, "invalid_policy", message)


def assignment_view(context: store.AssignmentContext) -> dict[str, Any]:
    return {
        "id": str(context.id),
        "group_id": str(context.group_id),
        "exam_version_id": str(context.exam_version_id),
        "version": context.version,
        "code": context.code,
        "starts_at": context.starts_at.isoformat(),
        "ends_at": context.ends_at.isoformat(),
    }


@router.get("/assignments/{assignment_id}/analytics")
def assignment_analytics(
    tenant_id: UUID,
    assignment_id: UUID,
    request: Request,
    context: Annotated[tuple[Staff, str], Depends(permission_context)],
    policy: Annotated[str, Query(pattern="^(last|best|selected)$")] = "last",
    attempt_id: UUID | None = None,
) -> dict[str, Any]:
    staff = scoped_staff(tenant_id, context[0])
    if not ANALYTICS_ROLES.intersection(staff.roles):
        raise forbidden()
    if policy == "selected" and attempt_id is None:
        raise invalid_policy("A selected attempt id is required")
    if policy != "selected" and attempt_id is not None:
        raise invalid_policy("An attempt id is only accepted with the selected policy")
    with auth_engine(request).connect() as conn:
        assignment = store.assignment_context(conn, staff.tenant_id, assignment_id)
        if assignment is None:
            raise StaffHTTPError(404, "assignment_not_found", "Assignment not found")
        if not SUMMARY_ROLES.intersection(staff.roles):
            if assignment.group_owner_id != staff.user_id:
                raise StaffHTTPError(
                    404, "assignment_not_found", "Assignment not found"
                )
        items = store.exam_items(conn, staff.tenant_id, assignment.exam_version_id)
        if policy == "selected":
            record = store.selected_attempt(
                conn, staff.tenant_id, assignment_id, attempt_id
            )
            if record is None:
                raise StaffHTTPError(404, "attempt_not_found", "Attempt not found")
            if store.attempt_status(
                conn, staff.tenant_id, assignment_id, attempt_id
            ) != "graded" or not store.version_matches(record, items):
                raise StaffHTTPError(
                    422,
                    "invalid_attempt",
                    "The attempt is not a graded attempt of the current version",
                )
            attempts = [record]
            eligible = 1
            missing = 0
        else:
            records = store.graded_attempts(conn, staff.tenant_id, assignment_id)
            matching = [
                record for record in records if store.version_matches(record, items)
            ]
            attempts = domain.official_attempts(matching, policy)
            eligible = len(attempts)
            missing = max(
                0,
                store.enrolled_count(conn, staff.tenant_id, assignment.group_id)
                - eligible,
            )
        specs = [store.spec(item) for item in items]
        answered = sum(
            1
            for attempt in attempts
            if any(result.answered for result in attempt.results.values())
        )
        item_views = [domain.item_statistics(specs, spec, attempts) for spec in specs]
        for view in item_views:
            view["item_id"] = str(view["item_id"])
    return {
        "assignment": assignment_view(assignment),
        "policy": policy,
        "n": {"eligible": eligible, "answered": answered, "missing": missing},
        "items": item_views,
        "reliability": domain.reliability(specs, attempts),
        "generated_at": datetime.now(timezone.utc).isoformat(),
    }


class ReviewDraftInput(BaseModel):
    model_config = ConfigDict(extra="forbid")

    item_ids: Annotated[list[UUID], Field(min_length=1, max_length=500)]


@router.post("/assignments/{assignment_id}/review-draft", status_code=201)
def create_review_draft(
    tenant_id: UUID,
    assignment_id: UUID,
    data: ReviewDraftInput,
    request: Request,
    context: Annotated[tuple[Staff, str], Depends(permission_context)],
) -> dict[str, Any]:
    staff = scoped_staff(tenant_id, context[0])
    require_origin(request)
    require_csrf(request, context[1])
    if "teacher" not in staff.roles:
        raise forbidden()
    with auth_engine(request).begin() as conn:
        if not store.lock_assignment(conn, staff.tenant_id, assignment_id):
            raise StaffHTTPError(404, "assignment_not_found", "Assignment not found")
        source = store.review_source(conn, staff.tenant_id, assignment_id)
        if source is None or source.group_owner_id != staff.user_id:
            raise StaffHTTPError(404, "assignment_not_found", "Assignment not found")
        items = store.exam_items(conn, staff.tenant_id, source.exam_version_id)
        catalog = {item.id: item for item in items}
        if len(set(data.item_ids)) != len(data.item_ids):
            raise StaffHTTPError(
                422, "invalid_items", "Each item id must be selected once"
            )
        chosen = []
        for item_id in data.item_ids:
            item = catalog.get(item_id)
            if item is None:
                raise StaffHTTPError(
                    422, "invalid_items", "The item is not part of the exam version"
                )
            chosen.append(item)
        chosen.sort(key=lambda item: item.position)
        identifiers = [item.id for item in chosen]
        selection_hash = domain.selection_hash(identifiers)
        existing = store.existing_review_draft(
            conn, staff.tenant_id, assignment_id, selection_hash
        )
        if existing is not None:
            referenced = store.review_draft_item_ids(
                conn,
                staff.tenant_id,
                existing.assessment_id,
                source.exam_version_id,
            )
            return {
                "draft_id": str(existing.assessment_id),
                "review_draft_id": str(existing.review_draft_id),
                "item_count": existing.item_count,
                "item_ids": [str(item_id) for item_id in referenced],
            }
        draft = assessments_store.create_assessment(
            conn,
            staff.tenant_id,
            source.subject_id,
            staff.user_id,
            f"Repaso: {source.assessment_name}"[:200],
        )
        created = assessments_store.append_version(
            conn,
            staff.tenant_id,
            draft.id,
            {},
            {"show_score": True},
            [
                {
                    "question_version_id": item.question_version_id,
                    "position": position,
                    "max_points": item.max_points,
                }
                for position, item in enumerate(chosen)
            ],
        )
        if created is None:
            raise StaffHTTPError(404, "assessment_not_found", "Assessment not found")
        review_draft_id = store.insert_review_draft(
            conn,
            staff.tenant_id,
            assignment_id,
            draft.id,
            staff.user_id,
            len(chosen),
            selection_hash,
        )
        grading_store.insert_audit_event(
            conn,
            staff.tenant_id,
            staff.user_id,
            "review_draft.create",
            "review_draft",
            review_draft_id,
            "success",
            uuid4(),
            {"assessment_id": str(draft.id), "item_count": len(chosen)},
        )
        return {
            "draft_id": str(draft.id),
            "review_draft_id": str(review_draft_id),
            "item_count": len(chosen),
            "item_ids": [str(item_id) for item_id in identifiers],
        }
