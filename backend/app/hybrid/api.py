"""Tenant-scoped print variants, paper sheets and paper entry API."""

from datetime import datetime
from decimal import Decimal
from typing import Annotated, Any
from uuid import UUID

from fastapi import APIRouter, Depends, Header, Request, Response
from pydantic import BaseModel, ConfigDict, Field

from app.assessments import store as assessments_store
from app.attempts import domain as attempts_domain
from app.attempts import store as attempts_store
from app.auth.api import (
    StaffHTTPError,
    StaffRoute,
    auth_engine,
    permission_context,
    require_csrf,
    require_origin,
)
from app.auth.store import Staff
from app.hybrid import domain, store
from app.hybrid import print as print_document

READ_ROLES = frozenset({"admin", "director", "teacher"})
SUMMARY_ROLES = frozenset({"admin", "director"})


class VariantsInput(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)

    labels: Annotated[list[str], Field(min_length=1, max_length=4)]


class SheetInput(BaseModel):
    model_config = ConfigDict(extra="forbid")

    variant_id: UUID
    student_id: UUID | None = None


class GenerateInput(BaseModel):
    model_config = ConfigDict(extra="forbid")

    variant_id: UUID


class AssignInput(BaseModel):
    model_config = ConfigDict(extra="forbid")

    student_id: UUID


class EntryAnswerInput(BaseModel):
    model_config = ConfigDict(extra="forbid")

    item_id: UUID
    response: Any


class EntryInput(BaseModel):
    model_config = ConfigDict(extra="forbid")

    answers: Annotated[list[EntryAnswerInput], Field(max_length=500)]


class VariantView(BaseModel):
    id: UUID
    label: str
    item_count: int
    created_at: datetime


class VariantItemView(BaseModel):
    item_id: UUID
    position: int
    question_version_id: UUID
    type: str
    max_points: Decimal
    option_order: list[str] | None


class VariantDetailView(BaseModel):
    id: UUID
    exam_version_id: UUID
    label: str
    created_at: datetime
    items: list[VariantItemView]


class StudentView(BaseModel):
    id: UUID
    external_id: str
    first_name: str
    last_name: str


class AttemptView(BaseModel):
    id: UUID
    status: str
    earned_points: Decimal | None
    max_points: Decimal | None
    score: Decimal | None


class SheetView(BaseModel):
    id: UUID
    code: str
    variant_id: UUID
    variant_label: str
    student: StudentView | None
    attempt_id: UUID | None
    attempt_status: str | None


class PaperSheetView(BaseModel):
    code: str
    assignment_id: UUID
    assignment_code: str
    exam_version_id: UUID
    variant_id: UUID
    variant_label: str
    student: StudentView | None
    attempt: AttemptView | None


router = APIRouter(
    prefix="/api/v1/tenants/{tenant_id}",
    tags=["hybrid"],
    route_class=StaffRoute,
)


def scoped_staff(tenant_id: UUID, staff: Staff) -> Staff:
    if tenant_id != staff.tenant_id:
        raise StaffHTTPError(404, "tenant_not_found", "Institution not found")
    return staff


def forbidden() -> StaffHTTPError:
    return StaffHTTPError(403, "permission_denied", "Permission denied")


def assignment_not_found() -> StaffHTTPError:
    return StaffHTTPError(404, "assignment_not_found", "Assignment not found")


def variant_not_found() -> StaffHTTPError:
    return StaffHTTPError(404, "variant_not_found", "Variant not found")


def sheet_not_found() -> StaffHTTPError:
    return StaffHTTPError(404, "sheet_not_found", "Paper sheet not found")


def writer(request: Request, context: tuple[Staff, str], tenant_id: UUID) -> Staff:
    staff = scoped_staff(tenant_id, context[0])
    require_origin(request)
    require_csrf(request, context[1])
    if "teacher" not in staff.roles:
        raise forbidden()
    return staff


def reader(staff: Staff) -> None:
    if not READ_ROLES.intersection(staff.roles):
        raise forbidden()


def require_owner(staff: Staff, assignment: assessments_store.Assignment) -> None:
    if assignment is None or assignment.group_owner_id != staff.user_id:
        raise assignment_not_found()


def sheet_reader(staff: Staff, assignment: assessments_store.Assignment) -> None:
    if SUMMARY_ROLES.intersection(staff.roles):
        return
    require_owner(staff, assignment)


def variant_reader(staff: Staff, assignment: assessments_store.Assignment) -> None:
    reader(staff)
    if SUMMARY_ROLES.intersection(staff.roles):
        return
    require_owner(staff, assignment)


