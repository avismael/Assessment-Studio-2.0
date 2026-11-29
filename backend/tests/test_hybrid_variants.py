from contextlib import ExitStack
from datetime import datetime, timedelta, timezone
from os import environ
from pathlib import Path
from uuid import uuid4

import pytest
from alembic import command
from alembic.config import Config
from fastapi.testclient import TestClient
from sqlalchemy import create_engine, text

API = "/api/v1"
ORIGIN = "https://demo.example.test"
PASSWORD = "synthetic test credential"

VARIANT_FIELDS = {"id", "label", "item_count", "created_at"}
VARIANT_DETAIL_FIELDS = {"id", "exam_version_id", "label", "created_at", "items"}
VARIANT_ITEM_FIELDS = {
    "item_id",
    "position",
    "question_version_id",
    "type",
    "max_points",
    "option_order",
}


@pytest.fixture
def scenario():
    url = environ.get("TEST_DATABASE_URL")
    if not url:
        pytest.skip("Set TEST_DATABASE_URL to a disposable PostgreSQL database")

    from app.auth.domain import hash_password
    from app.main import create_app

    schema = f"hybrid_variants_{uuid4().hex}"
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
                    "director",
                    "supervisor",
                    "south_admin",
                    "math",
                    "math_south",
                    "group_teacher",
                    "group_south",
                    "student_one",
                    "student_two",
                    "student_three",
                    "student_four",
                    "student_south",
                )
            }
            emails = {
                "teacher": "teacher@example.test",
                "teacher2": "teacher2@example.test",
                "admin": "admin@example.test",
                "director": "director@example.test",
                "supervisor": "supervisor@example.test",
                "south_admin": "south@example.test",
            }
            conn.execute(
                text(
                    "INSERT INTO tenants (id, slug, name) VALUES "
                    "(:north, 'north', 'Synthetic North'), "
                    "(:south, 'south', 'Synthetic South')"
                ),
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
                ("director", "north", "director"),
                ("supervisor", "north", "supervisor"),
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
                    "INSERT INTO subjects (id, tenant_id, code, name) VALUES "
                    "(:math, :north, 'MATH', 'Mathematics'), "
                    "(:math_south, :south, 'MATH', 'Mathematics')"
                ),
                ids,
            )
            conn.execute(
                text(
                    "INSERT INTO groups "
                    "(id, tenant_id, subject_id, owner_user_id, school_year, "
                    "grade, section) VALUES "
                    "(:group_teacher, :north, :math, :teacher, 2026, '7', 'A'), "
                    "(:group_south, :south, :math_south, :south_admin, "
                    "2026, '7', 'A')"
                ),
                ids,
            )
            conn.execute(
                text(
                    "INSERT INTO students "
                    "(id, tenant_id, external_id, first_name, last_name) VALUES "
                    "(:student_one, :north, '00123', 'Ana', 'Lopez'), "
                    "(:student_two, :north, '00124', 'Beto', 'Ruiz'), "
                    "(:student_three, :north, '00125', 'Carla', 'Sur'), "
                    "(:student_four, :north, '00126', 'Diego', 'Vega'), "
                    "(:student_south, :south, '00123', 'Sofia', 'Sur')"
                ),
                ids,
            )
            conn.execute(
                text(
                    "INSERT INTO enrollments (id, tenant_id, group_id, student_id) "
                    "VALUES "
                    "(gen_random_uuid(), :north, :group_teacher, :student_one), "
                    "(gen_random_uuid(), :north, :group_teacher, :student_two), "
                    "(gen_random_uuid(), :north, :group_teacher, :student_three), "
                    "(gen_random_uuid(), :north, :group_teacher, :student_four), "
                    "(gen_random_uuid(), :south, :group_south, :student_south)"
                ),
                ids,
            )
        app = create_app(auth_engine=engine, auth_origin=ORIGIN)
        yield app, ids, emails, engine
    finally:
        engine.dispose()
        with admin_engine.begin() as conn:
            conn.exec_driver_sql(f"DROP SCHEMA {schema} CASCADE")
        admin_engine.dispose()


