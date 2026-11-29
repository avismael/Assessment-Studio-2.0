import json
from contextlib import ExitStack
from datetime import datetime, timedelta, timezone
from decimal import ROUND_HALF_UP, Decimal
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
STUDENTS = 20


@pytest.fixture
def scenario():
    url = environ.get("TEST_DATABASE_URL")
    if not url:
        pytest.skip("Set TEST_DATABASE_URL to a disposable PostgreSQL database")
    from app.auth.domain import hash_password
    from app.main import create_app

    schema = f"analytics_guards_{uuid4().hex}"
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
                    "group",
                    "admin",
                )
            }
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
                    "VALUES (:teacher, 'teacher@example.test', :password)"
                ),
                ids | {"password": hash_password(PASSWORD)},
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
                    "(:group, :north, :math, :teacher, 2026, '7', 'A')"
                ),
                ids,
            )
            for index in range(1, STUDENTS + 1):
                ids[f"student_{index}"] = uuid4()
            conn.execute(
                text(
                    "INSERT INTO students "
                    "(id, tenant_id, external_id, first_name, last_name) VALUES "
                    "(:id, :north, :external_id, :first, :last)"
                ),
                [
                    {
                        "id": ids[f"student_{index}"],
                        "north": ids["north"],
                        "external_id": f"{index:05d}",
                        "first": f"Student{index}",
                        "last": f"Last{index}",
                    }
                    for index in range(1, STUDENTS + 1)
                ],
            )
            conn.execute(
                text(
                    "INSERT INTO enrollments (id, tenant_id, group_id, student_id) "
                    "VALUES (gen_random_uuid(), :north, :group, :student)"
                ),
                [
                    {
                        "north": ids["north"],
                        "group": ids["group"],
                        "student": ids[f"student_{index}"],
                    }
                    for index in range(1, STUDENTS + 1)
                ],
            )
        app = create_app(auth_engine=engine, auth_origin=ORIGIN)
        yield app, ids, engine
    finally:
        engine.dispose()
        with admin_engine.begin() as conn:
            conn.exec_driver_sql(f"DROP SCHEMA {schema} CASCADE")
        admin_engine.dispose()


def login(client: TestClient, tenant_id) -> str:
    response = client.post(
        f"{API}/auth/login",
        json={
            "email": "teacher@example.test",
            "password": PASSWORD,
            "tenant_id": str(tenant_id),
        },
        headers={"Origin": ORIGIN},
    )
    assert response.status_code == 200, response.text
    return response.json()["csrf_token"]


def make_binary_question(client, csrf, ids) -> str:
    response = client.post(
        f"{API}/tenants/{ids['north']}/questions",
        json={
            "subject_id": str(ids["math"]),
            "type": "single_choice",
            "stem": f"Guarded item {uuid4().hex[:6]}",
            "points": "2.00",
            "bloom": "apply",
            "difficulty": 3,
            "tags": ["synthetic"],
            "body": {
                "options": [
                    {"id": "a", "text": "Opción A"},
                    {"id": "b", "text": "Opción B"},
                ]
            },
            "answer_key": {"correct": "a"},
        },
        headers={"Origin": ORIGIN, "X-CSRF-Token": csrf},
    )
    assert response.status_code == 201, response.text
    return response.json()["version_id"]


def make_exam(client, csrf, ids, questions: list[str]) -> dict:
    tenant = ids["north"]
    now = datetime.now(timezone.utc)
    created = client.post(
        f"{API}/tenants/{tenant}/assessments",
        json={"subject_id": str(ids["math"]), "name": "Guarded exam"},
        headers={"Origin": ORIGIN, "X-CSRF-Token": csrf},
    )
    assert created.status_code == 201, created.text
    assessment_id = created.json()["id"]
    version = client.post(
        f"{API}/tenants/{tenant}/assessments/{assessment_id}/versions",
        json={
            "items": [
                {
                    "question_version_id": question,
                    "position": position,
                    "max_points": "2.00",
                }
                for position, question in enumerate(questions)
            ]
        },
        headers={"Origin": ORIGIN, "X-CSRF-Token": csrf},
    )
    assert version.status_code == 201, version.text
    published = client.post(
        f"{API}/tenants/{tenant}/assessments/{assessment_id}/versions/1/publish",
        headers={"Origin": ORIGIN, "X-CSRF-Token": csrf},
    )
    assert published.status_code == 200, published.text
    with client.app.state.auth_engine.connect() as conn:
        exam_version = conn.execute(
            text(
                "SELECT id FROM exam_versions WHERE tenant_id = :tenant "
                "AND assessment_id = :assessment"
            ),
            {"tenant": tenant, "assessment": assessment_id},
        ).scalar_one()
        rows = conn.execute(
            text(
                "SELECT id, question_version_id, position, max_points "
                "FROM version_items WHERE tenant_id = :tenant "
                "AND exam_version_id = :version ORDER BY position"
            ),
            {"tenant": tenant, "version": exam_version},
        ).all()
    assignment = client.post(
        f"{API}/tenants/{tenant}/assignments",
        json={
            "group_id": str(ids["group"]),
            "exam_version_id": str(exam_version),
            "starts_at": (now - timedelta(minutes=5)).isoformat(),
            "ends_at": (now + timedelta(hours=2)).isoformat(),
            "duration_seconds": 3600,
            "max_attempts": 2,
            "policy": {"order": "fixed", "feedback": "score"},
        },
        headers={"Origin": ORIGIN, "X-CSRF-Token": csrf},
    )
    assert assignment.status_code == 201, assignment.text
    return {
        "assignment": assignment.json(),
        "items": [
            {
                "id": row[0],
                "question_version_id": row[1],
                "position": row[2],
                "max_points": row[3],
            }
            for row in rows
        ],
    }