def assignment_for(
    conn, tenant_id: UUID, assignment_id: UUID
) -> assessments_store.Assignment:
    assignment = assessments_store.assignment(conn, tenant_id, assignment_id)
    if assignment is None:
        raise assignment_not_found()
    return assignment


def variant_for(
    conn,
    tenant_id: UUID,
    assignment: assessments_store.Assignment,
    variant_id: UUID,
) -> store.Variant:
    row = store.variant(conn, tenant_id, variant_id)
    if row is None or row.exam_version_id != assignment.exam_version_id:
        raise variant_not_found()
    return row


def variant_view(row: store.Variant) -> dict[str, Any]:
    return VariantView(
        id=row.id,
        label=row.label,
        item_count=row.item_count,
        created_at=row.created_at,
    ).model_dump(mode="json")


def variant_detail_view(conn, tenant_id: UUID, row: store.Variant) -> dict[str, Any]:
    return VariantDetailView(
        id=row.id,
        exam_version_id=row.exam_version_id,
        label=row.label,
        created_at=row.created_at,
        items=[
            VariantItemView(
                item_id=item.item_id,
                position=item.position,
                question_version_id=item.question_version_id,
                type=item.type,
                max_points=item.max_points,
                option_order=item.option_order,
            )
            for item in store.variant_items(conn, tenant_id, row.id)
        ],
    ).model_dump(mode="json")


def student_view(student: store.StudentInfo | None) -> StudentView | None:
    if student is None:
        return None
    return StudentView(
        id=student.id,
        external_id=student.external_id,
        first_name=student.first_name,
        last_name=student.last_name,
    )


def attempt_view(attempt: store.AttemptInfo | None) -> AttemptView | None:
    if attempt is None:
        return None
    return AttemptView(
        id=attempt.id,
        status=attempt.status,
        earned_points=attempt.earned_points,
        max_points=attempt.max_points,
        score=attempt.score,
    )


def attempt_status(row: store.PaperSheet) -> str:
    if row.student is None:
        return "unassigned"
    return row.attempt.status if row.attempt else "absent"


def sheet_view(row: store.PaperSheet) -> dict[str, Any]:
    return SheetView(
        id=row.id,
        code=row.code,
        variant_id=row.variant_id,
        variant_label=row.variant_label,
        student=student_view(row.student),
        attempt_id=row.attempt.id if row.attempt else None,
        attempt_status=attempt_status(row),
    ).model_dump(mode="json")


def paper_view(row: store.PaperSheet) -> dict[str, Any]:
    return PaperSheetView(
        code=row.code,
        assignment_id=row.assignment_id,
        assignment_code=row.assignment_code,
        exam_version_id=row.exam_version_id,
        variant_id=row.variant_id,
        variant_label=row.variant_label,
        student=student_view(row.student),
        attempt=attempt_view(row.attempt),
    ).model_dump(mode="json")


@router.post("/assignments/{assignment_id}/variants", status_code=201)
def create_variants(
    tenant_id: UUID,
    assignment_id: UUID,
    data: VariantsInput,
    request: Request,
    context: Annotated[tuple[Staff, str], Depends(permission_context)],
) -> list[dict[str, Any]]:
    staff = writer(request, context, tenant_id)
    try:
        labels = domain.labels(data.labels)
    except domain.InvalidHybrid as error:
        raise StaffHTTPError(422, "invalid_variants", str(error)) from None
    with auth_engine(request).begin() as conn:
        assignment = assignment_for(conn, staff.tenant_id, assignment_id)
        require_owner(staff, assignment)
        sources = store.version_items(conn, staff.tenant_id, assignment.exam_version_id)
        if not sources:
            raise StaffHTTPError(
                422, "invalid_variants", "The exam version has no items"
            )
        created: list[UUID] = []
        for label in labels:
            seed = domain.variant_seed(
                staff.tenant_id, assignment.exam_version_id, label
            )
            variant_id, inserted = store.create_variant(
                conn,
                staff.tenant_id,
                assignment.exam_version_id,
                label,
                seed,
                staff.user_id,
            )
            if inserted:
                try:
                    store.insert_variant_items(
                        conn,
                        staff.tenant_id,
                        variant_id,
                        seed,
                        label,
                        sources,
                    )
                except store.InvalidEntry as error:
                    raise StaffHTTPError(422, "invalid_variants", str(error)) from None
            created.append(variant_id)
        rows = [
            store.variant(conn, staff.tenant_id, variant_id) for variant_id in created
        ]
    return [variant_view(row) for row in rows if row is not None]


