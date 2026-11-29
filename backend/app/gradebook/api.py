"""Tenant-scoped gradebook policies, entries, totals and CSV export."""

from decimal import Decimal
from typing import Annotated, Any
from uuid import UUID, uuid4

from fastapi import APIRouter, Depends, Query, Request, Response
from pydantic import BaseModel, ConfigDict, field_validator

from app.auth.api import (
    StaffHTTPError,
    StaffRoute,
    auth_engine,
    permission_context,
    require_csrf,
    require_origin,
)
from app.auth.store import Staff
from app.gradebook import domain, store
from app.grading import store as grading_store

POLICY_ADMIN = frozenset({"admin"})
GRADEBOOK_READ = frozenset({"admin", "director", "supervisor", "teacher"})
SUMMARY_ROLES = frozenset({"admin", "director", "supervisor"})


class WeightInput(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)

    category: str
    weight: Decimal


class PolicyInput(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)

    period_label: str
    weights: list[WeightInput]
    absent_as_zero: bool = False
    recovery_precedence: str = "original"


class PolicyPatch(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)

    period_label: str | None = None
    weights: list[WeightInput] | None = None
    absent_as_zero: bool | None = None
    recovery_precedence: str | None = None


class EntryInput(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)

    policy_id: UUID | None = None
    student_id: UUID
    period_label: str
    category: str
    source: str
    assignment_id: UUID | None = None
    attempt_id: UUID | None = None
    label: str
    points: Decimal | None = None
    max_points: Decimal
    status: str
    supersedes_id: UUID | None = None

    @field_validator("points", "max_points", mode="before")
    @classmethod
    def reject_boolean_points(cls, value: Any) -> Any:
        if isinstance(value, bool):
            raise ValueError("invalid points")
        return value


router = APIRouter(
    prefix="/api/v1/tenants/{tenant_id}",
    tags=["gradebook"],
    route_class=StaffRoute,
)


def scoped_staff(tenant_id: UUID, staff: Staff) -> Staff:
    if tenant_id != staff.tenant_id:
        raise StaffHTTPError(404, "tenant_not_found", "Institution not found")
    return staff


def forbidden() -> StaffHTTPError:
    return StaffHTTPError(403, "permission_denied", "Permission denied")


def policy_not_found() -> StaffHTTPError:
    return StaffHTTPError(404, "policy_not_found", "Grading policy not found")


def group_not_found() -> StaffHTTPError:
    return StaffHTTPError(404, "group_not_found", "Group not found")


def invalid_policy(message: str) -> StaffHTTPError:
    return StaffHTTPError(422, "invalid_policy", message)


def invalid_entry(message: str) -> StaffHTTPError:
    return StaffHTTPError(422, "invalid_entry", message)


def policy_published() -> StaffHTTPError:
    return StaffHTTPError(
        409, "policy_published", "The grading policy is published and immutable"
    )


def require_origin_csrf(request: Request, context: tuple[Staff, str]) -> Staff:
    require_origin(request)
    require_csrf(request, context[1])
    return context[0]


def admin_writer(
    request: Request, context: tuple[Staff, str], tenant_id: UUID
) -> Staff:
    staff = scoped_staff(tenant_id, context[0])
    require_origin_csrf(request, context)
    if not POLICY_ADMIN.intersection(staff.roles):
        raise forbidden()
    return staff


def entry_writer(
    request: Request, context: tuple[Staff, str], tenant_id: UUID
) -> Staff:
    staff = scoped_staff(tenant_id, context[0])
    require_origin_csrf(request, context)
    if not {"admin", "teacher"}.intersection(staff.roles):
        raise forbidden()
    return staff


def reader(staff: Staff) -> None:
    if not GRADEBOOK_READ.intersection(staff.roles):
        raise forbidden()


def policy_view(row: store.Policy) -> dict[str, Any]:
    return {
        "id": str(row.id),
        "period_label": row.period_label,
        "version": row.version,
        "status": row.status,
        "weights": row.weights,
        "absent_as_zero": row.absent_as_zero,
        "recovery_precedence": row.recovery_precedence,
        "created_by": str(row.created_by),
        "created_at": row.created_at.isoformat(),
        "published_at": (
            row.published_at.isoformat() if row.published_at is not None else None
        ),
    }


