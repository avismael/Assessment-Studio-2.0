"""Classroom adapter: disabled default, preview/confirm, T12 and permissions."""

import json
import logging
from contextlib import ExitStack
from dataclasses import dataclass
from os import environ
from pathlib import Path
from time import monotonic
from typing import Any
from uuid import uuid4

import pytest
from alembic import command
from alembic.config import Config
from fastapi.testclient import TestClient
from sqlalchemy import create_engine, text

API = "/api/v1"
ORIGIN = "https://demo.example.test"
PASSWORD = "synthetic test credential"
COURSE = "course-math-7a"
OWNED_TASK = "task-own-1"
FOREIGN_TASK = "task-foreign-1"


@dataclass
class Scenario:
    app: Any
    ids: dict
    emails: dict


@pytest.fixture(scope="module")
def scenario():
    url = environ.get("TEST_DATABASE_URL")
    if not url:
        pytest.skip("Set TEST_DATABASE_URL to a disposable PostgreSQL database")
    from app.auth.domain import hash_password
    from app.main import create_app

    schema = f"classroom_api_{uuid4().hex}"
    admin_engine = create_engine(url, hide_parameters=True)
    engine = create_engine(
        url, hide_parameters=True, connect_args={"options": f"-csearch_path={schema}"}
    )
    with admin_engine.begin() as conn:
        conn.exec_driver_sql(f"CREATE SCHEMA {schema}")
    try:
        config = Config(str(Path(__file__).resolve().parents[1] / "alembic.ini"))
        with engine.begin() as conn:
            config.attributes["connection"] = conn
            command.upgrade(config, "head")
            ids = {
                name: uuid4()
                for name in (
                    "north",
                    "south",
                    "teacher",
                    "teacher2",
                    "admin",
                    "south_admin",
                    "math",
                    "math_south",
                    "group_teacher",
                    "group_teacher2",
                    "assessment",
                    "assessment_teacher2",
                    "version",
                    "version_teacher2",
                    "assignment",
                    "assignment_teacher2",
                )
            }
            emails = {
                "teacher": "teacher@example.test",
                "teacher2": "teacher2@example.test",
                "admin": "admin@example.test",
                "south_admin": "south@example.test",
            }
            conn.execute(
                text("""
                    INSERT INTO tenants (id, slug, name) VALUES
                        (:north, 'north-classroom', 'Synthetic North'),
                        (:south, 'south-classroom', 'Synthetic South')
                """),
                ids,
            )
            for key, email in emails.items():
                conn.execute(
                    text(
                        "INSERT INTO users (id, email_normalized, password_hash) "
                        "VALUES (:id, :email, :password)"
                    ),
                    {
                        "id": ids[key],
                        "email": email,
                        "password": hash_password(PASSWORD),
                    },
                )
            for key, tenant, role in (
                ("teacher", "north", "teacher"),
                ("teacher2", "north", "teacher"),
                ("admin", "north", "admin"),
                ("south_admin", "south", "admin"),
            ):
                conn.execute(
                    text(
                        "INSERT INTO memberships (id, tenant_id, user_id, role) "
                        "VALUES (gen_random_uuid(), :tenant, :user, :role)"
                    ),
                    {"tenant": ids[tenant], "user": ids[key], "role": role},
                )
            conn.execute(
                text("""
                    INSERT INTO subjects (id, tenant_id, code, name) VALUES
                        (:math, :north, 'MATH', 'Mathematics'),
                        (:math_south, :south, 'MATH', 'Mathematics')
                """),
                ids,
            )
            conn.execute(
                text("""
                    INSERT INTO groups
                        (id, tenant_id, subject_id, owner_user_id, school_year,
                         grade, section) VALUES
                        (:group_teacher, :north, :math, :teacher, 2026, '7', 'A'),
                        (:group_teacher2, :north, :math, :teacher2, 2026, '8',
                         'B')
                """),
                ids,
            )
            conn.execute(
                text("""
                    INSERT INTO assessments
                        (id, tenant_id, subject_id, owner_user_id, name) VALUES
                        (:assessment, :north, :math, :teacher,
                         'Diagnóstico de matemática'),
                        (:assessment_teacher2, :north, :math, :teacher2,
                         'Diagnóstico de ciencia')
                """),
                ids,
            )
            conn.execute(
                text("""
                    INSERT INTO exam_versions
                        (id, tenant_id, assessment_id, version, status,
                         blueprint, feedback_policy, published_at) VALUES
                        (:version, :north, :assessment, 1, 'published',
                         '{}'::jsonb, '{}'::jsonb, now()),
                        (:version_teacher2, :north, :assessment_teacher2, 1,
                         'published', '{}'::jsonb, '{}'::jsonb, now())
                """),
                ids,
            )
            conn.execute(
                text("""
                    INSERT INTO assignments
                        (id, tenant_id, group_id, exam_version_id, code,
                         starts_at, ends_at, duration_seconds, max_attempts,
                         policy) VALUES
                        (:assignment, :north, :group_teacher, :version,
                         'CLASS01', now(), now() + interval '2 hours', 3600, 1,
                         '{}'::jsonb),
                        (:assignment_teacher2, :north, :group_teacher2,
                         :version_teacher2, 'CLASS02', now(),
                         now() + interval '2 hours', 3600, 1, '{}'::jsonb)
                """),
                ids,
            )
        app = create_app(auth_engine=engine, auth_origin=ORIGIN)
        yield Scenario(app=app, ids=ids, emails=emails)
    finally:
        engine.dispose()
        with admin_engine.begin() as conn:
            conn.exec_driver_sql(f"DROP SCHEMA {schema} CASCADE")
        admin_engine.dispose()


