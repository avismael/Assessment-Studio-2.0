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


@pytest.fixture
def scenario():
    url = environ.get("TEST_DATABASE_URL")
    if not url:
        pytest.skip("Set TEST_DATABASE_URL to a disposable PostgreSQL database")

    from app.auth.domain import hash_password
    from app.main import create_app

    schema = f"hybrid_equivalence_{uuid4().hex}"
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
                    "teacher",
                    "math",
                    "group_teacher",
                    "student_one",
                    "student_two",
                )
            }
            email = "teacher@example.test"
            conn.execute(
                text(
                    "INSERT INTO tenants (id, slug, name) VALUES "
                    "(:north, 'north', 'Synthetic North')"
                ),
                ids,
            )
            conn.execute(
                text(
                    "INSERT INTO users (id, email_normalized, password_hash) "
                    "VALUES (:teacher, :email, :password)"
                ),
                {**ids, "email": email, "password": hash_password(PASSWORD)},
            )
            conn.execute(
                text(
                    "INSERT INTO memberships (id, tenant_id, user_id, role) "
                    "VALUES (gen_random_uuid(), :north, :teacher, 'teacher')"
                ),
                ids,
            )
            conn.execute(
                text(
                    "INSERT INTO subjects (id, tenant_id, code, name) VALUES "
                    "(:math, :north, 'MATH', 'Mathematics')"
                ),
                ids,
            )
            conn.execute(
                text(
                    "INSERT INTO groups "
                    "(id, tenant_id, subject_id, owner_user_id, school_year, "
                    "grade, section) VALUES "
                    "(:group_teacher, :north, :math, :teacher, 2026, '7', 'A')"
                ),
                ids,
            )
            conn.execute(
                text(
                    "INSERT INTO students "
                    "(id, tenant_id, external_id, first_name, last_name) VALUES "
                    "(:student_one, :north, '00123', 'Ana', 'Lopez'), "
                    "(:student_two, :north, '00124', 'Beto', 'Ruiz')"
                ),
                ids,
            )
            conn.execute(
                text(
                    "INSERT INTO enrollments (id, tenant_id, group_id, student_id) "
                    "VALUES "
                    "(gen_random_uuid(), :north, :group_teacher, :student_one), "
                    "(gen_random_uuid(), :north, :group_teacher, :student_two)"
                ),
                ids,
            )
        app = create_app(auth_engine=engine, auth_origin=ORIGIN)
        yield app, ids, email, engine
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


def make_question(client, csrf, tenant_id, subject_id, spec) -> str:
    question_type, stem, body, answer_key, points = spec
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


def build_assignment(client, csrf, ids) -> tuple[dict, list[str]]:
    tenant_id = ids["north"]
    specs = [
        (
            "single_choice",
            "Selección única",
            {
                "options": [
                    {"id": "a", "text": "Uno"},
                    {"id": "b", "text": "Dos"},
                    {"id": "c", "text": "Tres"},
                    {"id": "d", "text": "Cuatro"},
                ]
            },
            {"correct": "a"},
            "4.00",
        ),
        (
            "multiple_choice",
            "Selección múltiple",
            {
                "options": [
                    {"id": "a", "text": "Uno"},
                    {"id": "b", "text": "Dos"},
                    {"id": "c", "text": "Tres"},
                    {"id": "d", "text": "Cuatro"},
                ]
            },
            {"correct": ["a", "c"]},
            "3.00",
        ),
        ("true_false", "Verdadero o falso", {}, {"correct": True}, "3.00"),
    ]
    versions = [
        make_question(client, csrf, tenant_id, ids["math"], spec) for spec in specs
    ]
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
                    "question_version_id": question,
                    "position": position,
                    "max_points": points,
                }
                for position, (question, points) in enumerate(
                    zip(versions, ("4.00", "3.00", "3.00"), strict=True)
                )
            ]
        },
        headers=write_headers(csrf),
    )
    assert version.status_code == 201, version.text
    assert (
        client.post(
            f"{API}/tenants/{tenant_id}/assessments/{assessment_id}/versions/1/publish",
            headers=write_headers(csrf),
        ).status_code
        == 200
    )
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
    return assignment.json(), versions


