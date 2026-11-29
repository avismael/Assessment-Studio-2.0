"""Tenant-scoped Classroom adapter endpoints.

Publication is a two-step contract: ``publish`` only computes a preview and
``confirm`` applies it. While the adapter is disabled every remote operation is
refused with ``provider_disabled`` and the manual export alternative. T12 is
explicit: a task that does not belong to the configured OAuth project is never
touched and the response offers the manual export.
"""

from decimal import Decimal
from threading import Lock
from time import monotonic
from typing import Annotated, Any
from uuid import UUID, uuid4

from fastapi import APIRouter, Depends, Request
from fastapi.responses import JSONResponse
from pydantic import BaseModel, ConfigDict, Field, field_validator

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
from app.integrations.classroom.provider import (
    MANUAL_EXPORT,
    ClassroomError,
    ClassroomProvider,
    Preview,
    ProviderDisabled,
    Publication,
)
from app.integrations.classroom.provider import Course as ProviderCourse

ADMIN = frozenset({"admin"})
PUBLISHER = frozenset({"admin", "teacher"})
PREVIEW_TTL_SECONDS = 900
MAX_JOBS = 256


class PreviewJob:
    __slots__ = (
        "job_id",
        "tenant_id",
        "actor_user_id",
        "assignment_id",
        "assignment_code",
        "preview",
        "created_at",
    )

    def __init__(
        self,
        *,
        tenant_id: UUID,
        actor_user_id: UUID,
        assignment_id: UUID,
        assignment_code: str,
        preview: Preview,
        created_at: float,
    ) -> None:
        self.job_id = uuid4()
        self.tenant_id = tenant_id
        self.actor_user_id = actor_user_id
        self.assignment_id = assignment_id
        self.assignment_code = assignment_code
        self.preview = preview
        self.created_at = created_at


class PreviewStore:
    """Process-local previews; the confirm step consumes them exactly once."""

    def __init__(
        self, ttl_seconds: float = PREVIEW_TTL_SECONDS, max_jobs: int = MAX_JOBS
    ) -> None:
        self._lock = Lock()
        self._jobs: dict[UUID, PreviewJob] = {}
        self._ttl = ttl_seconds
        self._max = max_jobs

    def put(self, job: PreviewJob) -> PreviewJob:
        with self._lock:
            if len(self._jobs) >= self._max:
                oldest = min(self._jobs.values(), key=lambda item: item.created_at)
                self._jobs.pop(oldest.job_id, None)
            self._jobs[job.job_id] = job
        return job

    def take(self, job_id: UUID) -> PreviewJob | None:
        with self._lock:
            job = self._jobs.pop(job_id, None)
        if job is None or monotonic() - job.created_at > self._ttl:
            return None
        return job


class ClassroomRoute(StaffRoute):
    def get_route_handler(self):
        handle = super().get_route_handler()

        async def route(request: Request):
            try:
                return await handle(request)
            except ClassroomError as error:
                return classroom_error(error)

        return route


def classroom_error(error: ClassroomError) -> JSONResponse:
    body: dict[str, Any] = {"code": error.code, "message": error.message}
    if error.alternative is not None:
        body["alternative"] = error.alternative
    return JSONResponse(
        body, status_code=error.status, headers={"Cache-Control": "no-store"}
    )


class PublishInput(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)

    assignment_id: UUID
    course_id: Annotated[str, Field(min_length=1, max_length=128)]
    task_id: Annotated[str, Field(min_length=1, max_length=128)] | None = None


class GradeInput(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)

    student_external_id: Annotated[str, Field(min_length=1, max_length=32)]
    points: Decimal
    max_points: Decimal

    @field_validator("points", "max_points", mode="before")
    @classmethod
    def reject_boolean_points(cls, value: Any) -> Any:
        if isinstance(value, bool):
            raise ValueError("invalid points")
        return value


class GradesInput(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)

    assignment_id: UUID
    course_id: Annotated[str, Field(min_length=1, max_length=128)]
    task_id: Annotated[str, Field(min_length=1, max_length=128)] | None = None
    grades: Annotated[list[GradeInput], Field(min_length=1, max_length=500)]
    confirm: bool = False


router = APIRouter(
    prefix="/api/v1/tenants/{tenant_id}/classroom",
    tags=["classroom"],
    route_class=ClassroomRoute,
)


def scoped_staff(tenant_id: UUID, staff: Staff) -> Staff:
    if tenant_id != staff.tenant_id:
        raise StaffHTTPError(404, "tenant_not_found", "Institution not found")
    return staff


def require_roles(staff: Staff, allowed: frozenset[str]) -> None:
    if not allowed.intersection(staff.roles):
        raise StaffHTTPError(403, "permission_denied", "Permission denied")


def provider_of(request: Request) -> ClassroomProvider:
    provider = getattr(request.app.state, "classroom_provider", None)
    if provider is None:
        raise ProviderDisabled()
    return provider


def require_enabled(provider: ClassroomProvider) -> None:
    if not provider.configured:
        raise ProviderDisabled()


def job_store(request: Request) -> PreviewStore:
    return request.app.state.classroom_jobs


def course_view(course: ProviderCourse) -> dict[str, str]:
    return {"id": course.course_id, "name": course.name, "state": course.state}


def coursework_view(preview: Preview) -> dict[str, str] | None:
    if preview.coursework is None:
        return None
    return {"id": preview.coursework.item_id, "title": preview.coursework.title}