@pytest.fixture(autouse=True)
def disabled_provider(scenario):
    from app.integrations.classroom.disabled import DisabledClassroomProvider

    scenario.app.state.classroom_provider = DisabledClassroomProvider()
    yield


@pytest.fixture(scope="module")
def clients(scenario):
    stack = ExitStack()
    cache: dict[str, tuple[TestClient, str]] = {}
    try:
        for key in ("teacher", "teacher2", "admin", "south_admin"):
            client = stack.enter_context(TestClient(scenario.app, base_url=ORIGIN))
            tenant = "south" if key == "south_admin" else "north"
            response = client.post(
                f"{API}/auth/login",
                json={
                    "email": scenario.emails[key],
                    "password": PASSWORD,
                    "tenant_id": str(scenario.ids[tenant]),
                },
                headers={"Origin": ORIGIN},
            )
            assert response.status_code == 200, response.text
            cache[key] = (client, response.json()["csrf_token"])
        yield cache
    finally:
        stack.close()


def as_role(clients, role: str) -> tuple[TestClient, dict[str, str], dict[str, str]]:
    client, csrf = clients[role]

    return client, {"Origin": ORIGIN, "X-CSRF-Token": csrf}, {"X-CSRF-Token": csrf}


def use_synthetic(scenario):
    from app.integrations.classroom.synthetic import SyntheticClassroomProvider

    provider = SyntheticClassroomProvider()
    scenario.app.state.classroom_provider = provider
    return provider


def test_status_defaults_to_disabled_and_is_admin_only(scenario, clients) -> None:
    admin, _, _ = as_role(clients, "admin")
    response = admin.get(f"{API}/tenants/{scenario.ids['north']}/classroom/status")
    assert response.status_code == 200
    assert response.json()["configured"] is False
    assert response.json()["provider"] == "disabled"
    assert response.json()["reason"]

    teacher, _, _ = as_role(clients, "teacher")
    denied = teacher.get(f"{API}/tenants/{scenario.ids['north']}/classroom/status")
    assert denied.status_code == 403
    assert denied.json()["code"] == "permission_denied"

    southern, _, _ = as_role(clients, "south_admin")
    missing = southern.get(f"{API}/tenants/{scenario.ids['north']}/classroom/status")
    assert missing.status_code == 404
    assert missing.json()["code"] == "tenant_not_found"


