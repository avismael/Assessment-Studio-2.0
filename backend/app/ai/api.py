"""Tenant-scoped AI jobs, candidates and rubric suggestion endpoints."""

from concurrent.futures import ThreadPoolExecutor
from concurrent.futures import TimeoutError as FutureTimeout
from decimal import Decimal
from time import monotonic
from typing import Annotated, Any
from uuid import UUID, uuid4

from fastapi import APIRouter, Depends, Query, Request
from pydantic import BaseModel, ConfigDict, Field
from sqlalchemy.exc import IntegrityError

from app.academics import store as academics_store
from app.ai import domain, settings, store
from app.ai.providers import ProviderDisabled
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
from app.questions import store as questions_store

JOB_READ_ROLES = frozenset({"teacher", "admin", "director"})
SUMMARY_ROLES = frozenset({"admin", "director"})
ADMIN_ROLES = frozenset({"admin"})
MAX_LIMIT = 50


class JobInput(BaseModel):
    model_config = ConfigDict(extra="forbid")

    kind: Annotated[str, Field(min_length=1, max_length=32)]
    request: dict[str, Any]


class AcceptInput(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)

    payload: dict[str, Any] | None = None
    rationale: Annotated[str | None, Field(min_length=1, max_length=500)] = None
    subject_id: UUID | None = None


class RejectInput(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)

    rationale: Annotated[str, Field(min_length=1, max_length=500)]


class PatchInput(BaseModel):
    model_config = ConfigDict(extra="forbid")

    payload: dict[str, Any]


class SettingsInput(BaseModel):
    model_config = ConfigDict(extra="forbid")

    provider: Annotated[str, Field(min_length=1, max_length=16)]
    daily_job_quota: int | None = None


router = APIRouter(
    prefix="/api/v1/tenants/{tenant_id}",
    tags=["ai"],
    route_class=StaffRoute,
)


def scoped_staff(tenant_id: UUID, staff: Staff) -> Staff:
    if tenant_id != staff.tenant_id:
        raise StaffHTTPError(404, "tenant_not_found", "Institution not found")
    return staff


def forbidden() -> StaffHTTPError:
    return StaffHTTPError(403, "permission_denied", "Permission denied")


def job_not_found() -> StaffHTTPError:
    return StaffHTTPError(404, "job_not_found", "AI job not found")


def candidate_not_found() -> StaffHTTPError:
    return StaffHTTPError(404, "candidate_not_found", "AI candidate not found")


def subject_not_found() -> StaffHTTPError:
    return StaffHTTPError(404, "subject_not_found", "Subject not found")


def decided_already() -> StaffHTTPError:
    return StaffHTTPError(409, "candidate_decided", "Candidate already decided")


def teacher_writer(
    request: Request, context: tuple[Staff, str], tenant_id: UUID
) -> Staff:
    staff = scoped_staff(tenant_id, context[0])
    require_origin(request)
    require_csrf(request, context[1])
    if "teacher" not in staff.roles:
        raise forbidden()
    return staff


def admin_writer(
    request: Request, context: tuple[Staff, str], tenant_id: UUID
) -> Staff:
    staff = scoped_staff(tenant_id, context[0])
    require_origin(request)
    require_csrf(request, context[1])
    if not ADMIN_ROLES.intersection(staff.roles):
        raise forbidden()
    return staff


def admin_reader(tenant_id: UUID, staff: Staff) -> Staff:
    staff = scoped_staff(tenant_id, staff)
    if not ADMIN_ROLES.intersection(staff.roles):
        raise forbidden()
    return staff


def invalid_settings(message: str) -> StaffHTTPError:
    return StaffHTTPError(422, "invalid_request", message)


def settings_view(state: Any, choice: store.TenantSettings | None, used: int) -> dict:
    """Describe the tenant choice, the deployment defaults and the usage."""
    provider = choice.provider if choice else None
    quota = choice.daily_job_quota if choice else None
    chosen = settings.Choice(provider=provider, daily_job_quota=quota)
    effective_provider = settings.effective_provider(chosen, state)
    effective_quota = settings.effective_quota(chosen, state)
    return {
        "provider": provider or settings.INHERIT,
        "effective_provider": effective_provider,
        "deployment_provider": settings.deployment_provider_name(state),
        "daily_job_quota": quota,
        "effective_quota": effective_quota,
        "deployment_quota": settings.deployment_quota(state),
        "used_today": used,
        "limit_reached": used >= effective_quota,
        "timeout_seconds": float(state.ai_timeout_seconds),
    }


