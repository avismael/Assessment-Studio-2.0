from datetime import datetime
from typing import Annotated, Literal
from uuid import UUID

from fastapi import APIRouter, Depends, Query, Request
from pydantic import BaseModel, ConfigDict, Field
from sqlalchemy.engine import Connection
from sqlalchemy.exc import IntegrityError

from app.academics import curriculum_store, domain, roster, store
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


class CurriculumVersionInput(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True, strict=True)

    subject_id: Annotated[UUID, Field(strict=False)]
    label: Annotated[str, Field(min_length=1, max_length=100)]
    version: Annotated[int, Field(ge=1, le=999)]


class CurriculumVersionView(BaseModel):
    id: UUID
    subject_id: UUID
    label: str
    version: int
    created_at: datetime


class CurriculumUnitInput(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True, strict=True)

    code: Annotated[str, Field(min_length=1, max_length=32, pattern=r"^[A-Z0-9-]+$")]
    name: Annotated[str, Field(min_length=1, max_length=160)]
    position: Annotated[int, Field(ge=0, le=999)]


class CurriculumUnitView(BaseModel):
    id: UUID
    code: str
    name: str
    position: int


class CurriculumObjectiveInput(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True, strict=True)

    statement: Annotated[str, Field(min_length=1, max_length=500)]
    position: Annotated[int, Field(ge=0, le=999)]


class CurriculumObjectiveView(BaseModel):
    id: UUID
    statement: str
    position: int


class CurriculumIndicatorInput(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True, strict=True)

    statement: Annotated[str, Field(min_length=1, max_length=500)]
    position: Annotated[int, Field(ge=0, le=999)]


class CurriculumIndicatorView(BaseModel):
    id: UUID
    statement: str
    position: int


class CurriculumObjectiveTreeView(CurriculumObjectiveView):
    indicators: list[CurriculumIndicatorView]


class CurriculumUnitTreeView(CurriculumUnitView):
    objectives: list[CurriculumObjectiveTreeView]


class CurriculumVersionDetailView(CurriculumVersionView):
    units: list[CurriculumUnitTreeView]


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


def _version_not_found() -> StaffHTTPError:
    return StaffHTTPError(
        404, "curriculum_version_not_found", "Curriculum version not found"
    )


def _curriculum_tree(
    conn: Connection, tenant_id: UUID, version_id: UUID
) -> CurriculumVersionDetailView:
    version = curriculum_store.version(conn, tenant_id, version_id)
    if version is None:
        raise _version_not_found()
    units = curriculum_store.units(conn, tenant_id, version_id)
    objectives = curriculum_store.objectives(conn, tenant_id, version_id)
    indicators = curriculum_store.indicators(conn, tenant_id, version_id)
    indicators_by_objective: dict[UUID, list[CurriculumIndicatorView]] = {}
    for row in indicators:
        indicators_by_objective.setdefault(row.objective_id, []).append(
            CurriculumIndicatorView(
                id=row.id, statement=row.statement, position=row.position
            )
        )
    objectives_by_unit: dict[UUID, list[CurriculumObjectiveTreeView]] = {}
    for row in objectives:
        objectives_by_unit.setdefault(row.unit_id, []).append(
            CurriculumObjectiveTreeView(
                id=row.id,
                statement=row.statement,
                position=row.position,
                indicators=indicators_by_objective.get(row.id, []),
            )
        )
    return CurriculumVersionDetailView(
        id=version.id,
        subject_id=version.subject_id,
        label=version.label,
        version=version.version,
        created_at=version.created_at,
        units=[
            CurriculumUnitTreeView(
                id=row.id,
                code=row.code,
                name=row.name,
                position=row.position,
                objectives=objectives_by_unit.get(row.id, []),
            )
            for row in units
        ],
    )


def _curriculum_writer(
    request: Request, context: tuple[Staff, str], tenant_id: UUID
) -> Staff:
    staff = scoped_staff(tenant_id, context[0])
    require_origin(request)
    require_csrf(request, context[1])
    if not domain.can_manage_curriculum(staff.roles):
        raise forbidden()
    return staff


def _version_view(row) -> CurriculumVersionView:
    return CurriculumVersionView(
        id=row.id,
        subject_id=row.subject_id,
        label=row.label,
        version=row.version,
        created_at=row.created_at,
    )


