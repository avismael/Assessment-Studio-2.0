from typing import Annotated
from uuid import UUID

from fastapi import APIRouter, Depends, Request
from pydantic import BaseModel, ConfigDict, Field
from sqlalchemy.exc import IntegrityError

from app.academics import domain, store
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