def _summary(staff: Staff) -> bool:
    return bool(SUMMARY_ROLES.intersection(staff.roles))


def _job_reader(staff: Staff, job: store.Job) -> bool:
    """Return whether the job request may be included in the response."""
    if not JOB_READ_ROLES.intersection(staff.roles):
        raise forbidden()
    if _summary(staff):
        return False
    if job.actor_user_id != staff.user_id:
        raise job_not_found()
    return True


class ProviderTimeout(RuntimeError):
    def __init__(self, latency_ms: int):
        self.latency_ms = latency_ms


def _call_provider(
    provider: Any,
    kind: str,
    request: dict[str, Any],
    timeout: float,
) -> tuple[Any, int]:
    started = monotonic()

    def work() -> Any:
        if kind == "generate_items":
            return provider.generate_items(request)
        return provider.suggest_grade(request)

    executor = ThreadPoolExecutor(max_workers=1, thread_name_prefix="ai-provider")
    try:
        future = executor.submit(work)
        try:
            value = future.result(timeout=timeout)
        except FutureTimeout:
            future.cancel()
            raise ProviderTimeout(
                max(0, int(round((monotonic() - started) * 1000)))
            ) from None
        return value, max(0, int(round((monotonic() - started) * 1000)))
    finally:
        executor.shutdown(wait=False, cancel_futures=True)


def _execute_job(
    request: Request, staff: Staff, job: store.Job, choice: settings.Choice
) -> None:
    started = monotonic()
    provider = settings.resolve_provider(request.app.state, choice)
    timeout = float(request.app.state.ai_timeout_seconds)
    payloads: list[dict[str, Any]] = []
    result: dict[str, Any] | None = None
    error_code: str | None = None
    latency = 0
    try:
        value, latency = _call_provider(provider, job.kind, job.request, timeout)
        if job.kind == "generate_items":
            payloads = domain.candidate_list(value, int(job.request["count"]))
            result = {"candidate_count": len(payloads)}
        else:
            result = domain.grading_result(value, job.request["criteria"])
    except ProviderDisabled:
        error_code = "provider_disabled"
    except ProviderTimeout as timeout_error:
        latency = timeout_error.latency_ms
        error_code = "timeout"
    except domain.InvalidSuggestion:
        error_code = "invalid_suggestion"
    except domain.InvalidOutput, domain.InvalidRequest, KeyError, TypeError, ValueError:
        error_code = "invalid_output"
    except Exception:
        error_code = "invalid_output"
    if error_code is not None and latency == 0:
        latency = max(0, int(round((monotonic() - started) * 1000)))
    with auth_engine(request).begin() as conn:
        current = store.job(conn, staff.tenant_id, job.id, lock=True)
        if current is None or current.status != "running":
            return
        if error_code is None:
            if job.kind == "generate_items":
                store.insert_candidates(conn, staff.tenant_id, job.id, payloads)
            store.finish_succeeded(conn, staff.tenant_id, job.id, result, latency)
        else:
            store.finish_failed(conn, staff.tenant_id, job.id, error_code, latency)
        insert_audit_event(
            conn,
            staff.tenant_id,
            staff.user_id,
            "ai.job",
            "ai_job",
            job.id,
            "success" if error_code is None else "failure",
            job.correlation_id,
            {
                "kind": job.kind,
                "status": "succeeded" if error_code is None else "failed",
                "error_code": error_code,
                "latency_ms": latency,
            },
        )


def job_view(job: store.Job, *, include_request: bool) -> dict[str, Any]:
    body: dict[str, Any] = {
        "id": job.id,
        "kind": job.kind,
        "status": job.status,
        "error_code": job.error_code,
        "attempts": job.attempts,
        "latency_ms": job.latency_ms,
        "result": job.result,
        "created_at": job.created_at,
        "started_at": job.started_at,
        "finished_at": job.finished_at,
    }
    if include_request:
        body["request"] = job.request
    return body


