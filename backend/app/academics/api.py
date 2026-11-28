from typing import Annotated, Literal
from uuid import UUID

from fastapi import APIRouter, Depends, Query, Request
from pydantic import BaseModel, ConfigDict, Field
from sqlalchemy.exc import IntegrityError

from app.academics import domain, roster, store
from app.auth.api import (
    StaffHTTPError,
    StaffRoute,
    auth_engine,
    permission_context,
    require_csrf,
    require_origin,
)
from app.auth.store import Staff


class SubjectInput(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)

    code: Annotated[str, Field(min_length=1, max_length=32, pattern=r"^[A-Z0-9-]+$")]
    name: Annotated[str, Field(min_length=1, max_length=160)]


class SubjectView(BaseModel):
    id: UUID
    code: str
    name: str


class GroupInput(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)

    subject_id: UUID
    school_year: Annotated[int, Field(ge=1, le=9999)]
    grade: Annotated[str, Field(min_length=1, max_length=32)]
    section: Annotated[str, Field(min_length=1, max_length=32)]


class GroupView(BaseModel):
    id: UUID
    subject_id: UUID
    school_year: int
    grade: str
    section: str


class AccommodationInput(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)

    extra_time_percent: Annotated[int, Field(ge=0, le=100)] = 0
    read_aloud: bool = False


class AccommodationView(BaseModel):
    model_config = ConfigDict(extra="ignore")

    extra_time_percent: int = 0
    read_aloud: bool = False


class EnrollmentView(BaseModel):
    student_id: UUID
    external_id: str
    first_name: str
    last_name: str
    accommodation: AccommodationView


class ImportRowView(BaseModel):
    line: int
    nie: str
    first_name: str
    last_name: str
    status: Literal["new", "existing", "already_enrolled", "enrolled", "invalid"]
    errors: tuple[str, ...]


class ImportSummary(BaseModel):
    rows: int
    valid: int
    errors: int
    new_students: int
    enrolled: int
    already_enrolled: int


class ImportResult(BaseModel):
    mode: Literal["preview", "confirm"]
    rows: list[ImportRowView]
    summary: ImportSummary


router = APIRouter(
    prefix="/api/v1/tenants/{tenant_id}",
    tags=["academic setup"],
    route_class=StaffRoute,
)


def scoped_staff(tenant_id: UUID, staff: Staff) -> Staff:
    if tenant_id != staff.tenant_id:
        raise StaffHTTPError(404, "tenant_not_found", "Institution not found")
    return staff


def forbidden() -> StaffHTTPError:
    return StaffHTTPError(403, "permission_denied", "Permission denied")


@router.get("/subjects")
def list_subjects(
    tenant_id: UUID,
    request: Request,
    context: Annotated[tuple[Staff, str], Depends(permission_context)],
) -> list[SubjectView]:
    staff = scoped_staff(tenant_id, context[0])
    with auth_engine(request).connect() as conn:
        return [
            SubjectView(id=subject.id, code=subject.code, name=subject.name)
            for subject in store.subjects(conn, staff.tenant_id)
        ]


@router.post("/subjects", status_code=201)
def create_subject(
    tenant_id: UUID,
    data: SubjectInput,
    request: Request,
    context: Annotated[tuple[Staff, str], Depends(permission_context)],
) -> SubjectView:
    staff = scoped_staff(tenant_id, context[0])
    require_origin(request)
    require_csrf(request, context[1])
    if not domain.can_manage_subjects(staff.roles):
        raise forbidden()
    try:
        with auth_engine(request).begin() as conn:
            subject = store.create_subject(conn, staff.tenant_id, data.code, data.name)
    except IntegrityError as error:
        if getattr(error.orig, "sqlstate", None) == "23505":
            raise StaffHTTPError(
                409, "subject_exists", "Subject code already exists"
            ) from None
        raise
    return SubjectView(id=subject.id, code=subject.code, name=subject.name)


@router.get("/groups")
def list_groups(
    tenant_id: UUID,
    request: Request,
    context: Annotated[tuple[Staff, str], Depends(permission_context)],
) -> list[GroupView]:
    staff = scoped_staff(tenant_id, context[0])
    if not (domain.can_read_all_groups(staff.roles) or "teacher" in staff.roles):
        raise forbidden()
    owner = None if domain.can_read_all_groups(staff.roles) else staff.user_id
    with auth_engine(request).connect() as conn:
        return [
            GroupView(
                id=group.id,
                subject_id=group.subject_id,
                school_year=group.school_year,
                grade=group.grade,
                section=group.section,
            )
            for group in store.groups(conn, staff.tenant_id, owner)
        ]


@router.post("/groups", status_code=201)
def create_group(
    tenant_id: UUID,
    data: GroupInput,
    request: Request,
    context: Annotated[tuple[Staff, str], Depends(permission_context)],
) -> GroupView:
    staff = scoped_staff(tenant_id, context[0])
    require_origin(request)
    require_csrf(request, context[1])
    if not domain.can_manage_groups(staff.roles):
        raise forbidden()
    try:
        with auth_engine(request).begin() as conn:
            if not store.subject_in_tenant(conn, staff.tenant_id, data.subject_id):
                raise StaffHTTPError(404, "subject_not_found", "Subject not found")
            group = store.create_group(
                conn,
                staff.tenant_id,
                data.subject_id,
                staff.user_id,
                data.school_year,
                data.grade,
                data.section,
            )
    except IntegrityError as error:
        if getattr(error.orig, "sqlstate", None) == "23503":
            raise StaffHTTPError(
                404, "subject_not_found", "Subject not found"
            ) from None
        raise
    return GroupView(
        id=group.id,
        subject_id=group.subject_id,
        school_year=group.school_year,
        grade=group.grade,
        section=group.section,
    )