def login(client: TestClient, email: str, tenant_id) -> str:
    response = client.post(
        f"{API}/auth/login",
        json={"email": email, "password": PASSWORD, "tenant_id": str(tenant_id)},
        headers={"Origin": ORIGIN},
    )
    assert response.status_code == 200, response.text
    return response.json()["csrf_token"]


def write_headers(csrf: str, **extra: str) -> dict[str, str]:
    return {"Origin": ORIGIN, "X-CSRF-Token": csrf, **extra}


def make_question(
    client: TestClient,
    csrf: str,
    tenant_id,
    subject_id,
    *,
    question_type: str,
    stem: str,
    body: dict,
    answer_key: dict,
    points: str = "10.00",
) -> str:
    response = client.post(
        f"{API}/tenants/{tenant_id}/questions",
        json={
            "subject_id": str(subject_id),
            "type": question_type,
            "stem": stem,
            "points": points,
            "bloom": "apply",
            "difficulty": 3,
            "tags": ["synthetic"],
            "body": body,
            "answer_key": answer_key,
        },
        headers=write_headers(csrf),
    )
    assert response.status_code == 201, response.text
    return response.json()["version_id"]


def make_exam(
    client: TestClient, csrf: str, ids, questions: list[tuple[str, str]]
) -> dict:
    tenant_id = ids["north"]
    now = datetime.now(timezone.utc)
    created = client.post(
        f"{API}/tenants/{tenant_id}/assessments",
        json={"subject_id": str(ids["math"]), "name": "Evaluación sintética"},
        headers=write_headers(csrf),
    )
    assert created.status_code == 201, created.text
    assessment_id = created.json()["id"]
    version = client.post(
        f"{API}/tenants/{tenant_id}/assessments/{assessment_id}/versions",
        json={
            "items": [
                {
                    "question_version_id": version_id,
                    "position": position,
                    "max_points": points,
                }
                for position, (version_id, points) in enumerate(questions)
            ]
        },
        headers=write_headers(csrf),
    )
    assert version.status_code == 201, version.text
    published = client.post(
        f"{API}/tenants/{tenant_id}/assessments/{assessment_id}/versions/1/publish",
        headers=write_headers(csrf),
    )
    assert published.status_code == 200, published.text
    with client.app.state.auth_engine.connect() as conn:
        exam_version = conn.execute(
            text(
                "SELECT id FROM exam_versions "
                "WHERE tenant_id = :tenant AND assessment_id = :assessment"
            ),
            {"tenant": tenant_id, "assessment": assessment_id},
        ).scalar_one()
    assignment = client.post(
        f"{API}/tenants/{tenant_id}/assignments",
        json={
            "group_id": str(ids["group_teacher"]),
            "exam_version_id": str(exam_version),
            "starts_at": (now - timedelta(minutes=5)).isoformat(),
            "ends_at": (now + timedelta(hours=2)).isoformat(),
            "duration_seconds": 3600,
            "max_attempts": 2,
            "policy": {"order": "fixed", "feedback": "score"},
        },
        headers=write_headers(csrf),
    )
    assert assignment.status_code == 201, assignment.text
    return assignment.json()


def choice(stem: str, points: str = "5.00") -> tuple[str, str, dict, dict, str]:
    return (
        "single_choice",
        stem,
        {
            "options": [
                {"id": "a", "text": "Opción A"},
                {"id": "b", "text": "Opción B"},
                {"id": "c", "text": "Opción C"},
                {"id": "d", "text": "Opción D"},
            ]
        },
        {"correct": "a"},
        points,
    )