def candidate_view(
    candidate: store.Candidate, *, include_answer_key: bool
) -> dict[str, Any]:
    payload = dict(candidate.payload)
    if not include_answer_key:
        payload.pop("answer_key", None)
    return {
        "id": candidate.id,
        "position": candidate.position,
        "status": candidate.status,
        "edited": candidate.edited,
        "payload": payload,
        "rationale": candidate.rationale,
        "decided_by": candidate.decided_by,
        "decided_at": candidate.decided_at,
        "question_id": candidate.question_id,
        "question_version_id": candidate.question_version_id,
    }


def _validated_payload(payload: dict[str, Any]) -> dict[str, Any]:
    try:
        return domain.candidate_content(payload)
    except domain.InvalidOutput as error:
        raise StaffHTTPError(422, "invalid_question", str(error)) from None


def _question_content(canonical: dict[str, Any]) -> dict[str, Any]:
    return canonical | {"points": Decimal(canonical["points"])}


@router.post("/ai/jobs", status_code=202)
def create_job(
    tenant_id: UUID,
    data: JobInput,
    request: Request,
    context: Annotated[tuple[Staff, str], Depends(permission_context)],
) -> dict[str, Any]:
    staff = teacher_writer(request, context, tenant_id)
    try:
        normalized = domain.normalize_request(data.kind, data.request)
    except domain.InvalidRequest as error:
        raise StaffHTTPError(422, "invalid_request", str(error)) from None
    correlation = uuid4()
    with auth_engine(request).begin() as conn:
        subject_id = normalized.get("subject_id")
        if subject_id and not academics_store.subject_in_tenant(
            conn, staff.tenant_id, UUID(subject_id)
        ):
            raise subject_not_found()
        stored = store.ai_settings(conn, staff.tenant_id)
        choice = settings.Choice(
            provider=stored.provider if stored else None,
            daily_job_quota=stored.daily_job_quota if stored else None,
        )
        effective_quota = settings.effective_quota(choice, request.app.state)
        retry = (
            store.consume_quota(conn, staff.tenant_id, effective_quota)
            if effective_quota > 0
            else store.next_quota_reset(conn)
        )
        if retry is not None:
            raise StaffHTTPError(
                429,
                "ai_quota_exceeded",
                "Daily AI job quota exhausted",
                retry=retry,
            )
        job = store.create_job(
            conn, staff.tenant_id, staff.user_id, data.kind, normalized, correlation
        )
    with auth_engine(request).begin() as conn:
        store.mark_running(conn, staff.tenant_id, job.id)
    _execute_job(request, staff, job, choice)
    with auth_engine(request).connect() as conn:
        finished = store.job(conn, staff.tenant_id, job.id) or job
    return {
        "id": finished.id,
        "kind": finished.kind,
        "status": finished.status,
        "created_at": finished.created_at,
    }


@router.get("/ai/jobs")
def list_jobs(
    tenant_id: UUID,
    request: Request,
    context: Annotated[tuple[Staff, str], Depends(permission_context)],
    kind: Annotated[str | None, Query(max_length=32)] = None,
    status: Annotated[str | None, Query(max_length=16)] = None,
    limit: Annotated[int, Query(ge=1, le=MAX_LIMIT)] = MAX_LIMIT,
) -> list[dict[str, Any]]:
    staff = scoped_staff(tenant_id, context[0])
    if not JOB_READ_ROLES.intersection(staff.roles):
        raise forbidden()
    actor = None if _summary(staff) else staff.user_id
    with auth_engine(request).connect() as conn:
        rows = store.jobs(
            conn,
            staff.tenant_id,
            kind=kind,
            status=status,
            actor_user_id=actor,
            limit=limit,
        )
    return [job_view(row, include_request=actor is not None) for row in rows]