def entry_view(row: store.Entry) -> dict[str, Any]:
    return {
        "id": str(row.id),
        "policy_id": str(row.policy_id) if row.policy_id is not None else None,
        "student_id": str(row.student_id),
        "period_label": row.period_label,
        "category": row.category,
        "source": row.source,
        "assignment_id": (
            str(row.assignment_id) if row.assignment_id is not None else None
        ),
        "attempt_id": str(row.attempt_id) if row.attempt_id is not None else None,
        "label": row.label,
        "points": domain.points_text(row.points),
        "max_points": domain.points_text(row.max_points),
        "status": row.status,
        "supersedes_id": (
            str(row.supersedes_id) if row.supersedes_id is not None else None
        ),
        "created_at": row.created_at.isoformat(),
    }


def _normalize_weights(raw: list[WeightInput] | list[dict[str, Any]]):
    values = [
        entry.model_dump() if isinstance(entry, WeightInput) else entry for entry in raw
    ]
    return domain.weights(values)


def _totals(
    entries: list[store.Entry], policy: store.Policy | None
) -> list[dict[str, Any]]:
    order: list[UUID] = []
    grouped: dict[UUID, list[store.Entry]] = {}
    for entry in entries:
        if entry.student_id not in grouped:
            order.append(entry.student_id)
            grouped[entry.student_id] = []
        grouped[entry.student_id].append(entry)
    results: list[dict[str, Any]] = []
    for student_id in order:
        rows = grouped[student_id]
        active = (
            domain.active_entries(rows, policy.recovery_precedence)
            if policy is not None
            else rows
        )
        weighted = (
            domain.weighted_total(
                rows,
                policy.weights,
                policy.absent_as_zero,
                policy.recovery_precedence,
            )
            if policy is not None
            else None
        )
        final = (
            domain.final_grade(weighted, active, policy.absent_as_zero)
            if policy is not None
            else None
        )
        first = rows[0]
        results.append(
            {
                "student_id": str(student_id),
                "external_id": first.external_id,
                "first_name": first.first_name,
                "last_name": first.last_name,
                "weighted": domain.points_text(weighted),
                "final": domain.points_text(final),
                "pending": [row.label for row in active if row.status == "pending"],
                "absent": [row.label for row in active if row.status == "absent"],
                "confirmed": sum(1 for row in active if row.status == "confirmed"),
            }
        )
    return results


def _audit(
    conn,
    tenant_id: UUID,
    actor_id: UUID,
    action: str,
    target_type: str,
    target_id: UUID,
    metadata: dict[str, Any],
) -> None:
    grading_store.insert_audit_event(
        conn,
        tenant_id,
        actor_id,
        action,
        target_type,
        target_id,
        "success",
        uuid4(),
        metadata,
    )


@router.post("/gradebook/policies", status_code=201)
def create_policy(
    tenant_id: UUID,
    data: PolicyInput,
    request: Request,
    context: Annotated[tuple[Staff, str], Depends(permission_context)],
) -> dict[str, Any]:
    staff = admin_writer(request, context, tenant_id)
    try:
        period = domain.period_label(data.period_label)
        weights = _normalize_weights(data.weights)
        precedence = domain.precedence(data.recovery_precedence)
    except domain.InvalidPolicy as error:
        raise invalid_policy(str(error)) from None
    with auth_engine(request).begin() as conn:
        row = store.create_policy(
            conn,
            staff.tenant_id,
            period,
            weights,
            data.absent_as_zero,
            precedence,
            staff.user_id,
        )
        _audit(
            conn,
            staff.tenant_id,
            staff.user_id,
            "gradebook.policy.create",
            "grading_policy",
            row.id,
            {"period_label": row.period_label, "version": row.version},
        )
    return policy_view(row)


@router.get("/gradebook/policies")
def list_policies(
    tenant_id: UUID,
    request: Request,
    context: Annotated[tuple[Staff, str], Depends(permission_context)],
    period: Annotated[str | None, Query(max_length=64)] = None,
) -> list[dict[str, Any]]:
    staff = scoped_staff(tenant_id, context[0])
    with auth_engine(request).connect() as conn:
        rows = store.policies(conn, staff.tenant_id, period)
    return [policy_view(row) for row in rows]


