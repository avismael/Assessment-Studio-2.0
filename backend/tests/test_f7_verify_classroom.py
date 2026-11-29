"""Independent F7 probe: Classroom disabled default, preview/confirm, T12.

Covers S2 (INT-01) and T12. Requires TEST_DATABASE_URL.
"""

import logging
from os import environ
from pathlib import Path
from typing import Any
from uuid import uuid4

import pytest
from alembic import command
from alembic.config import Config
from fastapi.testclient import TestClient
from sqlalchemy import create_engine, text

from app.integrations.classroom import build_provider
from app.main import create_app

API = "/api/v1"
ORIGIN = "https://demo.example.test"
PASSWORD = "synthetic probe credential"
COURSE = "course-math-7a"
OWNED = "task-own-1"
FOREIGN = "task-foreign-1"


@pytest.fixture(scope="module")
def world():
    url = environ.get("TEST_DATABASE_URL")
    if not url:
        pytest.skip("Set TEST_DATABASE_URL to a disposable PostgreSQL database")
    from app.auth.domain import hash_password

    schema = f"f7class_{uuid4().hex}"
    admin = create_engine(url, hide_parameters=True)
    engine = create_engine(
        url, hide_parameters=True, connect_args={"options": f"-csearch_path={schema}"}
    )
    with admin.begin() as conn:
        conn.exec_driver_sql(f"CREATE SCHEMA {schema}")
    ids = {
        name: uuid4()
        for name in (
            "north",
            "south",
            "teacher",
            "teacher2",
            "admin",
            "south_admin",
            "subject",
            "group",
            "group2",
            "assessment",
            "assessment2",
            "version",
            "version2",
            "assignment",
            "assignment2",
        )
    }
    try:
        config = Config(str(Path(__file__).resolve().parents[1] / "alembic.ini"))
        with engine.begin() as conn:
            config.attributes["connection"] = conn
            command.upgrade(config, "head")
            conn.execute(
                text(
                    "INSERT INTO tenants (id, slug, name) VALUES "
                    "(:north, 'probe-north', 'North'), (:south, 'probe-south', 'South')"
                ),
                ids,
            )
            for key, email in (
                ("teacher", "teacher@probe.test"),
                ("teacher2", "teacher2@probe.test"),
                ("admin", "admin@probe.test"),
                ("south_admin", "south@probe.test"),
            ):
                conn.execute(
                    text(
                        "INSERT INTO users (id, email_normalized, password_hash) "
                        "VALUES (:id, :email, :hash)"
                    ),
                    {"id": ids[key], "email": email, "hash": hash_password(PASSWORD)},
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
                text(
                    "INSERT INTO subjects (id, tenant_id, code, name) "
                    "VALUES (:subject, :north, 'MATH', 'Matemática')"
                ),
                ids,
            )
            conn.execute(
                text(
                    "INSERT INTO groups (id, tenant_id, subject_id, owner_user_id, "
                    "school_year, grade, section) VALUES "
                    "(:group, :north, :subject, :teacher, 2026, '7', 'A'), "
                    "(:group2, :north, :subject, :teacher2, 2026, '8', 'B')"
                ),
                ids,
            )
            conn.execute(
                text(
                    "INSERT INTO assessments (id, tenant_id, subject_id, owner_user_id, "
                    "name) VALUES (:assessment, :north, :subject, :teacher, 'Probe A'), "
                    "(:assessment2, :north, :subject, :teacher2, 'Probe B')"
                ),
                ids,
            )
            conn.execute(
                text(
                    "INSERT INTO exam_versions (id, tenant_id, assessment_id, version, "
                    "status, blueprint, feedback_policy, published_at) VALUES "
                    "(:version, :north, :assessment, 1, 'published', '{}'::jsonb, "
                    "'{}'::jsonb, now()), (:version2, :north, :assessment2, 1, "
                    "'published', '{}'::jsonb, '{}'::jsonb, now())"
                ),
                ids,
            )
            conn.execute(
                text(
                    "INSERT INTO assignments (id, tenant_id, group_id, exam_version_id, "
                    "code, starts_at, ends_at, duration_seconds, max_attempts, policy) "
                    "VALUES (:assignment, :north, :group, :version, 'PROBE1', now(), "
                    "now() + interval '2 hours', 3600, 1, '{}'::jsonb), "
                    "(:assignment2, :north, :group2, :version2, 'PROBE2', now(), "
                    "now() + interval '2 hours', 3600, 1, '{}'::jsonb)"
                ),
                ids,
            )
    finally:
        pass
    yield engine, ids
    engine.dispose()
    with admin.begin() as conn:
        conn.exec_driver_sql(f"DROP SCHEMA {schema} CASCADE")
    admin.dispose()