@router.get("/ai/jobs/{job_id}")
def read_job(
    tenant_id: UUID,
    job_id: UUID,
    request: Request,
    context: Annotated[tuple[Staff, str], Depends(permission_context)],
) -> dict[str, Any]:
    staff = scoped_staff(tenant_id, context[0])
    with auth_engine(request).connect() as conn:
        row = store.job(conn, staff.tenant_id, job_id)
        if row is None:
            raise job_not_found()
        include_request = _job_reader(staff, row)
    return job_view(row, include_request=include_request)


@router.post("/ai/jobs/{job_id}/cancel")
def cancel_job(
    tenant_id: UUID,
    job_id: UUID,
    request: Request,
    context: Annotated[tuple[Staff, str], Depends(permission_context)],
) -> dict[str, Any]:
    staff = teacher_writer(request, context, tenant_id)
    with auth_engine(request).begin() as conn:
        row = store.job(conn, staff.tenant_id, job_id, lock=True)
        if row is None or row.actor_user_id != staff.user_id:
            raise job_not_found()
        if not store.cancel_job(conn, staff.tenant_id, job_id):
            raise StaffHTTPError(409, "job_finished", "AI job already finished")
        updated = store.job(conn, staff.tenant_id, job_id)
    return job_view(updated, include_request=True)


@router.get("/ai/jobs/{job_id}/candidates")
def list_candidates(
    tenant_id: UUID,
    job_id: UUID,
    request: Request,
    context: Annotated[tuple[Staff, str], Depends(permission_context)],
) -> list[dict[str, Any]]:
    staff = scoped_staff(tenant_id, context[0])
    with auth_engine(request).connect() as conn:
        row = store.job(conn, staff.tenant_id, job_id)
        if row is None:
            raise job_not_found()
        include_keys = _job_reader(staff, row)
        rows = store.candidates(conn, staff.tenant_id, job_id)
    return [
        candidate_view(candidate, include_answer_key=include_keys) for candidate in rows
    ]


def _owned_candidate(
    conn, staff: Staff, tenant_id: UUID, candidate_id: UUID
) -> tuple[store.Candidate, store.Job]:
    candidate = store.candidate(conn, staff.tenant_id, candidate_id)
    if candidate is None:
        raise candidate_not_found()
    job = store.job(conn, staff.tenant_id, candidate.job_id)
    if job is None or job.actor_user_id != staff.user_id:
        raise candidate_not_found()
    return candidate, job


@router.post("/ai/candidates/{candidate_id}/accept")
def accept_candidate(
    tenant_id: UUID,
    candidate_id: UUID,
    data: AcceptInput,
    request: Request,
    context: Annotated[tuple[Staff, str], Depends(permission_context)],
) -> dict[str, Any]:
    staff = teacher_writer(request, context, tenant_id)
    correlation = uuid4()
    with auth_engine(request).begin() as conn:
        candidate, job = _owned_candidate(conn, staff, tenant_id, candidate_id)
        if candidate.status != "proposed":
            raise decided_already()
        payload = data.payload if data.payload is not None else candidate.payload
        canonical = _validated_payload(payload)
        if data.payload is not None:
            if (
                store.set_candidate_payload(
                    conn, staff.tenant_id, candidate_id, canonical
                )
                is None
            ):
                raise decided_already()
        subject_id = data.subject_id or job.request.get("subject_id")
        if subject_id is None:
            raise StaffHTTPError(
                422, "invalid_question", "A subject is required to accept candidates"
            )
        subject = UUID(str(subject_id))
        if not academics_store.subject_in_tenant(conn, staff.tenant_id, subject):
            raise subject_not_found()
        try:
            created = questions_store.create(
                conn,
                staff.tenant_id,
                subject,
                staff.user_id,
                _question_content(canonical),
            )
        except IntegrityError as error:
            if getattr(error.orig, "sqlstate", None) == "23503":
                raise subject_not_found() from None
            raise
        decided = store.decide_candidate(
            conn,
            staff.tenant_id,
            candidate_id,
            status="accepted",
            decided_by=staff.user_id,
            rationale=data.rationale,
            question_id=created.id,
            question_version_id=created.version_id,
        )
        if decided is None:
            raise decided_already()
        insert_audit_event(
            conn,
            staff.tenant_id,
            staff.user_id,
            "ai_candidate.accept",
            "ai_candidate",
            candidate_id,
            "success",
            correlation,
            {
                "job_id": str(job.id),
                "question_id": str(created.id),
                "question_version_id": str(created.version_id),
                "edited": data.payload is not None,
            },
        )
    return candidate_view(decided, include_answer_key=True)