def test_publish_is_disabled_by_default_with_a_spanish_message(
    scenario, clients
) -> None:
    teacher, headers, _ = as_role(clients, "teacher")
    response = teacher.post(
        f"{API}/tenants/{scenario.ids['north']}/classroom/publish",
        json={
            "assignment_id": str(scenario.ids["assignment"]),
            "course_id": COURSE,
        },
        headers=headers,
    )
    assert response.status_code == 409
    body = response.json()
    assert body["code"] == "provider_disabled"
    assert body["alternative"] == "manual_export"
    assert "Classroom" in body["message"]
    assert "exportación manual" in body["message"]


def test_disabled_provider_cannot_confirm_a_job(scenario, clients) -> None:
    teacher, headers, _ = as_role(clients, "teacher")
    response = teacher.post(
        f"{API}/tenants/{scenario.ids['north']}/classroom/publish/{uuid4()}/confirm",
        headers=headers,
    )
    assert response.status_code == 409
    assert response.json()["code"] == "provider_disabled"
    assert response.json()["alternative"] == "manual_export"


def test_preview_never_publishes_and_confirm_applies(scenario, clients) -> None:
    provider = use_synthetic(scenario)
    teacher, headers, _ = as_role(clients, "teacher")
    preview = teacher.post(
        f"{API}/tenants/{scenario.ids['north']}/classroom/publish",
        json={
            "assignment_id": str(scenario.ids["assignment"]),
            "course_id": COURSE,
            "task_id": OWNED_TASK,
        },
        headers=headers,
    )
    assert preview.status_code == 200
    body = preview.json()
    assert body["status"] == "preview"
    assert body["provider"] == "synthetic"
    assert body["course"]["id"] == COURSE
    assert body["task"]["id"] == OWNED_TASK
    assert body["assignment"]["code"] == "CLASS01"
    assert body["alternative"] == "manual_export"
    job_id = body["job_id"]
    assert provider.published == []

    confirmed = teacher.post(
        f"{API}/tenants/{scenario.ids['north']}/classroom/publish/{job_id}/confirm",
        headers=headers,
    )
    assert confirmed.status_code == 200
    applied = confirmed.json()
    assert applied["status"] == "published"
    assert applied["job_id"] == job_id
    assert len(provider.published) == 1
    assert applied["reference"] == provider.published[0]

    repeated = teacher.post(
        f"{API}/tenants/{scenario.ids['north']}/classroom/publish/{job_id}/confirm",
        headers=headers,
    )
    assert repeated.status_code == 404
    assert repeated.json()["code"] == "preview_not_found"


def test_confirming_an_unknown_preview_is_not_found(scenario, clients) -> None:
    use_synthetic(scenario)
    teacher, headers, _ = as_role(clients, "teacher")
    response = teacher.post(
        f"{API}/tenants/{scenario.ids['north']}/classroom/publish/{uuid4()}/confirm",
        headers=headers,
    )
    assert response.status_code == 404
    assert response.json()["code"] == "preview_not_found"


def test_t12_foreign_task_is_rejected_with_manual_export(scenario, clients) -> None:
    provider = use_synthetic(scenario)
    teacher, headers, _ = as_role(clients, "teacher")
    response = teacher.post(
        f"{API}/tenants/{scenario.ids['north']}/classroom/publish",
        json={
            "assignment_id": str(scenario.ids["assignment"]),
            "course_id": COURSE,
            "task_id": FOREIGN_TASK,
        },
        headers=headers,
    )
    assert response.status_code == 409
    body = response.json()
    assert body["code"] == "task_not_owned"
    assert body["alternative"] == "manual_export"
    assert "otro proyecto" in body["message"]
    assert provider.published == []
    assert provider.attempted == []


def test_t12_unknown_task_is_also_not_owned(scenario, clients) -> None:
    provider = use_synthetic(scenario)
    teacher, headers, _ = as_role(clients, "teacher")
    response = teacher.post(
        f"{API}/tenants/{scenario.ids['north']}/classroom/publish",
        json={
            "assignment_id": str(scenario.ids["assignment"]),
            "course_id": COURSE,
            "task_id": "task-that-does-not-exist",
        },
        headers=headers,
    )
    assert response.status_code == 409
    assert response.json()["code"] == "task_not_owned"
    assert provider.published == []