def _group_for_staff(conn, staff: Staff, group_id: UUID):
    group = store.group_for_import(conn, staff.tenant_id, group_id)
    if group is None:
        raise StaffHTTPError(404, "group_not_found", "Group not found")
    if "admin" not in staff.roles and group.owner_user_id != staff.user_id:
        raise forbidden()
    return group


def _annotate(conn, tenant_id: UUID, group_id: UUID, rows):
    existing = store.students_by_external_id(
        conn, tenant_id, [row.nie for row in rows if not row.errors]
    )
    enrolled = store.enrolled_student_ids(conn, tenant_id, group_id)
    for row in rows:
        if row.errors:
            row.status = "invalid"
        elif row.nie in existing:
            row.status = (
                "already_enrolled" if existing[row.nie] in enrolled else "existing"
            )
        else:
            row.status = "new"
    return existing, enrolled


def _rows_view(rows) -> list[ImportRowView]:
    return [
        ImportRowView(
            line=row.line,
            nie=row.nie,
            first_name=row.first_name,
            last_name=row.last_name,
            status=row.status,
            errors=tuple(row.errors),
        )
        for row in rows
    ]


@router.post("/groups/{group_id}/imports")
async def import_roster(
    tenant_id: UUID,
    group_id: UUID,
    request: Request,
    context: Annotated[tuple[Staff, str], Depends(permission_context)],
    mode: Literal["preview", "confirm"] = Query(),
) -> ImportResult:
    staff = scoped_staff(tenant_id, context[0])
    require_origin(request)
    require_csrf(request, context[1])
    if not domain.can_manage_groups(staff.roles):
        raise forbidden()
    content_type = request.headers.get("content-type", "").split(";")[0].strip().lower()
    if content_type != "text/csv":
        raise StaffHTTPError(400, "invalid_import", "Content-Type text/csv required")
    try:
        rows = roster.parse(await request.body())
    except roster.RosterError as error:
        raise StaffHTTPError(422, "invalid_import", str(error)) from None

    if mode == "preview":
        with auth_engine(request).connect() as conn:
            _group_for_staff(conn, staff, group_id)
            _annotate(conn, staff.tenant_id, group_id, rows)
        valid = sum(not row.errors for row in rows)
        return ImportResult(
            mode=mode,
            rows=_rows_view(rows),
            summary=ImportSummary(
                rows=len(rows),
                valid=valid,
                errors=len(rows) - valid,
                new_students=sum(row.status == "new" for row in rows),
                enrolled=0,
                already_enrolled=sum(row.status == "already_enrolled" for row in rows),
            ),
        )

    with auth_engine(request).begin() as conn:
        _group_for_staff(conn, staff, group_id)
        _annotate(conn, staff.tenant_id, group_id, rows)
        if any(row.errors for row in rows):
            raise StaffHTTPError(422, "import_invalid", "Roster contains invalid rows")
        created = 0
        enrolled = 0
        for row in rows:
            student_id, is_new = store.upsert_student(
                conn,
                staff.tenant_id,
                row.nie,
                row.first_name,
                row.last_name,
            )
            created += int(is_new)
            enrolled_now = store.enroll(conn, staff.tenant_id, group_id, student_id)
            enrolled += int(enrolled_now)
            row.status = "enrolled" if enrolled_now else "already_enrolled"
        return ImportResult(
            mode=mode,
            rows=_rows_view(rows),
            summary=ImportSummary(
                rows=len(rows),
                valid=len(rows),
                errors=0,
                new_students=created,
                enrolled=enrolled,
                already_enrolled=len(rows) - enrolled,
            ),
        )


def _group_for_read(conn, staff: Staff, group_id: UUID):
    group = store.group_for_import(conn, staff.tenant_id, group_id)
    if group is None:
        raise StaffHTTPError(404, "group_not_found", "Group not found")
    if domain.can_read_all_groups(staff.roles):
        return group
    if "teacher" in staff.roles and group.owner_user_id == staff.user_id:
        return group
    raise forbidden()


def _enrollment_view(row: store.Enrollment) -> EnrollmentView:
    return EnrollmentView(
        student_id=row.student_id,
        external_id=row.external_id,
        first_name=row.first_name,
        last_name=row.last_name,
        accommodation=AccommodationView.model_validate(row.accommodation or {}),
    )


@router.get("/groups/{group_id}/enrollments")
def list_enrollments(
    tenant_id: UUID,
    group_id: UUID,
    request: Request,
    context: Annotated[tuple[Staff, str], Depends(permission_context)],
) -> list[EnrollmentView]:
    staff = scoped_staff(tenant_id, context[0])
    with auth_engine(request).connect() as conn:
        _group_for_read(conn, staff, group_id)
        return [
            _enrollment_view(row)
            for row in store.enrollments(conn, staff.tenant_id, group_id)
        ]


@router.put("/groups/{group_id}/enrollments/{student_id}/accommodation")
def update_accommodation(
    tenant_id: UUID,
    group_id: UUID,
    student_id: UUID,
    data: AccommodationInput,
    request: Request,
    context: Annotated[tuple[Staff, str], Depends(permission_context)],
) -> EnrollmentView:
    staff = scoped_staff(tenant_id, context[0])
    require_origin(request)
    require_csrf(request, context[1])
    if not domain.can_manage_groups(staff.roles):
        raise forbidden()
    with auth_engine(request).begin() as conn:
        _group_for_staff(conn, staff, group_id)
        if not store.set_accommodation(
            conn,
            staff.tenant_id,
            group_id,
            student_id,
            data.model_dump(),
        ):
            raise StaffHTTPError(404, "enrollment_not_found", "Enrollment not found")
        row = store.enrollment(conn, staff.tenant_id, group_id, student_id)
    return _enrollment_view(row)