def build_assignment(client: TestClient, csrf: str, ids) -> tuple[dict, list[str]]:
    specs = [
        choice("Pregunta uno"),
        choice("Pregunta dos"),
        (
            "true_false",
            "Pregunta tres",
            {},
            {"correct": True},
            "5.00",
        ),
    ]
    versions = [
        make_question(
            client,
            csrf,
            ids["north"],
            ids["math"],
            question_type=question_type,
            stem=stem,
            body=body,
            answer_key=answer_key,
            points=points,
        )
        for question_type, stem, body, answer_key, points in specs
    ]
    assignment = make_exam(
        client, csrf, ids, [(version, "5.00") for version in versions]
    )
    return assignment, versions


def create_variants(client: TestClient, csrf: str, tenant_id, assignment_id, labels):
    return client.post(
        f"{API}/tenants/{tenant_id}/assignments/{assignment_id}/variants",
        json={"labels": labels},
        headers=write_headers(csrf),
    )


def variant_detail(client: TestClient, tenant_id, assignment_id, variant_id):
    return client.get(
        f"{API}/tenants/{tenant_id}/assignments/{assignment_id}/variants/{variant_id}"
    )


def test_variants_are_idempotent_deterministic_and_frozen(scenario) -> None:
    app, ids, emails, engine = scenario
    tenant = ids["north"]
    with ExitStack() as stack:
        teacher = stack.enter_context(TestClient(app, base_url=ORIGIN))
        csrf = login(teacher, emails["teacher"], tenant)
        assignment, versions = build_assignment(teacher, csrf, ids)

        created = create_variants(teacher, csrf, tenant, assignment["id"], ["A", "B"])
        assert created.status_code == 201, created.text
        body = created.json()
        assert [variant["label"] for variant in body] == ["A", "B"]
        for variant in body:
            assert set(variant) == VARIANT_FIELDS
            assert variant["item_count"] == 3

        repeated = create_variants(
            teacher, csrf, tenant, assignment["id"], ["A", "B", "C"]
        )
        assert repeated.status_code == 201, repeated.text
        repeated_body = repeated.json()
        assert [variant["label"] for variant in repeated_body] == ["A", "B", "C"]
        assert repeated_body[0]["id"] == body[0]["id"]
        assert repeated_body[1]["id"] == body[1]["id"]
        assert repeated_body[2]["item_count"] == 3

        listing = teacher.get(
            f"{API}/tenants/{tenant}/assignments/{assignment['id']}/variants"
        )
        assert listing.status_code == 200, listing.text
        assert [row["label"] for row in listing.json()] == ["A", "B", "C"]

        detail_a = variant_detail(teacher, tenant, assignment["id"], body[0]["id"])
        assert detail_a.status_code == 200, detail_a.text
        first = detail_a.json()
        assert set(first) == VARIANT_DETAIL_FIELDS
        assert first["label"] == "A"
        assert first["exam_version_id"] == assignment["exam_version_id"]
        assert [item["position"] for item in first["items"]] == [0, 1, 2]
        assert {item["question_version_id"] for item in first["items"]} == set(versions)
        for item in first["items"]:
            assert set(item) == VARIANT_ITEM_FIELDS
            if item["type"] == "single_choice":
                assert item["option_order"] is not None
                assert sorted(item["option_order"]) == ["a", "b", "c", "d"]
            else:
                assert item["option_order"] is None

        again = variant_detail(teacher, tenant, assignment["id"], body[0]["id"])
        assert again.json() == first

        detail_b = variant_detail(teacher, tenant, assignment["id"], body[1]["id"])
        assert detail_b.status_code == 200, detail_b.text
        second = detail_b.json()
        assert second["label"] == "B"
        assert second["items"] != first["items"]
        assert "answer_key" not in detail_a.text
        assert "correct" not in detail_a.text

        with engine.connect() as conn:
            version_digest = conn.execute(
                text("""
                    SELECT string_agg(
                        question_version_id::text || ':' || position::text,
                        ',' ORDER BY position
                    )
                    FROM version_items
                    WHERE tenant_id = :tenant
                      AND exam_version_id = :version
                """),
                {"tenant": tenant, "version": assignment["exam_version_id"]},
            ).scalar_one()
            assert version_digest.count(":") == 3
            status = conn.execute(
                text("SELECT status FROM exam_versions WHERE id = :id"),
                {"id": assignment["exam_version_id"]},
            ).scalar_one()
            assert status == "published"

        for labels in ([], ["a"], ["AA", "AA"], ["A", "B", "C", "D", "E"], ["ABC"]):
            invalid = create_variants(teacher, csrf, tenant, assignment["id"], labels)
            if labels == ["ABC"]:
                assert invalid.status_code == 201, invalid.text
                continue
            assert invalid.status_code == 422, (labels, invalid.text)
        long_label = create_variants(
            teacher, csrf, tenant, assignment["id"], ["ABCDEFGHI"]
        )
        assert long_label.status_code == 422, long_label.text

        assert (
            variant_detail(teacher, tenant, assignment["id"], uuid4()).status_code
            == 404
        )
        assert create_variants(teacher, csrf, tenant, uuid4(), ["A"]).status_code == 404