def publication_view(publication: Publication) -> dict[str, Any]:
    return {
        "reference": publication.reference,
        "published_at": publication.published_at,
        "applied": publication.applied,
    }


def assignment_for(request: Request, staff: Staff, assignment_id: UUID) -> Any:
    with auth_engine(request).connect() as conn:
        assignment = assessments_store.assignment(conn, staff.tenant_id, assignment_id)
    if assignment is None:
        raise StaffHTTPError(404, "assignment_not_found", "Assignment not found")
    if "admin" not in staff.roles and assignment.group_owner_id != staff.user_id:
        raise StaffHTTPError(404, "assignment_not_found", "Assignment not found")
    return assignment


def write_staff(request: Request, context: tuple[Staff, str], tenant_id: UUID) -> Staff:
    staff = scoped_staff(tenant_id, context[0])
    require_origin(request)
    require_csrf(request, context[1])
    require_roles(staff, PUBLISHER)
    return staff


@router.get("/status")
def status(
    tenant_id: UUID,
    request: Request,
    context: Annotated[tuple[Staff, str], Depends(permission_context)],
) -> dict[str, Any]:
    staff = scoped_staff(tenant_id, context[0])
    require_roles(staff, ADMIN)
    report = provider_of(request).status()
    return {
        "configured": report.configured,
        "provider": report.provider,
        "reason": report.reason,
    }


@router.post("/publish")
def publish(
    tenant_id: UUID,
    data: PublishInput,
    request: Request,
    context: Annotated[tuple[Staff, str], Depends(permission_context)],
) -> dict[str, Any]:
    staff = write_staff(request, context, tenant_id)
    provider = provider_of(request)
    require_enabled(provider)
    assignment = assignment_for(request, staff, data.assignment_id)
    course = provider.course(data.course_id)
    coursework = provider.coursework(course.course_id, data.task_id)
    preview = provider.prepare(course, coursework, assignment.code)
    job = job_store(request).put(
        PreviewJob(
            tenant_id=staff.tenant_id,
            actor_user_id=staff.user_id,
            assignment_id=assignment.id,
            assignment_code=assignment.code,
            preview=preview,
            created_at=monotonic(),
        )
    )
    return {
        "job_id": str(job.job_id),
        "status": "preview",
        "provider": provider.name,
        "course": course_view(preview.course),
        "task": coursework_view(preview),
        "assignment": {"id": str(assignment.id), "code": assignment.code},
        "alternative": MANUAL_EXPORT,
        "expires_in_seconds": PREVIEW_TTL_SECONDS,
        "confirm": (
            f"/api/v1/tenants/{staff.tenant_id}/classroom/publish/{job.job_id}/confirm"
        ),
    }


@router.post("/publish/{job_id}/confirm")
def confirm(
    tenant_id: UUID,
    job_id: UUID,
    request: Request,
    context: Annotated[tuple[Staff, str], Depends(permission_context)],
) -> dict[str, Any]:
    staff = write_staff(request, context, tenant_id)
    provider = provider_of(request)
    require_enabled(provider)
    job = job_store(request).take(job_id)
    if (
        job is None
        or job.tenant_id != staff.tenant_id
        or ("admin" not in staff.roles and job.actor_user_id != staff.user_id)
    ):
        raise StaffHTTPError(404, "preview_not_found", "Preview not found")
    publication = provider.publish(job.preview)
    return {
        "job_id": str(job_id),
        "status": "published",
        "provider": provider.name,
        "course": course_view(job.preview.course),
        "task": coursework_view(job.preview),
        "assignment": {"id": str(job.assignment_id), "code": job.assignment_code},
        "alternative": MANUAL_EXPORT,
        **publication_view(publication),
    }


@router.post("/grades")
def send_grades(
    tenant_id: UUID,
    data: GradesInput,
    request: Request,
    context: Annotated[tuple[Staff, str], Depends(permission_context)],
) -> dict[str, Any]:
    staff = write_staff(request, context, tenant_id)
    provider = provider_of(request)
    require_enabled(provider)
    assignment = assignment_for(request, staff, data.assignment_id)
    course = provider.course(data.course_id)
    provider.coursework(course.course_id, data.task_id)
    grades = draft_grades(data.grades)
    if not data.confirm:
        raise ClassroomError(
            "confirmation_required",
            "Confirmá el envío de notas borrador antes de enviarlas a Classroom.",
            409,
        )
    publication = provider.send_grades(course, assignment.code, grades)
    return {
        "status": "sent",
        "provider": provider.name,
        "course": course_view(course),
        "assignment": {"id": str(assignment.id), "code": assignment.code},
        "grades": len(grades),
        "alternative": MANUAL_EXPORT,
        **publication_view(publication),
    }


def draft_grades(items: list[GradeInput]) -> list[dict[str, str]]:
    seen: set[str] = set()
    draft: list[dict[str, str]] = []
    for item in items:
        if item.max_points <= 0 or item.points < 0:
            raise invalid_grades()
        if item.points > item.max_points:
            raise invalid_grades()
        if item.student_external_id in seen:
            raise invalid_grades()
        seen.add(item.student_external_id)
        draft.append(
            {
                "student_external_id": item.student_external_id,
                "points": str(item.points),
                "max_points": str(item.max_points),
            }
        )
    return draft


def invalid_grades() -> ClassroomError:
    return ClassroomError(
        "invalid_grades",
        "Las notas borrador deben tener identificadores únicos, puntos no "
        "negativos y no superar el máximo.",
        422,
    )