@router.get("/curriculum")
def list_curriculum_versions(
    tenant_id: UUID,
    request: Request,
    context: Annotated[tuple[Staff, str], Depends(permission_context)],
) -> list[CurriculumVersionView]:
    staff = scoped_staff(tenant_id, context[0])
    with auth_engine(request).connect() as conn:
        return [
            _version_view(row)
            for row in curriculum_store.versions(conn, staff.tenant_id)
        ]


@router.post("/curriculum", status_code=201)
def create_curriculum_version(
    tenant_id: UUID,
    data: CurriculumVersionInput,
    request: Request,
    context: Annotated[tuple[Staff, str], Depends(permission_context)],
) -> CurriculumVersionView:
    staff = _curriculum_writer(request, context, tenant_id)
    try:
        with auth_engine(request).begin() as conn:
            if not store.subject_in_tenant(conn, staff.tenant_id, data.subject_id):
                raise StaffHTTPError(404, "subject_not_found", "Subject not found")
            row = curriculum_store.insert_version(
                conn,
                staff.tenant_id,
                data.subject_id,
                data.label,
                data.version,
            )
    except IntegrityError as error:
        sqlstate = getattr(error.orig, "sqlstate", None)
        if sqlstate == "23505":
            raise StaffHTTPError(
                409,
                "curriculum_version_exists",
                "Curriculum version already exists",
            ) from None
        if sqlstate == "23503":
            raise StaffHTTPError(
                404, "subject_not_found", "Subject not found"
            ) from None
        raise
    return _version_view(row)


@router.get("/curriculum/{version_id}")
def read_curriculum_version(
    tenant_id: UUID,
    version_id: UUID,
    request: Request,
    context: Annotated[tuple[Staff, str], Depends(permission_context)],
) -> CurriculumVersionDetailView:
    staff = scoped_staff(tenant_id, context[0])
    with auth_engine(request).connect() as conn:
        return _curriculum_tree(conn, staff.tenant_id, version_id)


@router.post("/curriculum/{version_id}/units", status_code=201)
def create_curriculum_unit(
    tenant_id: UUID,
    version_id: UUID,
    data: CurriculumUnitInput,
    request: Request,
    context: Annotated[tuple[Staff, str], Depends(permission_context)],
) -> CurriculumUnitView:
    staff = _curriculum_writer(request, context, tenant_id)
    try:
        with auth_engine(request).begin() as conn:
            if not curriculum_store.version_in_tenant(
                conn, staff.tenant_id, version_id
            ):
                raise _version_not_found()
            row = curriculum_store.insert_unit(
                conn,
                staff.tenant_id,
                version_id,
                data.code,
                data.name,
                data.position,
            )
    except IntegrityError as error:
        sqlstate = getattr(error.orig, "sqlstate", None)
        if sqlstate == "23505":
            raise StaffHTTPError(
                409, "unit_exists", "Unit code already exists"
            ) from None
        if sqlstate == "23503":
            raise _version_not_found() from None
        raise
    return CurriculumUnitView(
        id=row.id, code=row.code, name=row.name, position=row.position
    )


@router.post("/curriculum/units/{unit_id}/objectives", status_code=201)
def create_curriculum_objective(
    tenant_id: UUID,
    unit_id: UUID,
    data: CurriculumObjectiveInput,
    request: Request,
    context: Annotated[tuple[Staff, str], Depends(permission_context)],
) -> CurriculumObjectiveView:
    staff = _curriculum_writer(request, context, tenant_id)
    try:
        with auth_engine(request).begin() as conn:
            if not curriculum_store.unit_in_tenant(conn, staff.tenant_id, unit_id):
                raise StaffHTTPError(404, "unit_not_found", "Unit not found")
            row = curriculum_store.insert_objective(
                conn,
                staff.tenant_id,
                unit_id,
                data.statement,
                data.position,
            )
    except IntegrityError as error:
        if getattr(error.orig, "sqlstate", None) == "23503":
            raise StaffHTTPError(404, "unit_not_found", "Unit not found") from None
        raise
    return CurriculumObjectiveView(
        id=row.id, statement=row.statement, position=row.position
    )