def login(engine, provider: Any, ids, who: str):
    """Build the app with the state the lifespan normally installs."""
    from app.auth.domain import hash_password

    app = create_app(
        auth_engine=engine, auth_origin=ORIGIN, classroom_provider=provider
    )
    app.state.auth_engine = engine
    app.state.auth_origin = ORIGIN
    app.state.dummy_hash = hash_password(PASSWORD)
    client = TestClient(app, base_url=ORIGIN)
    tenant = "south" if who == "south_admin" else "north"
    response = client.post(
        f"{API}/auth/login",
        headers={"Origin": ORIGIN},
        json={
            "email": f"{who}@probe.test",
            "password": PASSWORD,
            "tenant_id": str(ids[tenant]),
        },
    )
    assert response.status_code == 200, response.text
    return client, response.json()["csrf_token"], app


def headers(csrf: str, tenant_id: Any) -> dict[str, str]:
    return {"Origin": ORIGIN, "X-CSRF-Token": csrf, "X-Tenant-ID": str(tenant_id)}


def test_disabled_provider_is_the_default():
    assert build_provider({}).name == "disabled"
    assert build_provider({}).configured is False
    assert build_provider({"CLASSROOM_PROVIDER": "synthetic"}).name == "synthetic"
    for value in ("", "oauth", "google", "disabled", "  OAuth  "):
        provider = build_provider({"CLASSROOM_PROVIDER": value})
        assert provider.name == "disabled", value
        assert provider.configured is False, value


def test_status_and_publish_refuse_while_disabled(world):
    from app.integrations.classroom.disabled import DisabledClassroomProvider

    engine, ids = world
    client, csrf, app = login(engine, DisabledClassroomProvider(), ids, "admin")
    status = client.get(
        f"{API}/tenants/{ids['north']}/classroom/status",
        headers=headers(csrf, ids["north"]),
    )
    assert status.status_code == 200
    assert status.json()["configured"] is False
    assert status.json()["provider"] == "disabled"
    assert status.json()["reason"]

    publish = client.post(
        f"{API}/tenants/{ids['north']}/classroom/publish",
        headers=headers(csrf, ids["north"]),
        json={"assignment_id": str(ids["assignment"]), "course_id": COURSE},
    )
    assert publish.status_code == 409
    body = publish.json()
    assert body["code"] == "provider_disabled"
    assert body["alternative"] == "manual_export"
    assert "autorizaci" in body["message"]


def test_status_is_admin_only(world):
    from app.integrations.classroom.disabled import DisabledClassroomProvider

    engine, ids = world
    client, csrf, _ = login(engine, DisabledClassroomProvider(), ids, "teacher")
    response = client.get(
        f"{API}/tenants/{ids['north']}/classroom/status",
        headers=headers(csrf, ids["north"]),
    )
    assert response.status_code == 403
    assert response.json()["code"] == "permission_denied"


def test_status_reports_enabled_provider_truthfully(world):
    from app.integrations.classroom.synthetic import SyntheticClassroomProvider

    engine, ids = world
    client, csrf, _ = login(engine, SyntheticClassroomProvider(), ids, "admin")
    response = client.get(
        f"{API}/tenants/{ids['north']}/classroom/status",
        headers=headers(csrf, ids["north"]),
    )
    assert response.status_code == 200
    assert response.json()["configured"] is True
    assert response.json()["provider"] == "synthetic"
    assert "sólo para pruebas" in response.json()["reason"]


def test_cross_tenant_is_404_and_csrf_is_enforced(world):
    from app.integrations.classroom.synthetic import SyntheticClassroomProvider

    engine, ids = world
    provider = SyntheticClassroomProvider()
    client, csrf, _ = login(engine, provider, ids, "teacher")
    cross = client.get(
        f"{API}/tenants/{ids['south']}/classroom/status",
        headers=headers(csrf, ids["south"]),
    )
    assert cross.status_code == 404
    assert cross.json()["code"] == "tenant_not_found"

    no_csrf = client.post(
        f"{API}/tenants/{ids['north']}/classroom/publish",
        headers={"Origin": ORIGIN},
        json={"assignment_id": str(ids["assignment"]), "course_id": COURSE},
    )
    assert no_csrf.status_code == 403
    assert no_csrf.json()["code"] in {"invalid_csrf", "missing_csrf"}
    assert provider.published == []

    bad_origin = client.post(
        f"{API}/tenants/{ids['north']}/classroom/publish",
        headers={**headers(csrf, ids["north"]), "Origin": "https://evil.example"},
        json={"assignment_id": str(ids["assignment"]), "course_id": COURSE},
    )
    assert bad_origin.status_code == 403