@router.post("/ai/candidates/{candidate_id}/reject")
def reject_candidate(
    tenant_id: UUID,
    candidate_id: UUID,
    data: RejectInput,
    request: Request,
    context: Annotated[tuple[Staff, str], Depends(permission_context)],
) -> dict[str, Any]:
    staff = teacher_writer(request, context, tenant_id)
    correlation = uuid4()
    with auth_engine(request).begin() as conn:
        candidate, job = _owned_candidate(conn, staff, tenant_id, candidate_id)
        if candidate.status != "proposed":
            raise decided_already()
        decided = store.decide_candidate(
            conn,
            staff.tenant_id,
            candidate_id,
            status="rejected",
            decided_by=staff.user_id,
            rationale=data.rationale,
        )
        if decided is None:
            raise decided_already()
        insert_audit_event(
            conn,
            staff.tenant_id,
            staff.user_id,
            "ai_candidate.reject",
            "ai_candidate",
            candidate_id,
            "success",
            correlation,
            {"job_id": str(job.id), "rationale": data.rationale},
        )
    return candidate_view(decided, include_answer_key=True)


@router.patch("/ai/candidates/{candidate_id}")
def edit_candidate(
    tenant_id: UUID,
    candidate_id: UUID,
    data: PatchInput,
    request: Request,
    context: Annotated[tuple[Staff, str], Depends(permission_context)],
) -> dict[str, Any]:
    staff = teacher_writer(request, context, tenant_id)
    canonical = _validated_payload(data.payload)
    with auth_engine(request).begin() as conn:
        candidate, _ = _owned_candidate(conn, staff, tenant_id, candidate_id)
        if candidate.status != "proposed":
            raise decided_already()
        updated = store.set_candidate_payload(
            conn, staff.tenant_id, candidate_id, canonical
        )
        if updated is None:
            raise decided_already()
    return candidate_view(updated, include_answer_key=True)


@router.get("/ai/settings")
def read_ai_settings(
    tenant_id: UUID,
    request: Request,
    context: Annotated[tuple[Staff, str], Depends(permission_context)],
) -> dict[str, Any]:
    staff = admin_reader(tenant_id, context[0])
    with auth_engine(request).connect() as conn:
        stored = store.ai_settings(conn, staff.tenant_id)
        used = store.used_today(conn, staff.tenant_id)
    return settings_view(request.app.state, stored, used)


@router.put("/ai/settings")
def write_ai_settings(
    tenant_id: UUID,
    data: SettingsInput,
    request: Request,
    context: Annotated[tuple[Staff, str], Depends(permission_context)],
) -> dict[str, Any]:
    staff = admin_writer(request, context, tenant_id)
    try:
        provider = settings.normalize_provider(data.provider)
        quota = settings.normalize_quota(data.daily_job_quota)
    except settings.InvalidSettings as error:
        raise invalid_settings(str(error)) from None
    choice = settings.Choice(provider=provider, daily_job_quota=quota)
    correlation = uuid4()
    with auth_engine(request).begin() as conn:
        saved = store.save_ai_settings(
            conn, staff.tenant_id, provider, quota, staff.user_id
        )
        used = store.used_today(conn, staff.tenant_id)
        insert_audit_event(
            conn,
            staff.tenant_id,
            staff.user_id,
            "ai.settings",
            "ai_settings",
            staff.tenant_id,
            "success",
            correlation,
            {
                "provider": provider or settings.INHERIT,
                "daily_job_quota": quota,
                "effective_provider": settings.effective_provider(
                    choice, request.app.state
                ),
                "effective_quota": settings.effective_quota(choice, request.app.state),
            },
        )
    return settings_view(request.app.state, saved, used)