def test_unknown_course_is_rejected(scenario, clients) -> None:
    use_synthetic(scenario)
    teacher, headers, _ = as_role(clients, "teacher")
    response = teacher.post(
        f"{API}/tenants/{scenario.ids['north']}/classroom/publish",
        json={
            "assignment_id": str(scenario.ids["assignment"]),
            "course_id": "course-nope",
        },
        headers=headers,
    )
    assert response.status_code == 404
    assert response.json()["code"] == "course_not_found"


def test_teacher_cannot_publish_another_teachers_assignment(scenario, clients) -> None:
    use_synthetic(scenario)
    teacher, headers, _ = as_role(clients, "teacher")
    response = teacher.post(
        f"{API}/tenants/{scenario.ids['north']}/classroom/publish",
        json={
            "assignment_id": str(scenario.ids["assignment_teacher2"]),
            "course_id": COURSE,
        },
        headers=headers,
    )
    assert response.status_code == 404
    assert response.json()["code"] == "assignment_not_found"

    southern, southern_headers, _ = as_role(clients, "south_admin")
    cross = southern.post(
        f"{API}/tenants/{scenario.ids['north']}/classroom/publish",
        json={
            "assignment_id": str(scenario.ids["assignment"]),
            "course_id": COURSE,
        },
        headers=southern_headers,
    )
    assert cross.status_code == 404
    assert cross.json()["code"] == "tenant_not_found"


def test_admin_may_publish_any_assignment_and_csrf_is_required(
    scenario, clients
) -> None:
    use_synthetic(scenario)
    admin, headers, _ = as_role(clients, "admin")
    response = admin.post(
        f"{API}/tenants/{scenario.ids['north']}/classroom/publish",
        json={
            "assignment_id": str(scenario.ids["assignment_teacher2"]),
            "course_id": COURSE,
        },
        headers=headers,
    )
    assert response.status_code == 200
    assert response.json()["assignment"]["code"] == "CLASS02"

    rejected = admin.post(
        f"{API}/tenants/{scenario.ids['north']}/classroom/publish",
        json={
            "assignment_id": str(scenario.ids["assignment"]),
            "course_id": COURSE,
        },
        headers={"Origin": ORIGIN},
    )
    assert rejected.status_code == 403
    assert rejected.json()["code"] == "invalid_csrf"


def test_grades_require_an_explicit_confirmation(scenario, clients) -> None:
    provider = use_synthetic(scenario)
    teacher, headers, _ = as_role(clients, "teacher")
    payload = {
        "assignment_id": str(scenario.ids["assignment"]),
        "course_id": COURSE,
        "grades": [
            {"student_external_id": "00123", "points": "7.50", "max_points": "10.00"}
        ],
    }
    response = teacher.post(
        f"{API}/tenants/{scenario.ids['north']}/classroom/grades",
        json=payload,
        headers=headers,
    )
    assert response.status_code == 409
    assert response.json()["code"] == "confirmation_required"
    assert provider.grade_pushes == []

    sent = teacher.post(
        f"{API}/tenants/{scenario.ids['north']}/classroom/grades",
        json={**payload, "confirm": True},
        headers=headers,
    )
    assert sent.status_code == 200
    body = sent.json()
    assert body["status"] == "sent"
    assert body["provider"] == "synthetic"
    assert body["grades"] == 1
    assert len(provider.grade_pushes) == 1


def test_grades_are_disabled_by_default(scenario, clients) -> None:
    teacher, headers, _ = as_role(clients, "teacher")
    response = teacher.post(
        f"{API}/tenants/{scenario.ids['north']}/classroom/grades",
        json={
            "assignment_id": str(scenario.ids["assignment"]),
            "course_id": COURSE,
            "grades": [
                {"student_external_id": "00123", "points": "7.50", "max_points": "10"}
            ],
            "confirm": True,
        },
        headers=headers,
    )
    assert response.status_code == 409
    assert response.json()["code"] == "provider_disabled"
    assert response.json()["alternative"] == "manual_export"