def test_foreign_teacher_cannot_touch_other_assignment(world):
    from app.integrations.classroom.synthetic import SyntheticClassroomProvider

    engine, ids = world
    provider = SyntheticClassroomProvider()
    client, csrf, _ = login(engine, provider, ids, "teacher")
    response = client.post(
        f"{API}/tenants/{ids['north']}/classroom/publish",
        headers=headers(csrf, ids["north"]),
        json={"assignment_id": str(ids["assignment2"]), "course_id": COURSE},
    )
    assert response.status_code == 404
    assert response.json()["code"] == "assignment_not_found"


def test_t12_never_calls_the_provider(world, caplog):
    from app.integrations.classroom.synthetic import SyntheticClassroomProvider

    engine, ids = world
    provider = SyntheticClassroomProvider()
    client, csrf, _ = login(engine, provider, ids, "teacher")
    caplog.set_level(logging.DEBUG)
    bodies = [
        client.get(
            f"{API}/tenants/{ids['north']}/classroom/status",
            headers=headers(csrf, ids["north"]),
        ).text
    ]
    response = client.post(
        f"{API}/tenants/{ids['north']}/classroom/publish",
        headers=headers(csrf, ids["north"]),
        json={
            "assignment_id": str(ids["assignment"]),
            "course_id": COURSE,
            "task_id": FOREIGN,
        },
    )
    assert response.status_code == 409
    assert response.json()["code"] == "task_not_owned"
    assert response.json()["alternative"] == "manual_export"
    assert provider.published == []
    assert provider.attempted == []

    grades = client.post(
        f"{API}/tenants/{ids['north']}/classroom/grades",
        headers=headers(csrf, ids["north"]),
        json={
            "assignment_id": str(ids["assignment"]),
            "course_id": COURSE,
            "task_id": FOREIGN,
            "grades": [{"student_external_id": "00123", "points": 5, "max_points": 10}],
            "confirm": True,
        },
    )
    assert grades.status_code == 409
    assert grades.json()["code"] == "task_not_owned"
    assert provider.grade_pushes == []
    bodies += [response.text, grades.text]
    for forbidden in ("access_token", "client_secret", "refresh_token", "Bearer", csrf):
        assert forbidden not in "".join(bodies)
    logged = " ".join(record.getMessage() for record in caplog.records)
    for forbidden in ("access_token", "client_secret", PASSWORD, csrf):
        assert forbidden not in logged


def test_preview_is_single_use_and_confirm_publishes_once(world):
    from app.integrations.classroom.synthetic import SyntheticClassroomProvider

    engine, ids = world
    provider = SyntheticClassroomProvider()
    client, csrf, _ = login(engine, provider, ids, "teacher")
    preview = client.post(
        f"{API}/tenants/{ids['north']}/classroom/publish",
        headers=headers(csrf, ids["north"]),
        json={
            "assignment_id": str(ids["assignment"]),
            "course_id": COURSE,
            "task_id": OWNED,
        },
    )
    assert preview.status_code == 200
    body = preview.json()
    for field in (
        "job_id",
        "status",
        "provider",
        "course",
        "task",
        "assignment",
        "alternative",
        "expires_in_seconds",
        "confirm",
    ):
        assert field in body, field
    assert body["status"] == "preview"
    assert body["course"]["id"] == COURSE
    assert body["course"]["name"] and body["course"]["state"]
    assert body["task"]["title"]
    assert body["assignment"]["code"] == "PROBE1"
    assert body["task"]["id"] == OWNED
    assert body["assignment"]["id"] == str(ids["assignment"])
    assert provider.published == []

    confirmed = client.post(
        f"{API}/tenants/{ids['north']}/classroom/publish/{body['job_id']}/confirm",
        headers=headers(csrf, ids["north"]),
    )
    assert confirmed.status_code == 200
    published = confirmed.json()
    assert published["status"] == "published"
    assert published["applied"] is True
    assert published["reference"].startswith("synthetic:publish:")
    # Every field `frontend/src/f7/client.ts` normalizes must exist.
    for field in (
        "job_id",
        "status",
        "provider",
        "reference",
        "published_at",
        "course",
        "task",
        "assignment",
        "alternative",
    ):
        assert field in published, field
    assert published["job_id"] == body["job_id"]
    assert published["course"]["id"] == COURSE
    assert published["course"]["name"]
    assert published["task"]["title"]
    assert published["assignment"]["code"] == "PROBE1"
    assert len(provider.published) == 1

    replay = client.post(
        f"{API}/tenants/{ids['north']}/classroom/publish/{body['job_id']}/confirm",
        headers=headers(csrf, ids["north"]),
    )
    assert replay.status_code == 404
    assert replay.json()["code"] == "preview_not_found"
    assert len(provider.published) == 1

    unknown_course = client.post(
        f"{API}/tenants/{ids['north']}/classroom/publish",
        headers=headers(csrf, ids["north"]),
        json={"assignment_id": str(ids["assignment"]), "course_id": "course-missing"},
    )
    assert unknown_course.status_code == 404
    assert unknown_course.json()["code"] == "course_not_found"

    missing_course = client.post(
        f"{API}/tenants/{ids['north']}/classroom/publish",
        headers=headers(csrf, ids["north"]),
        json={"assignment_id": str(ids["assignment"])},
    )
    assert missing_course.status_code == 422

    extra_field = client.post(
        f"{API}/tenants/{ids['north']}/classroom/publish",
        headers=headers(csrf, ids["north"]),
        json={
            "assignment_id": str(ids["assignment"]),
            "course_id": COURSE,
            "access_token": "should-be-rejected",
        },
    )
    assert extra_field.status_code == 422

    unknown_job = client.post(
        f"{API}/tenants/{ids['north']}/classroom/publish/{uuid4()}/confirm",
        headers=headers(csrf, ids["north"]),
    )
    assert unknown_job.status_code == 404
    assert unknown_job.json()["code"] == "preview_not_found"