@router.get("/assignments/{assignment_id}/variants")
def list_variants(
    tenant_id: UUID,
    assignment_id: UUID,
    request: Request,
    context: Annotated[tuple[Staff, str], Depends(permission_context)],
) -> list[dict[str, Any]]:
    staff = scoped_staff(tenant_id, context[0])
    with auth_engine(request).connect() as conn:
        assignment = assignment_for(conn, staff.tenant_id, assignment_id)
        variant_reader(staff, assignment)
        return [
            variant_view(row)
            for row in store.variants(conn, staff.tenant_id, assignment.exam_version_id)
        ]


@router.get("/assignments/{assignment_id}/variants/{variant_id}")
def read_variant(
    tenant_id: UUID,
    assignment_id: UUID,
    variant_id: UUID,
    request: Request,
    context: Annotated[tuple[Staff, str], Depends(permission_context)],
) -> dict[str, Any]:
    staff = scoped_staff(tenant_id, context[0])
    with auth_engine(request).connect() as conn:
        assignment = assignment_for(conn, staff.tenant_id, assignment_id)
        variant_reader(staff, assignment)
        row = variant_for(conn, staff.tenant_id, assignment, variant_id)
        return variant_detail_view(conn, staff.tenant_id, row)


@router.get("/assignments/{assignment_id}/print/{variant_id}")
def print_variant(
    tenant_id: UUID,
    assignment_id: UUID,
    variant_id: UUID,
    request: Request,
    context: Annotated[tuple[Staff, str], Depends(permission_context)],
) -> Response:
    staff = scoped_staff(tenant_id, context[0])
    with auth_engine(request).connect() as conn:
        assignment = assignment_for(conn, staff.tenant_id, assignment_id)
        variant_reader(staff, assignment)
        row = variant_for(conn, staff.tenant_id, assignment, variant_id)
        items = store.variant_items(conn, staff.tenant_id, row.id)
        sheets = store.sheets_for_assignment(
            conn,
            staff.tenant_id,
            assignment.id,
            variant_id=row.id,
        )
        institution = store.tenant_name(conn, staff.tenant_id)
    document = print_document.render(
        tenant_name=institution,
        assignment_code=assignment.code,
        variant_label=row.label,
        items=items,
        sheets=sheets,
        tenant_id=staff.tenant_id,
        assignment_id=assignment.id,
        exam_version_id=assignment.exam_version_id,
        variant_id=row.id,
    )
    return Response(content=document, media_type="text/html")


@router.post("/assignments/{assignment_id}/sheets", status_code=201)
def create_sheet(
    tenant_id: UUID,
    assignment_id: UUID,
    data: SheetInput,
    request: Request,
    context: Annotated[tuple[Staff, str], Depends(permission_context)],
) -> dict[str, Any]:
    staff = writer(request, context, tenant_id)
    with auth_engine(request).begin() as conn:
        assignment = assignment_for(conn, staff.tenant_id, assignment_id)
        require_owner(staff, assignment)
        variant = variant_for(conn, staff.tenant_id, assignment, data.variant_id)
        if data.student_id is not None:
            enrolled = store.enrollment(
                conn, staff.tenant_id, assignment.group_id, data.student_id
            )
            if enrolled is None:
                raise StaffHTTPError(
                    422,
                    "invalid_sheet",
                    "The student is not enrolled in the assignment group",
                )
        sheet_id = store.create_sheet(
            conn,
            staff.tenant_id,
            assignment.id,
            variant.id,
            data.student_id,
            staff.user_id,
        )
        row = store.sheet(conn, staff.tenant_id, sheet_id)
    if row is None:
        raise sheet_not_found()
    return sheet_view(row)


@router.post("/assignments/{assignment_id}/sheets/generate", status_code=201)
def generate_sheets(
    tenant_id: UUID,
    assignment_id: UUID,
    data: GenerateInput,
    request: Request,
    context: Annotated[tuple[Staff, str], Depends(permission_context)],
) -> list[dict[str, Any]]:
    staff = writer(request, context, tenant_id)
    with auth_engine(request).begin() as conn:
        assignment = assignment_for(conn, staff.tenant_id, assignment_id)
        require_owner(staff, assignment)
        variant = variant_for(conn, staff.tenant_id, assignment, data.variant_id)
        targets = attempts_store.group_enrollments(
            conn, staff.tenant_id, assignment.group_id
        )
        for target in targets:
            store.create_sheet(
                conn,
                staff.tenant_id,
                assignment.id,
                variant.id,
                target.student_id,
                staff.user_id,
            )
        rows = store.sheets_for_assignment(
            conn,
            staff.tenant_id,
            assignment.id,
            variant_id=variant.id,
            enrolled_only=True,
        )
    return [sheet_view(row) for row in rows]