def seed_attempt(engine, tenant, assignment_id, student_id, scores: list[int]) -> None:
    with engine.begin() as conn:
        enrollment_id = conn.execute(
            text(
                "SELECT id FROM enrollments WHERE tenant_id = :tenant "
                "AND student_id = :student"
            ),
            {"tenant": tenant, "student": student_id},
        ).scalar_one()
        items = (
            conn.execute(
                text(
                    "SELECT question_version_id FROM version_items "
                    "WHERE tenant_id = :tenant AND exam_version_id = ("
                    "  SELECT exam_version_id FROM assignments "
                    "  WHERE tenant_id = :tenant AND id = :assignment)"
                    "ORDER BY position"
                ),
                {"tenant": tenant, "assignment": assignment_id},
            )
            .scalars()
            .all()
        )
        earned = Decimal(sum(scores))
        maximum = Decimal(2 * len(scores))
        score = (Decimal(10) * earned / maximum).quantize(
            Decimal("0.1"), rounding=ROUND_HALF_UP
        )
        attempt_id = conn.execute(
            text("""
                INSERT INTO attempts
                    (id, tenant_id, assignment_id, enrollment_id, student_id,
                     attempt_no, status, started_at, deadline_at, submitted_at,
                     last_seen_at, earned_points, max_points, score, graded_at)
                VALUES
                    (gen_random_uuid(), :tenant, :assignment, :enrollment,
                     :student, 1, 'graded', now() - interval '30 minutes',
                     now() + interval '30 minutes', now(), now(), :earned,
                     :maximum, :score, now())
                RETURNING id
            """),
            {
                "tenant": tenant,
                "assignment": assignment_id,
                "enrollment": enrollment_id,
                "student": student_id,
                "earned": earned,
                "maximum": maximum,
                "score": score,
            },
        ).scalar_one()
        for position, (question_version_id, points) in enumerate(
            zip(items, scores, strict=True)
        ):
            item_id = conn.execute(
                text("""
                    INSERT INTO attempt_items
                        (id, tenant_id, attempt_id, question_version_id,
                         position, max_points)
                    VALUES
                        (gen_random_uuid(), :tenant, :attempt, :question_version,
                         :position, 2)
                    RETURNING id
                """),
                {
                    "tenant": tenant,
                    "attempt": attempt_id,
                    "question_version": question_version_id,
                    "position": position,
                },
            ).scalar_one()
            answer_id = conn.execute(
                text("""
                    INSERT INTO answers
                        (id, tenant_id, attempt_item_id, response, revision,
                         server_received_at, updated_at)
                    VALUES
                        (gen_random_uuid(), :tenant, :item,
                         CAST(:response AS jsonb), 1, now(), now())
                    RETURNING id
                """),
                {
                    "tenant": tenant,
                    "item": item_id,
                    "response": json.dumps({"option_id": "a" if points else "b"}),
                },
            ).scalar_one()
            conn.execute(
                text("""
                    INSERT INTO grade_revisions
                        (id, tenant_id, answer_id, points, source, rationale,
                         reviewer_id, status)
                    VALUES
                        (gen_random_uuid(), :tenant, :answer, :points,
                         'objective', NULL, NULL, 'confirmed')
                """),
                {"tenant": tenant, "answer": answer_id, "points": points},
            )


def analytics(teacher, tenant, assignment_id) -> dict:
    response = teacher.get(
        f"{API}/tenants/{tenant}/assignments/{assignment_id}/analytics"
    )
    assert response.status_code == 200, response.text
    return response.json()