@router.post("/curriculum/objectives/{objective_id}/indicators", status_code=201)
def create_curriculum_indicator(
    tenant_id: UUID,
    objective_id: UUID,
    data: CurriculumIndicatorInput,
    request: Request,
    context: Annotated[tuple[Staff, str], Depends(permission_context)],
) -> CurriculumIndicatorView:
    staff = _curriculum_writer(request, context, tenant_id)
    try:
        with auth_engine(request).begin() as conn:
            if not curriculum_store.objective_in_tenant(
                conn, staff.tenant_id, objective_id
            ):
                raise StaffHTTPError(404, "objective_not_found", "Objective not found")
            row = curriculum_store.insert_indicator(
                conn,
                staff.tenant_id,
                objective_id,
                data.statement,
                data.position,
            )
    except IntegrityError as error:
        if getattr(error.orig, "sqlstate", None) == "23503":
            raise StaffHTTPError(
                404, "objective_not_found", "Objective not found"
            ) from None
        raise
    return CurriculumIndicatorView(
        id=row.id, statement=row.statement, position=row.position
    )


class CurriculumVersionPatch(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True, strict=True)

    label: Annotated[str, Field(min_length=1, max_length=100)]


class CurriculumUnitPatch(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True, strict=True)

    code: (
        Annotated[str, Field(min_length=1, max_length=32, pattern=r"^[A-Z0-9-]+$")]
        | None
    ) = None
    name: Annotated[str, Field(min_length=1, max_length=160)] | None = None


class CurriculumStatementPatch(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True, strict=True)

    statement: Annotated[str, Field(min_length=1, max_length=500)]


@router.patch("/curriculum/{version_id}")
def edit_curriculum_version(
    tenant_id: UUID,
    version_id: UUID,
    data: CurriculumVersionPatch,
    request: Request,
    context: Annotated[tuple[Staff, str], Depends(permission_context)],
) -> CurriculumVersionView:
    staff = _curriculum_writer(request, context, tenant_id)
    with auth_engine(request).begin() as conn:
        row = curriculum_store.update_version_label(
            conn, staff.tenant_id, version_id, data.label
        )
    if row is None:
        raise _version_not_found()
    return _version_view(row)


@router.patch("/curriculum/units/{unit_id}")
def edit_curriculum_unit(
    tenant_id: UUID,
    unit_id: UUID,
    data: CurriculumUnitPatch,
    request: Request,
    context: Annotated[tuple[Staff, str], Depends(permission_context)],
) -> CurriculumUnitView:
    if data.code is None and data.name is None:
        raise StaffHTTPError(422, "invalid_request", "Invalid request")
    staff = _curriculum_writer(request, context, tenant_id)
    try:
        with auth_engine(request).begin() as conn:
            row = curriculum_store.update_unit(
                conn, staff.tenant_id, unit_id, data.code, data.name
            )
    except IntegrityError as error:
        sqlstate = getattr(error.orig, "sqlstate", None)
        if sqlstate == "23505":
            raise StaffHTTPError(
                409, "unit_exists", "Unit code already exists"
            ) from None
        if sqlstate == "23503":
            raise StaffHTTPError(404, "unit_not_found", "Unit not found") from None
        raise
    if row is None:
        raise StaffHTTPError(404, "unit_not_found", "Unit not found")
    return CurriculumUnitView(
        id=row.id, code=row.code, name=row.name, position=row.position
    )


@router.patch("/curriculum/objectives/{objective_id}")
def edit_curriculum_objective(
    tenant_id: UUID,
    objective_id: UUID,
    data: CurriculumStatementPatch,
    request: Request,
    context: Annotated[tuple[Staff, str], Depends(permission_context)],
) -> CurriculumObjectiveView:
    staff = _curriculum_writer(request, context, tenant_id)
    with auth_engine(request).begin() as conn:
        row = curriculum_store.update_objective(
            conn, staff.tenant_id, objective_id, data.statement
        )
    if row is None:
        raise StaffHTTPError(404, "objective_not_found", "Objective not found")
    return CurriculumObjectiveView(
        id=row.id, statement=row.statement, position=row.position
    )


@router.patch("/curriculum/indicators/{indicator_id}")
def edit_curriculum_indicator(
    tenant_id: UUID,
    indicator_id: UUID,
    data: CurriculumStatementPatch,
    request: Request,
    context: Annotated[tuple[Staff, str], Depends(permission_context)],
) -> CurriculumIndicatorView:
    staff = _curriculum_writer(request, context, tenant_id)
    with auth_engine(request).begin() as conn:
        row = curriculum_store.update_indicator(
            conn, staff.tenant_id, indicator_id, data.statement
        )
    if row is None:
        raise StaffHTTPError(404, "indicator_not_found", "Indicator not found")
    return CurriculumIndicatorView(
        id=row.id, statement=row.statement, position=row.position
    )