def test_grades_reject_out_of_range_points(scenario, clients) -> None:
    use_synthetic(scenario)
    teacher, headers, _ = as_role(clients, "teacher")
    response = teacher.post(
        f"{API}/tenants/{scenario.ids['north']}/classroom/grades",
        json={
            "assignment_id": str(scenario.ids["assignment"]),
            "course_id": COURSE,
            "grades": [
                {"student_external_id": "00123", "points": "11", "max_points": "10"}
            ],
            "confirm": True,
        },
        headers=headers,
    )
    assert response.status_code == 422
    assert response.json()["code"] == "invalid_grades"


def test_responses_and_logs_never_expose_credentials(scenario, clients) -> None:
    use_synthetic(scenario)
    teacher, headers, _ = as_role(clients, "teacher")
    records: list[logging.LogRecord] = []
    handler = logging.Handler()
    handler.emit = records.append
    logger = logging.getLogger("assessment.access")
    logger.addHandler(handler)
    try:
        preview = teacher.post(
            f"{API}/tenants/{scenario.ids['north']}/classroom/publish",
            json={
                "assignment_id": str(scenario.ids["assignment"]),
                "course_id": COURSE,
                "task_id": OWNED_TASK,
            },
            headers=headers,
        )
    finally:
        logger.removeHandler(handler)
    assert preview.status_code == 200
    serialized = json.dumps(preview.json())
    for forbidden in ("secret", "password", "token", "client_id", "credential"):
        assert forbidden not in serialized.lower()
    lines = [json.loads(record.getMessage()) for record in records]
    assert lines
    for line in lines:
        assert set(line) == {"request_id", "method", "path", "status", "duration_ms"}
        assert "secret" not in json.dumps(line).lower()
        assert COURSE not in json.dumps(line)


def test_publish_rejects_unknown_body_fields(scenario, clients) -> None:
    use_synthetic(scenario)
    teacher, headers, _ = as_role(clients, "teacher")
    response = teacher.post(
        f"{API}/tenants/{scenario.ids['north']}/classroom/publish",
        json={
            "assignment_id": str(scenario.ids["assignment"]),
            "course_id": COURSE,
            "x": 1,
        },
        headers=headers,
    )
    assert response.status_code == 422
    assert response.json()["code"] == "invalid_request"


def test_provider_factory_defaults_to_disabled() -> None:
    from app.integrations.classroom import build_provider

    assert build_provider({}).name == "disabled"
    assert build_provider({"CLASSROOM_PROVIDER": ""}).name == "disabled"
    assert build_provider({"CLASSROOM_PROVIDER": "disabled"}).name == "disabled"
    assert build_provider({"CLASSROOM_PROVIDER": "typo"}).name == "disabled"
    assert build_provider({"CLASSROOM_PROVIDER": "synthetic"}).name == "synthetic"


def test_preview_jobs_expire_and_are_single_use() -> None:
    from app.integrations.classroom.api import PreviewJob, PreviewStore
    from app.integrations.classroom.provider import Course, Preview

    course = Course("course-math-7a", "Matemática 7A", "ACTIVE")
    preview = Preview(course=course, coursework=None, title="t")

    store = PreviewStore()
    job = store.put(
        PreviewJob(
            tenant_id=uuid4(),
            actor_user_id=uuid4(),
            assignment_id=uuid4(),
            assignment_code="CLASS01",
            preview=preview,
            created_at=0.0,
        )
    )
    assert store.take(job.job_id) is None  # older than the TTL
    fresh = store.put(
        PreviewJob(
            tenant_id=uuid4(),
            actor_user_id=uuid4(),
            assignment_id=uuid4(),
            assignment_code="CLASS01",
            preview=preview,
            created_at=monotonic(),
        )
    )
    assert store.take(fresh.job_id) is fresh
    assert store.take(fresh.job_id) is None
