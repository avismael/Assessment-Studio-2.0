from collections.abc import Mapping
from contextlib import asynccontextmanager
from os import environ

from fastapi import FastAPI
from sqlalchemy import create_engine
from sqlalchemy.engine import Engine, make_url
from sqlalchemy.exc import ArgumentError

from app.academics.api import router as academics_router
from app.ai.api import router as ai_router
from app.ai.providers import provider_from_env
from app.analytics.api import router as analytics_router
from app.assessments.api import router as assessments_router
from app.attempts.api import router as attempts_router
from app.auth.api import router as staff_router
from app.auth.domain import fresh_token, hash_password
from app.gradebook.api import router as gradebook_router
from app.grading.api import router as grading_router
from app.health import router as health_router
from app.hybrid.api import router as hybrid_router
from app.integrations.classroom import build_provider
from app.integrations.classroom.api import PreviewStore
from app.integrations.classroom.api import router as classroom_router
from app.integrations.classroom.provider import ClassroomProvider
from app.library.api import router as library_router
from app.observability import install_security_headers, ready_router
from app.observability.logging import install as install_observability
from app.observability.metrics import Metrics
from app.observability.metrics import router as metrics_router
from app.questions.api import router as questions_router
from app.support.api import router as support_router
from app.support.api import ws_router as support_ws_router
from app.support.hub import Hub
from app.tenancy.api import router as tenancy_router

PRODUCTION = frozenset({"production", "prod"})


def configured_timeout() -> float:
    try:
        return max(0.001, float(environ.get("AI_JOB_TIMEOUT_SECONDS", "5")))
    except ValueError:
        return 5.0


def configured_quota() -> int:
    try:
        return max(0, int(environ.get("AI_DAILY_JOB_QUOTA", "50")))
    except ValueError:
        return 50


def flag_enabled(value: str) -> bool:
    """Fail closed: anything that is not an explicit off value counts as on."""

    return value.strip().lower() not in {"", "0", "false", "no", "off"}


def production_problems(configuration: Mapping[str, str]) -> list[str]:
    """Every reason ``APP_ENV=production`` must refuse to start, in one list.

    TLS terminates at the operator's proxy, so an HTTP ``AUTH_ORIGIN`` would
    also break the ``__Host-`` cookies: it is invalid by design. The demo
    camera and evidence flags belong to synthetic pilots only.
    """

    if configuration.get("APP_ENV", "development").strip().lower() not in PRODUCTION:
        return []
    problems: list[str] = []
    origin = configuration.get("AUTH_ORIGIN", "").strip()
    if not origin:
        problems.append("AUTH_ORIGIN is required in production")
    elif not origin.lower().startswith("https://"):
        problems.append("AUTH_ORIGIN must use https in production")
    if not configuration.get("DATABASE_URL", "").strip():
        problems.append("DATABASE_URL is required in production")
    for flag in ("CAMERA_ENABLED", "EVIDENCE_ENABLED"):
        if flag_enabled(configuration.get(flag, "")):
            problems.append(f"{flag} must be false in production")
    return problems


def configured_staff_engine(configured_url: str | None) -> Engine | None:
    if not configured_url:
        return None
    try:
        url = make_url(configured_url)
        if url.drivername == "postgresql+psycopg":
            return create_engine(
                url,
                pool_pre_ping=True,
                hide_parameters=True,
                connect_args={"connect_timeout": 5},
            )
    except ArgumentError, ValueError:
        pass
    # An invalid staff configuration must not prevent process liveness.
    return None


def create_app(
    *,
    auth_engine: Engine | None = None,
    auth_origin: str | None = None,
    classroom_provider: ClassroomProvider | None = None,
) -> FastAPI:
    problems = production_problems(environ)
    if problems:
        raise RuntimeError(
            "Unsafe configuration for APP_ENV="
            f"{environ.get('APP_ENV', '')}: " + "; ".join(problems)
        )

    @asynccontextmanager
    async def lifespan(app: FastAPI):
        owned_engine = (
            configured_staff_engine(environ.get("DATABASE_URL"))
            if auth_engine is None
            else None
        )
        try:
            app.state.auth_engine = (
                auth_engine if auth_engine is not None else owned_engine
            )
            app.state.auth_origin = auth_origin or environ.get("AUTH_ORIGIN")
            app.state.dummy_hash = (
                hash_password(fresh_token())
                if app.state.auth_engine is not None
                else None
            )
            yield
        finally:
            if owned_engine is not None:
                owned_engine.dispose()

    app = FastAPI(title="Assessment Studio 2.0", version="0.1.0", lifespan=lifespan)
    app.state.metrics = Metrics()
    install_observability(app)
    # Registered last so it stays outermost: the headers also cover the error
    # responses built by the log middleware.
    install_security_headers(app)
    app.state.auth_engine = None
    app.state.auth_origin = None
    app.state.support_hub = Hub()
    app.state.classroom_provider = (
        classroom_provider if classroom_provider is not None else build_provider()
    )
    app.state.classroom_jobs = PreviewStore()
    app.state.ai_provider = provider_from_env()
    app.state.ai_providers = {}
    app.state.ai_timeout_seconds = configured_timeout()
    app.state.ai_daily_job_quota = configured_quota()
    app.include_router(health_router)
    app.include_router(ready_router)
    app.include_router(metrics_router)
    app.include_router(staff_router)
    app.include_router(academics_router)
    app.include_router(ai_router)
    app.include_router(analytics_router)
    app.include_router(assessments_router)
    app.include_router(attempts_router)
    app.include_router(classroom_router)
    app.include_router(grading_router)
    app.include_router(gradebook_router)
    app.include_router(hybrid_router)
    app.include_router(library_router)
    app.include_router(questions_router)
    app.include_router(support_router)
    app.include_router(support_ws_router)
    app.include_router(tenancy_router)
    return app


app = create_app()