@router.get("/assignments/{assignment_id}/sheets")
def list_sheets(
    tenant_id: UUID,
    assignment_id: UUID,
    request: Request,
    context: Annotated[tuple[Staff, str], Depends(permission_context)],
) -> list[dict[str, Any]]:
    staff = scoped_staff(tenant_id, context[0])
    reader(staff)
    with auth_engine(request).connect() as conn:
        assignment = assignment_for(conn, staff.tenant_id, assignment_id)
        sheet_reader(staff, assignment)
        return [
            sheet_view(row)
            for row in store.sheets_for_assignment(conn, staff.tenant_id, assignment.id)
        ]


@router.get("/paper/sheets/{code}")
def read_paper_sheet(
    tenant_id: UUID,
    code: str,
    request: Request,
    context: Annotated[tuple[Staff, str], Depends(permission_context)],
) -> dict[str, Any]:
    staff = scoped_staff(tenant_id, context[0])
    reader(staff)
    with auth_engine(request).connect() as conn:
        row = store.sheet_by_code(conn, staff.tenant_id, code)
        if row is None:
            raise sheet_not_found()
        if not SUMMARY_ROLES.intersection(staff.roles):
            assignment = assignment_for(conn, staff.tenant_id, row.assignment_id)
            require_owner(staff, assignment)
        return paper_view(row)


@router.post("/paper/sheets/{code}/entries")
def create_paper_entry(
    tenant_id: UUID,
    code: str,
    data: EntryInput,
    request: Request,
    context: Annotated[tuple[Staff, str], Depends(permission_context)],
    idempotency_header: Annotated[str | None, Header(alias="Idempotency-Key")] = None,
) -> dict[str, Any]:
    staff = writer(request, context, tenant_id)
    try:
        key = attempts_domain.idempotency_key(idempotency_header)
    except attempts_domain.InvalidAttempt as error:
        raise StaffHTTPError(422, "invalid_idempotency_key", str(error)) from None
    for answer in data.answers:
        try:
            attempts_domain.answer_response(answer.response)
        except attempts_domain.InvalidAttempt as error:
            raise StaffHTTPError(422, "invalid_entry", str(error)) from None
    answers = [answer.model_dump() for answer in data.answers]
    with auth_engine(request).begin() as conn:
        row = store.sheet_by_code(conn, staff.tenant_id, code, lock=True)
        if row is None:
            raise sheet_not_found()
        assignment = assignment_for(conn, staff.tenant_id, row.assignment_id)
        require_owner(staff, assignment)
        try:
            return store.record_entry(
                conn,
                staff.tenant_id,
                row,
                key=key,
                request_hash=domain.request_hash(row.id, code, answers),
                answers=answers,
                entered_by=staff.user_id,
            )
        except store.EntryConflict:
            raise StaffHTTPError(
                409,
                "entry_conflict",
                "Paper entry conflicts with a prior request",
            ) from None
        except store.InvalidEntry as error:
            raise StaffHTTPError(422, "invalid_entry", str(error)) from None


@router.post("/paper/sheets/{sheet_id}/assign")
def assign_paper_sheet(
    tenant_id: UUID,
    sheet_id: UUID,
    data: AssignInput,
    request: Request,
    context: Annotated[tuple[Staff, str], Depends(permission_context)],
) -> dict[str, Any]:
    staff = writer(request, context, tenant_id)
    with auth_engine(request).begin() as conn:
        current = store.sheet(conn, staff.tenant_id, sheet_id, lock=True)
        if current is None:
            raise sheet_not_found()
        assignment = assignment_for(conn, staff.tenant_id, current.assignment_id)
        require_owner(staff, assignment)
        enrolled = store.enrollment(
            conn, staff.tenant_id, assignment.group_id, data.student_id
        )
        if enrolled is None:
            raise StaffHTTPError(
                422,
                "invalid_sheet",
                "The student is not enrolled in the assignment group",
            )
        try:
            store.assign_sheet(
                conn,
                staff.tenant_id,
                current,
                data.student_id,
                staff.user_id,
            )
        except store.SheetAlreadyEntered:
            raise StaffHTTPError(
                409,
                "sheet_already_entered",
                "The sheet already has a paper entry",
            ) from None
        except store.StudentSheetConflict:
            raise StaffHTTPError(
                409,
                "sheet_conflict",
                "The student already has a sheet for this variant",
            ) from None
        row = store.sheet(conn, staff.tenant_id, sheet_id)
    if row is None:
        raise sheet_not_found()
    return paper_view(row)