def variants(client, csrf, tenant_id, assignment_id) -> dict[str, dict]:
    response = client.post(
        f"{API}/tenants/{tenant_id}/assignments/{assignment_id}/variants",
        json={"labels": ["A", "B"]},
        headers=write_headers(csrf),
    )
    assert response.status_code == 201, response.text
    return {row["label"]: row for row in response.json()}


def sheets(client, csrf, tenant_id, assignment_id, variant_id) -> dict[str, dict]:
    response = client.post(
        f"{API}/tenants/{tenant_id}/assignments/{assignment_id}/sheets/generate",
        json={"variant_id": variant_id},
        headers=write_headers(csrf),
    )
    assert response.status_code == 201, response.text
    return {row["student"]["external_id"]: row for row in response.json()}


def detail(client, tenant_id, assignment_id, variant_id) -> dict:
    response = client.get(
        f"{API}/tenants/{tenant_id}/assignments/{assignment_id}/variants/{variant_id}"
    )
    assert response.status_code == 200, response.text
    return response.json()


def payload(mapping: dict, responses: dict[str, dict]) -> list[dict]:
    return [
        {
            "item_id": item["item_id"],
            "response": responses[item["question_version_id"]],
        }
        for item in mapping["items"]
    ]


def enter(client, csrf, tenant_id, code, key, answers) -> dict:
    response = client.post(
        f"{API}/tenants/{tenant_id}/paper/sheets/{code}/entries",
        json={"answers": answers},
        headers=write_headers(csrf, **{"Idempotency-Key": key}),
    )
    assert response.status_code == 200, response.text
    return response.json()


def test_variants_score_equivalently_for_the_same_answer_pattern(scenario) -> None:
    app, ids, email, engine = scenario
    tenant = ids["north"]
    with ExitStack() as stack:
        teacher = stack.enter_context(TestClient(app, base_url=ORIGIN))
        csrf = login(teacher, email, tenant)
        assignment, versions = build_assignment(teacher, csrf, ids)
        created = variants(teacher, csrf, tenant, assignment["id"])
        sheets_a = sheets(teacher, csrf, tenant, assignment["id"], created["A"]["id"])
        sheets_b = sheets(teacher, csrf, tenant, assignment["id"], created["B"]["id"])
        detail_a = detail(teacher, tenant, assignment["id"], created["A"]["id"])
        detail_b = detail(teacher, tenant, assignment["id"], created["B"]["id"])
        assert detail_a["items"] != detail_b["items"]

        single, multiple, truth = versions
        correct = {
            single: {"option_id": "a"},
            multiple: {"option_ids": ["a", "c"]},
            truth: {"value": True},
        }
        wrong = {
            single: {"option_id": "b"},
            multiple: {"option_ids": ["a", "c"]},
            truth: {"value": True},
        }

        result_a = enter(
            teacher,
            csrf,
            tenant,
            sheets_a["00123"]["code"],
            "equivalence-key-a1",
            payload(detail_a, correct),
        )
        result_b = enter(
            teacher,
            csrf,
            tenant,
            sheets_b["00123"]["code"],
            "equivalence-key-b1",
            payload(detail_b, correct),
        )
        assert result_a["earned_points"] == result_b["earned_points"] == "10.00"
        assert result_a["max_points"] == result_b["max_points"] == "10.00"
        assert result_a["score"] == result_b["score"] == "10.0"

        wrong_a = enter(
            teacher,
            csrf,
            tenant,
            sheets_a["00124"]["code"],
            "equivalence-key-a2",
            payload(detail_a, wrong),
        )
        wrong_b = enter(
            teacher,
            csrf,
            tenant,
            sheets_b["00124"]["code"],
            "equivalence-key-b2",
            payload(detail_b, wrong),
        )
        assert wrong_a["earned_points"] == wrong_b["earned_points"] == "6.00"
        assert wrong_a["max_points"] == wrong_b["max_points"] == "10.00"
        assert wrong_a["score"] == wrong_b["score"] == "6.0"

        with engine.connect() as conn:
            for result, mapping in ((result_a, detail_a), (result_b, detail_b)):
                ordered = conn.execute(
                    text("""
                        SELECT question_version_id, position
                        FROM attempt_items WHERE attempt_id = :id
                        ORDER BY position
                    """),
                    {"id": result["attempt_id"]},
                ).all()
                assert [(str(row[0]), row[1]) for row in ordered] == [
                    (item["question_version_id"], item["position"])
                    for item in mapping["items"]
                ]