@router.patch("/gradebook/policies/{policy_id}")
def patch_policy(
    tenant_id: UUID,
    policy_id: UUID,
    data: PolicyPatch,
    request: Request,
    context: Annotated[tuple[Staff, str], Depends(permission_context)],
) -> dict[str, Any]:
    staff = admin_writer(request, context, tenant_id)
    with auth_engine(request).begin() as conn:
        current = store.policy(conn, staff.tenant_id, policy_id)
        if current is None:
            raise policy_not_found()
        if current.status == "published":
            raise policy_published()
        try:
            period = domain.period_label(
                data.period_label
                if data.period_label is not None
                else current.period_label
            )
            weights = _normalize_weights(
                data.weights if data.weights is not None else current.weights
            )
            precedence = domain.precedence(
                data.recovery_precedence
                if data.recovery_precedence is not None
                else current.recovery_precedence
            )
        except domain.InvalidPolicy as error:
            raise invalid_policy(str(error)) from None
        absent = (
            data.absent_as_zero
            if data.absent_as_zero is not None
            else current.absent_as_zero
        )
        row = store.update_policy(
            conn,
            staff.tenant_id,
            policy_id,
            period=period,
            weights=weights,
            absent_as_zero=absent,
            recovery_precedence=precedence,
        )
        if row is None:
            raise policy_published()
        _audit(
            conn,
            staff.tenant_id,
            staff.user_id,
            "gradebook.policy.update",
            "grading_policy",
            row.id,
            {"period_label": row.period_label, "version": row.version},
        )
    return policy_view(row)


@router.post("/gradebook/policies/{policy_id}/publish")
def publish_policy(
    tenant_id: UUID,
    policy_id: UUID,
    request: Request,
    context: Annotated[tuple[Staff, str], Depends(permission_context)],
) -> dict[str, Any]:
    staff = admin_writer(request, context, tenant_id)
    with auth_engine(request).begin() as conn:
        row, reason = store.publish_policy(conn, staff.tenant_id, policy_id)
        if reason == "not_found":
            raise policy_not_found()
        if reason is not None:
            raise policy_published()
        _audit(
            conn,
            staff.tenant_id,
            staff.user_id,
            "gradebook.policy.publish",
            "grading_policy",
            row.id,
            {"period_label": row.period_label, "version": row.version},
        )
    return policy_view(row)


@router.post("/gradebook/entries", status_code=201)
def create_entry(
    tenant_id: UUID,
    data: EntryInput,
    request: Request,
    context: Annotated[tuple[Staff, str], Depends(permission_context)],
) -> dict[str, Any]:
    staff = entry_writer(request, context, tenant_id)
    try:
        period = domain.period_label(data.period_label)
        category = domain.category(data.category)
        points, max_points, status, source, label = domain.entry_fields(
            data.model_dump()
        )
    except domain.InvalidPolicy as error:
        raise invalid_entry(str(error)) from None
    except domain.InvalidEntry as error:
        raise invalid_entry(str(error)) from None
    with auth_engine(request).begin() as conn:
        if not store.student_exists(conn, staff.tenant_id, data.student_id):
            raise invalid_entry("The student is not part of this institution")
        if "admin" not in staff.roles:
            if data.assignment_id is not None:
                owner = store.assignment_owner(
                    conn, staff.tenant_id, data.assignment_id
                )
                if owner is None or owner != staff.user_id:
                    raise StaffHTTPError(
                        404, "assignment_not_found", "Assignment not found"
                    )
            elif not store.student_in_owned_group(
                conn, staff.tenant_id, data.student_id, staff.user_id
            ):
                raise StaffHTTPError(404, "student_not_found", "Student not found")
        if data.policy_id is not None:
            policy = store.policy(conn, staff.tenant_id, data.policy_id)
            if policy is None:
                raise invalid_entry("The grading policy is not part of this tenant")
            if policy.period_label != period:
                raise invalid_entry("The entry period does not match the policy")
            if category not in {row["category"] for row in policy.weights}:
                raise invalid_entry("The category is not part of the policy")
        if data.assignment_id is not None and not store.assignment_exists(
            conn, staff.tenant_id, data.assignment_id
        ):
            raise invalid_entry("The assignment is not part of this tenant")
        if data.attempt_id is not None and not store.attempt_exists(
            conn, staff.tenant_id, data.attempt_id
        ):
            raise invalid_entry("The attempt is not part of this tenant")
        if data.supersedes_id is not None:
            original = store.entry(conn, staff.tenant_id, data.supersedes_id)
            if original is None:
                raise invalid_entry("The superseded entry does not exist")
            if (
                original.student_id != data.student_id
                or original.period_label != period
            ):
                raise invalid_entry(
                    "A recovery entry must supersede an entry of the same student"
                )
        row = store.create_entry(
            conn,
            staff.tenant_id,
            policy_id=data.policy_id,
            student_id=data.student_id,
            period_label=period,
            category=category,
            source=source,
            assignment_id=data.assignment_id,
            attempt_id=data.attempt_id,
            label=label,
            points=points,
            max_points=max_points,
            status=status,
            supersedes_id=data.supersedes_id,
            created_by=staff.user_id,
        )
        _audit(
            conn,
            staff.tenant_id,
            staff.user_id,
            "gradebook.entry.create",
            "gradebook_entry",
            row.id,
            {
                "period_label": row.period_label,
                "category": row.category,
                "status": row.status,
                "source": row.source,
                "points": domain.points_text(row.points),
                "max_points": domain.points_text(row.max_points),
                "superseded": row.supersedes_id is not None,
            },
        )
    return entry_view(row)