def test_variant_permissions_roles_and_csrf(scenario) -> None:
    app, ids, emails, engine = scenario
    tenant = ids["north"]
    with ExitStack() as stack:
        teacher = stack.enter_context(TestClient(app, base_url=ORIGIN))
        teacher2 = stack.enter_context(TestClient(app, base_url=ORIGIN))
        admin = stack.enter_context(TestClient(app, base_url=ORIGIN))
        director = stack.enter_context(TestClient(app, base_url=ORIGIN))
        supervisor = stack.enter_context(TestClient(app, base_url=ORIGIN))
        south = stack.enter_context(TestClient(app, base_url=ORIGIN))
        csrf = login(teacher, emails["teacher"], tenant)
        csrf2 = login(teacher2, emails["teacher2"], tenant)
        admin_csrf = login(admin, emails["admin"], tenant)
        director_csrf = login(director, emails["director"], tenant)
        supervisor_csrf = login(supervisor, emails["supervisor"], tenant)
        south_csrf = login(south, emails["south_admin"], ids["south"])
        assignment, _ = build_assignment(teacher, csrf, ids)
        created = create_variants(teacher, csrf, tenant, assignment["id"], ["A"])
        assert created.status_code == 201, created.text
        variant_id = created.json()[0]["id"]
        path = f"{API}/tenants/{tenant}/assignments/{assignment['id']}/variants"
        detail_path = f"{path}/{variant_id}"

        for actor, token, status, code in (
            (teacher2, csrf2, 404, "assignment_not_found"),
            (supervisor, supervisor_csrf, 403, "permission_denied"),
            (admin, admin_csrf, 403, "permission_denied"),
            (director, director_csrf, 403, "permission_denied"),
            (south, south_csrf, 404, "tenant_not_found"),
        ):
            response = actor.post(
                path, json={"labels": ["B"]}, headers=write_headers(token)
            )
            assert response.status_code == status, response.text
            assert response.json()["code"] == code
        for actor, status in ((teacher2, 404), (supervisor, 403), (south, 404)):
            assert actor.get(detail_path).status_code == status
            assert actor.get(path).status_code == status
        for actor in (admin, director):
            allowed = actor.get(detail_path)
            assert allowed.status_code == 200, allowed.text
            assert allowed.json()["label"] == "A"
            listing = actor.get(path)
            assert listing.status_code == 200, listing.text
            assert [row["label"] for row in listing.json()] == ["A"]

        for headers, code in (
            ({"X-CSRF-Token": csrf}, "invalid_origin"),
            ({"Origin": ORIGIN}, "invalid_csrf"),
        ):
            response = teacher.post(path, json={"labels": ["B"]}, headers=headers)
            assert response.status_code == 403
            assert response.json()["code"] == code
        with engine.connect() as conn:
            assert (
                conn.execute(text("SELECT count(*) FROM print_variants")).scalar_one()
                == 1
            )