def test_preview_belongs_to_its_actor(world):
    from app.integrations.classroom.synthetic import SyntheticClassroomProvider

    engine, ids = world
    provider = SyntheticClassroomProvider()
    owner, owner_csrf, app = login(engine, provider, ids, "teacher")
    preview = owner.post(
        f"{API}/tenants/{ids['north']}/classroom/publish",
        headers=headers(owner_csrf, ids["north"]),
        json={"assignment_id": str(ids["assignment"]), "course_id": COURSE},
    )
    job_id = preview.json()["job_id"]
    other = TestClient(app, base_url=ORIGIN)
    login_response = other.post(
        f"{API}/auth/login",
        headers={"Origin": ORIGIN},
        json={
            "email": "teacher2@probe.test",
            "password": PASSWORD,
            "tenant_id": str(ids["north"]),
        },
    )
    other_csrf = login_response.json()["csrf_token"]
    stolen = other.post(
        f"{API}/tenants/{ids['north']}/classroom/publish/{job_id}/confirm",
        headers=headers(other_csrf, ids["north"]),
    )
    assert stolen.status_code == 404
    assert provider.published == []


def test_grades_need_confirmation_and_are_validated(world):
    from app.integrations.classroom.synthetic import SyntheticClassroomProvider

    engine, ids = world
    provider = SyntheticClassroomProvider()
    client, csrf, _ = login(engine, provider, ids, "teacher")
    payload = {
        "assignment_id": str(ids["assignment"]),
        "course_id": COURSE,
        "task_id": OWNED,
        "grades": [{"student_external_id": "00123", "points": 7, "max_points": 10}],
    }
    unconfirmed = client.post(
        f"{API}/tenants/{ids['north']}/classroom/grades",
        headers=headers(csrf, ids["north"]),
        json=payload,
    )
    assert unconfirmed.status_code == 409
    assert unconfirmed.json()["code"] == "confirmation_required"
    duplicate = client.post(
        f"{API}/tenants/{ids['north']}/classroom/grades",
        headers=headers(csrf, ids["north"]),
        json={
            **payload,
            "confirm": True,
            "grades": [
                {"student_external_id": "00123", "points": 7, "max_points": 10},
                {"student_external_id": "00123", "points": 8, "max_points": 10},
            ],
        },
    )
    assert duplicate.status_code == 422
    assert duplicate.json()["code"] == "invalid_grades"
    over_max = client.post(
        f"{API}/tenants/{ids['north']}/classroom/grades",
        headers=headers(csrf, ids["north"]),
        json={
            **payload,
            "confirm": True,
            "grades": [
                {"student_external_id": "00123", "points": 11, "max_points": 10}
            ],
        },
    )
    assert over_max.status_code == 422
    assert over_max.json()["code"] == "invalid_grades"
    empty = client.post(
        f"{API}/tenants/{ids['north']}/classroom/grades",
        headers=headers(csrf, ids["north"]),
        json={**payload, "confirm": True, "grades": []},
    )
    assert empty.status_code == 422
    assert provider.grade_pushes == []