def test_n_one_hides_discrimination_and_alpha(scenario) -> None:
    app, ids, engine = scenario
    tenant = ids["north"]
    with ExitStack() as stack:
        teacher = stack.enter_context(TestClient(app, base_url=ORIGIN))
        csrf = login(teacher, tenant)
        first = make_binary_question(teacher, csrf, ids)
        second = make_binary_question(teacher, csrf, ids)
        exam = make_exam(teacher, csrf, ids, [first, second])
        seed_attempt(engine, tenant, exam["assignment"]["id"], ids["student_1"], [2, 2])
        body = analytics(teacher, tenant, exam["assignment"]["id"])
        assert body["n"] == {"eligible": 1, "answered": 1, "missing": STUDENTS - 1}
        for item in body["items"]:
            assert item["discrimination"] is None
            assert item["reason"] == "insufficient_n"
        assert body["reliability"] == {
            "alpha": None,
            "k": 2,
            "n": 1,
            "reason": "insufficient_n",
        }


def test_zero_variance_hides_item_and_total_reliability(scenario) -> None:
    app, ids, engine = scenario
    tenant = ids["north"]
    with ExitStack() as stack:
        teacher = stack.enter_context(TestClient(app, base_url=ORIGIN))
        csrf = login(teacher, tenant)
        first = make_binary_question(teacher, csrf, ids)
        second = make_binary_question(teacher, csrf, ids)
        exam = make_exam(teacher, csrf, ids, [first, second])
        for index in range(1, STUDENTS + 1):
            seed_attempt(
                engine,
                tenant,
                exam["assignment"]["id"],
                ids[f"student_{index}"],
                [2, 2],
            )
        body = analytics(teacher, tenant, exam["assignment"]["id"])
        assert body["n"]["eligible"] == STUDENTS
        for item in body["items"]:
            assert item["discrimination"] is None
            assert item["reason"] == "no_variance"
            assert item["difficulty"] == 1.0
        assert body["reliability"] == {
            "alpha": None,
            "k": 2,
            "n": STUDENTS,
            "reason": "no_variance",
        }


def test_small_sample_keeps_alpha_hidden_but_keeps_discrimination(scenario) -> None:
    app, ids, engine = scenario
    tenant = ids["north"]
    with ExitStack() as stack:
        teacher = stack.enter_context(TestClient(app, base_url=ORIGIN))
        csrf = login(teacher, tenant)
        first = make_binary_question(teacher, csrf, ids)
        second = make_binary_question(teacher, csrf, ids)
        exam = make_exam(teacher, csrf, ids, [first, second])
        for index in range(1, 13):
            scores = [2, 2] if index <= 6 else [0, 0]
            seed_attempt(
                engine,
                tenant,
                exam["assignment"]["id"],
                ids[f"student_{index}"],
                scores,
            )
        body = analytics(teacher, tenant, exam["assignment"]["id"])
        for item in body["items"]:
            assert item["discrimination"] == 1.0
            assert item["reason"] is None
        assert body["reliability"] == {
            "alpha": None,
            "k": 2,
            "n": 12,
            "reason": "insufficient_n",
        }


def test_valid_sample_computes_discrimination_and_alpha(scenario) -> None:
    app, ids, engine = scenario
    tenant = ids["north"]
    with ExitStack() as stack:
        teacher = stack.enter_context(TestClient(app, base_url=ORIGIN))
        csrf = login(teacher, tenant)
        first = make_binary_question(teacher, csrf, ids)
        second = make_binary_question(teacher, csrf, ids)
        exam = make_exam(teacher, csrf, ids, [first, second])
        for index in range(1, STUDENTS + 1):
            scores = [2, 2] if index <= 10 else [0, 0]
            seed_attempt(
                engine,
                tenant,
                exam["assignment"]["id"],
                ids[f"student_{index}"],
                scores,
            )
        body = analytics(teacher, tenant, exam["assignment"]["id"])
        for item in body["items"]:
            assert item["discrimination"] == 1.0
            assert item["reason"] is None
            assert item["flags"] == []
        assert body["reliability"] == {
            "alpha": 1.0,
            "k": 2,
            "n": STUDENTS,
            "reason": None,
        }


def test_single_item_exam_reports_insufficient_items(scenario) -> None:
    app, ids, engine = scenario
    tenant = ids["north"]
    with ExitStack() as stack:
        teacher = stack.enter_context(TestClient(app, base_url=ORIGIN))
        csrf = login(teacher, tenant)
        only = make_binary_question(teacher, csrf, ids)
        exam = make_exam(teacher, csrf, ids, [only])
        for index in range(1, STUDENTS + 1):
            seed_attempt(
                engine,
                tenant,
                exam["assignment"]["id"],
                ids[f"student_{index}"],
                [2 if index <= 10 else 0],
            )
        body = analytics(teacher, tenant, exam["assignment"]["id"])
        assert body["items"][0]["answered"] == STUDENTS
        assert body["items"][0]["discrimination"] is None
        assert body["items"][0]["reason"] == "insufficient_items"
        assert body["reliability"] == {
            "alpha": None,
            "k": 1,
            "n": STUDENTS,
            "reason": "insufficient_items",
        }