def _scope(
    staff: Staff,
    group_id: UUID | None,
    conn,
) -> UUID | None:
    """Return the owner filter for teacher scopes, validating the group."""
    owner_filter = None if SUMMARY_ROLES.intersection(staff.roles) else staff.user_id
    if group_id is not None:
        owner = store.group_owner(conn, staff.tenant_id, group_id)
        if owner is None:
            raise group_not_found()
        if owner_filter is not None and owner != owner_filter:
            raise group_not_found()
    return owner_filter


@router.get("/gradebook")
def gradebook(
    tenant_id: UUID,
    request: Request,
    context: Annotated[tuple[Staff, str], Depends(permission_context)],
    period: Annotated[str, Query(min_length=1, max_length=64)],
    student: UUID | None = None,
    group: UUID | None = None,
) -> dict[str, Any]:
    staff = scoped_staff(tenant_id, context[0])
    reader(staff)
    with auth_engine(request).connect() as conn:
        owner_filter = _scope(staff, group, conn)
        policy = store.published_policy(conn, staff.tenant_id, period)
        rows = store.entries(
            conn,
            staff.tenant_id,
            period=period,
            student_id=student,
            group_id=group,
            owner_user_id=owner_filter,
        )
    return {
        "period": period,
        "policy": policy_view(policy) if policy is not None else None,
        "entries": [entry_view(row) for row in rows],
        "totals": _totals(rows, policy),
    }


@router.get("/gradebook/export")
def export_gradebook(
    tenant_id: UUID,
    request: Request,
    context: Annotated[tuple[Staff, str], Depends(permission_context)],
    period: Annotated[str, Query(min_length=1, max_length=64)],
    group: UUID | None = None,
) -> Response:
    staff = scoped_staff(tenant_id, context[0])
    reader(staff)
    with auth_engine(request).connect() as conn:
        owner_filter = _scope(staff, group, conn)
        policy = store.published_policy(conn, staff.tenant_id, period)
        rows = store.entries(
            conn,
            staff.tenant_id,
            period=period,
            group_id=group,
            owner_user_id=owner_filter,
        )
    weighted: dict[UUID, str | None] = {}
    grouped: dict[UUID, list[store.Entry]] = {}
    for row in rows:
        grouped.setdefault(row.student_id, []).append(row)
    if policy is not None:
        for student_id, student_rows in grouped.items():
            total = domain.weighted_total(
                student_rows,
                policy.weights,
                policy.absent_as_zero,
                policy.recovery_precedence,
            )
            weighted[student_id] = domain.points_text(total)
    csv_rows = [
        {
            "external_id": row.external_id,
            "first_name": row.first_name,
            "last_name": row.last_name,
            "period_label": row.period_label,
            "category": row.category,
            "label": row.label,
            "points": row.points,
            "max_points": row.max_points,
            "status": row.status,
            "weighted": weighted.get(row.student_id),
        }
        for row in rows
    ]
    return Response(
        content=domain.gradebook_csv(csv_rows),
        media_type="text/csv; charset=utf-8",
        headers={
            "Content-Disposition": (f'attachment; filename="gradebook-{period}.csv"')
        },
    )
