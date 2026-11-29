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

ITEM_FIELDS = {
    "item_id",
    "position",
    "type",
    "max_points",
    "correct_rate",
    "partial_rate",
    "answered",
    "distractors",
    "difficulty",
    "discrimination",
    "flags",
    "reason",
}
TOP_FIELDS = {"assignment", "policy", "n", "items", "reliability", "generated_at"}


def build_schema(prefix: str) -> tuple:
    url = environ.get("TEST_DATABASE_URL")
    if not url:
        pytest.skip("Set TEST_DATABASE_URL to a disposable PostgreSQL database")
    schema = f"{prefix}_{uuid4().hex}"
    admin_engine = create_engine(url, hide_parameters=True)
    engine = create_engine(
        url, hide_parameters=True, connect_args={"options": f"-csearch_path={schema}"}
    )
    with admin_engine.begin() as conn:
        conn.exec_driver_sql(f"CREATE SCHEMA {schema}")
    return admin_engine, engine, schema


def seed_identity(conn, student_count: int = 5) -> dict:
    from app.auth.domain import hash_password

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
            "science",
            "math_south",
            "group_teacher",
            "group_teacher2",
            "group_south",
            "student_south",
        )
    }
    conn.execute(
        text("""
            INSERT INTO tenants (id, slug, name) VALUES
                (:north, 'north', 'Synthetic North'),
                (:south, 'south', 'Synthetic South')
        """),
        ids,
    )
    emails = {
        "teacher": "teacher@example.test",
        "teacher2": "teacher2@example.test",
        "admin": "admin@example.test",
        "director": "director@example.test",
        "supervisor": "supervisor@example.test",
        "south_admin": "south@example.test",
    }
    for key, email in emails.items():
        conn.execute(
            text(
                "INSERT INTO users (id, email_normalized, password_hash) "
                "VALUES (:id, :email, :password)"
            ),
            {"id": ids[key], "email": email, "password": hash_password(PASSWORD)},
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
        text("""
            INSERT INTO subjects (id, tenant_id, code, name) VALUES
                (:math, :north, 'MATH', 'Mathematics'),
                (:science, :north, 'SCI', 'Science'),
                (:math_south, :south, 'MATH', 'Mathematics')
        """),
        ids,
    )
    conn.execute(
        text("""
            INSERT INTO groups
                (id, tenant_id, subject_id, owner_user_id, school_year, grade,
                 section) VALUES
                (:group_teacher, :north, :math, :teacher, 2026, '7', 'A'),
                (:group_teacher2, :north, :science, :teacher2, 2026, '8', 'B'),
                (:group_south, :south, :math_south, :south_admin, 2026, '7', 'A')
        """),
        ids,
    )
    for index in range(1, student_count + 1):
        ids[f"student_{index}"] = uuid4()
    ids["student_south"] = ids.get("student_south", uuid4())
    rows = [
        {
            "id": ids[f"student_{index}"],
            "tenant": ids["north"],
            "external_id": f"{index:05d}",
            "first": f"Student{index}",
            "last": f"Last{index}",
        }
        for index in range(1, student_count + 1)
    ]
    conn.execute(
        text("""
            INSERT INTO students
                (id, tenant_id, external_id, first_name, last_name) VALUES
                (:id, :tenant, :external_id, :first, :last)
        """),
        rows
        + [
            {
                "id": ids["student_south"],
                "tenant": ids["south"],
                "external_id": "00123",
                "first": "Sofia",
                "last": "Sur",
            }
        ],
    )
    conn.execute(
        text("""
            INSERT INTO enrollments (id, tenant_id, group_id, student_id) VALUES
                (gen_random_uuid(), :tenant, :group, :student)
        """),
        [
            {
                "tenant": ids["north"],
                "group": ids["group_teacher"],
                "student": ids[f"student_{index}"],
            }
            for index in range(1, student_count + 1)
        ]
        + [
            {
                "tenant": ids["south"],
                "group": ids["group_south"],
                "student": ids["student_south"],
            }
        ],
    )
    return ids, emails


def login(client: TestClient, email: str, tenant_id) -> str:
    response = client.post(
        f"{API}/auth/login",
        json={"email": email, "password": PASSWORD, "tenant_id": str(tenant_id)},
        headers={"Origin": ORIGIN},
    )
    assert response.status_code == 200, response.text
    return response.json()["csrf_token"]


def write_headers(csrf: str) -> dict[str, str]:
    return {"Origin": ORIGIN, "X-CSRF-Token": csrf}


def make_question(
    client: TestClient,
    csrf: str,
    tenant_id,
    subject_id,
    *,
    body,
    answer_key,
    question_type: str = "single_choice",
    points: str = "5.00",
) -> str:
    response = client.post(
        f"{API}/tenants/{tenant_id}/questions",
        json={
            "subject_id": str(subject_id),
            "type": question_type,
            "stem": f"Synthetic item {uuid4().hex[:6]}",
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
    client: TestClient, csrf: str, ids, questions: list[tuple[str, str, str]]
) -> dict:
    """Create, publish and assign an exam. Returns assignment, version and items."""
    tenant_id = ids["north"]
    now = datetime.now(timezone.utc)
    created = client.post(
        f"{API}/tenants/{tenant_id}/assessments",
        json={"subject_id": str(ids["math"]), "name": "Synthetic exam"},
        headers=write_headers(csrf),
    )
    assert created.status_code == 201, created.text
    assessment_id = created.json()["id"]
    items = [
        {
            "question_version_id": version_id,
            "position": position,
            "max_points": maximum,
        }
        for position, (version_id, maximum, _type) in enumerate(questions)
    ]
    version = client.post(
        f"{API}/tenants/{tenant_id}/assessments/{assessment_id}/versions",
        json={"items": items},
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
                "SELECT id FROM exam_versions WHERE tenant_id = :tenant "
                "AND assessment_id = :assessment AND version = 1"
            ),
            {"tenant": tenant_id, "assessment": assessment_id},
        ).scalar_one()
        version_items = conn.execute(
            text(
                "SELECT id, question_version_id, position, max_points "
                "FROM version_items WHERE tenant_id = :tenant "
                "AND exam_version_id = :version ORDER BY position"
            ),
            {"tenant": tenant_id, "version": exam_version},
        ).all()
    assignment = client.post(
        f"{API}/tenants/{tenant_id}/assignments",
        json={
            "group_id": str(ids["group_teacher"]),
            "exam_version_id": str(exam_version),
            "starts_at": (now - timedelta(minutes=5)).isoformat(),
            "ends_at": (now + timedelta(hours=2)).isoformat(),
            "duration_seconds": 3600,
            "max_attempts": 4,
            "policy": {"order": "fixed", "feedback": "score"},
        },
        headers=write_headers(csrf),
    )
    assert assignment.status_code == 201, assignment.text
    return {
        "assignment": assignment.json(),
        "assessment_id": assessment_id,
        "exam_version_id": exam_version,
        "version_items": [
            {
                "id": row[0],
                "question_version_id": row[1],
                "position": row[2],
                "max_points": row[3],
            }
            for row in version_items
        ],
    }


def create_question_pair(client, csrf, ids) -> tuple[list, dict]:
    single = make_question(
        client,
        csrf,
        ids["north"],
        ids["math"],
        body={
            "options": [
                {"id": "a", "text": "Opción A"},
                {"id": "b", "text": "Opción B"},
            ]
        },
        answer_key={"correct": "a"},
    )
    multiple = make_question(
        client,
        csrf,
        ids["north"],
        ids["math"],
        body={
            "options": [
                {"id": "a", "text": "Opción A"},
                {"id": "b", "text": "Opción B"},
                {"id": "c", "text": "Opción C"},
            ]
        },
        answer_key={"correct": ["a", "c"]},
        question_type="multiple_choice",
    )
    return [(single, "2.00", "single_choice"), (multiple, "2.00", "multiple_choice")]


def seed_attempt(
    engine,
    tenant_id,
    assignment_id,
    student_id,
    attempt_no: int,
    responses: list,
    *,
    status: str = "graded",
) -> str:
    """Insert a graded attempt. ``responses`` holds one dict per exam item."""
    with engine.begin() as conn:
        enrollment_id = conn.execute(
            text(
                "SELECT id FROM enrollments WHERE tenant_id = :tenant "
                "AND student_id = :student LIMIT 1"
            ),
            {"tenant": tenant_id, "student": student_id},
        ).scalar_one()
        points = [response.get("points") for response in responses]
        earned = sum(Decimal(str(value)) for value in points if value is not None)
        maximum = sum(Decimal(str(response["max_points"])) for response in responses)
        score = None
        if status == "graded":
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
                     :student, :no, :status, now() - interval '30 minutes',
                     now() + interval '30 minutes',
                     CASE WHEN :graded THEN now() ELSE NULL END,
                     now(), :earned, :maximum, :score,
                     CASE WHEN :graded THEN now() ELSE NULL END)
                RETURNING id
            """),
            {
                "tenant": tenant_id,
                "assignment": assignment_id,
                "enrollment": enrollment_id,
                "student": student_id,
                "no": attempt_no,
                "status": status,
                "graded": status == "graded",
                "earned": earned if status == "graded" else None,
                "maximum": maximum if status == "graded" else None,
                "score": score,
            },
        ).scalar_one()
        for position, response in enumerate(responses):
            item_id = conn.execute(
                text("""
                    INSERT INTO attempt_items
                        (id, tenant_id, attempt_id, question_version_id,
                         position, max_points)
                    VALUES
                        (gen_random_uuid(), :tenant, :attempt, :question_version,
                         :position, :max_points)
                    RETURNING id
                """),
                {
                    "tenant": tenant_id,
                    "attempt": attempt_id,
                    "question_version": response["question_version_id"],
                    "position": position,
                    "max_points": response["max_points"],
                },
            ).scalar_one()
            payload = response.get("response")
            if payload is None:
                continue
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
                    "tenant": tenant_id,
                    "item": item_id,
                    "response": json.dumps(payload),
                },
            ).scalar_one()
            if response.get("points") is not None:
                conn.execute(
                    text("""
                        INSERT INTO grade_revisions
                            (id, tenant_id, answer_id, points, source, rationale,
                             reviewer_id, status)
                        VALUES
                            (gen_random_uuid(), :tenant, :answer, :points,
                             'objective', NULL, NULL, 'confirmed')
                    """),
                    {
                        "tenant": tenant_id,
                        "answer": answer_id,
                        "points": response["points"],
                    },
                )
    return str(attempt_id)


def item_rows(version_items: list[dict], responses: list[dict]) -> list[dict]:
    return [
        {
            "question_version_id": item["question_version_id"],
            "max_points": item["max_points"],
            **response,
        }
        for item, response in zip(version_items, responses, strict=True)
    ]


@pytest.fixture
def scenario():
    admin_engine, engine, schema = build_schema("analytics_api")
    from app.main import create_app

    try:
        config = Config(str(Path(__file__).resolve().parents[1] / "alembic.ini"))
        with engine.begin() as conn:
            config.attributes["connection"] = conn
            command.upgrade(config, "head")
            ids, emails = seed_identity(conn, student_count=12)
        app = create_app(auth_engine=engine, auth_origin=ORIGIN)
        yield app, ids, emails, engine
    finally:
        engine.dispose()
        with admin_engine.begin() as conn:
            conn.exec_driver_sql(f"DROP SCHEMA {schema} CASCADE")
        admin_engine.dispose()


def test_analytics_aggregates_policies_and_distractors(scenario) -> None:
    app, ids, emails, engine = scenario
    tenant = ids["north"]
    with ExitStack() as stack:
        teacher = stack.enter_context(TestClient(app, base_url=ORIGIN))
        csrf = login(teacher, emails["teacher"], tenant)
        exam = make_exam(teacher, csrf, ids, create_question_pair(teacher, csrf, ids))
        items = exam["version_items"]
        assert len(items) == 2
        s1, s2, s3, s4 = (ids[f"student_{index}"] for index in range(1, 5))

        seed_attempt(
            engine,
            tenant,
            exam["assignment"]["id"],
            s1,
            1,
            item_rows(
                items,
                [
                    {"response": {"option_id": "a"}, "points": 2},
                    {"response": {"option_ids": ["a", "c"]}, "points": 2},
                ],
            ),
        )
        seed_attempt(
            engine,
            tenant,
            exam["assignment"]["id"],
            s2,
            1,
            item_rows(
                items,
                [
                    {"response": {"option_id": "b"}, "points": 0},
                    {"response": {"option_ids": ["a"]}, "points": 0},
                ],
            ),
        )
        seed_attempt(
            engine,
            tenant,
            exam["assignment"]["id"],
            s3,
            1,
            item_rows(
                items,
                [
                    {"response": {"option_id": "a"}, "points": 2},
                    {"response": None, "points": None},
                ],
            ),
        )
        seed_attempt(
            engine,
            tenant,
            exam["assignment"]["id"],
            s4,
            1,
            item_rows(
                items,
                [
                    {"response": {"option_id": "a"}, "points": 2},
                    {"response": {"option_ids": ["a", "c"]}, "points": 2},
                ],
            ),
        )
        seed_attempt(
            engine,
            tenant,
            exam["assignment"]["id"],
            s4,
            2,
            item_rows(
                items,
                [
                    {"response": {"option_id": "b"}, "points": 0},
                    {"response": {"option_ids": ["b"]}, "points": 0},
                ],
            ),
        )

        path = (
            f"{API}/tenants/{tenant}/assignments/{exam['assignment']['id']}/analytics"
        )

        last = teacher.get(path)
        assert last.status_code == 200, last.text
        body = last.json()
        assert set(body) == TOP_FIELDS
        assert body["policy"] == "last"
        assert body["assignment"]["id"] == exam["assignment"]["id"]
        assert body["assignment"]["version"] == 1
        assert body["n"] == {"eligible": 4, "answered": 4, "missing": 8}
        assert len(body["items"]) == 2
        first, second = body["items"]
        for entry in body["items"]:
            assert set(entry) == ITEM_FIELDS
        assert first["item_id"] == str(items[0]["id"])
        assert first["position"] == 0
        assert first["type"] == "single_choice"
        assert first["max_points"] == "2.00"
        assert first["answered"] == 4
        assert first["correct_rate"] == 0.5
        assert first["partial_rate"] == 0.5
        assert first["difficulty"] == 0.5
        assert first["discrimination"] is None
        assert first["reason"] == "insufficient_n"
        assert first["flags"] == []
        assert first["distractors"] == [
            {"option_id": "a", "count": 2, "share": 0.5},
            {"option_id": "b", "count": 2, "share": 0.5},
        ]
        assert second["answered"] == 3
        assert second["correct_rate"] == round(1 / 3, 4)
        assert second["partial_rate"] == round(1 / 3, 4)
        assert second["difficulty"] == round(1 / 3, 4)
        assert second["flags"] == ["hard"]
        assert second["discrimination"] is None
        assert second["reason"] == "insufficient_n"
        shares = {row["option_id"]: row for row in second["distractors"]}
        assert shares["a"] == {"option_id": "a", "count": 2, "share": round(2 / 3, 4)}
        assert shares["b"] == {"option_id": "b", "count": 1, "share": round(1 / 3, 4)}
        assert shares["c"] == {"option_id": "c", "count": 1, "share": round(1 / 3, 4)}
        assert sum(row["share"] for row in second["distractors"]) > 1
        assert body["reliability"] == {
            "alpha": None,
            "k": 2,
            "n": 3,
            "reason": "insufficient_n",
        }
        assert body["generated_at"]

        best = teacher.get(path, params={"policy": "best"})
        assert best.status_code == 200, best.text
        best_body = best.json()
        assert best_body["policy"] == "best"
        assert best_body["n"] == {"eligible": 4, "answered": 4, "missing": 8}
        best_first, best_second = best_body["items"]
        assert best_first["answered"] == 4
        assert best_first["correct_rate"] == 0.75
        assert best_first["distractors"] == [
            {"option_id": "a", "count": 3, "share": 0.75},
            {"option_id": "b", "count": 1, "share": 0.25},
        ]
        assert best_second["answered"] == 3
        assert best_second["correct_rate"] == round(2 / 3, 4)
        best_shares = {row["option_id"]: row for row in best_second["distractors"]}
        assert best_shares["a"] == {"option_id": "a", "count": 3, "share": 1.0}
        assert best_shares["b"] == {"option_id": "b", "count": 0, "share": 0.0}
        assert best_shares["c"] == {
            "option_id": "c",
            "count": 2,
            "share": round(2 / 3, 4),
        }

        with engine.connect() as conn:
            selected_attempt = conn.execute(
                text(
                    "SELECT id FROM attempts WHERE tenant_id = :tenant "
                    "AND student_id = :student AND attempt_no = 2"
                ),
                {"tenant": tenant, "student": s4},
            ).scalar_one()

        selected = teacher.get(
            path, params={"policy": "selected", "attempt_id": str(selected_attempt)}
        )
        assert selected.status_code == 200, selected.text
        selected_body = selected.json()
        assert selected_body["policy"] == "selected"
        assert selected_body["n"] == {"eligible": 1, "answered": 1, "missing": 0}
        selected_first, selected_second = selected_body["items"]
        assert selected_first["answered"] == 1
        assert selected_first["correct_rate"] == 0.0
        assert selected_first["distractors"] == [
            {"option_id": "a", "count": 0, "share": 0.0},
            {"option_id": "b", "count": 1, "share": 1.0},
        ]
        assert selected_second["answered"] == 1
        assert selected_second["correct_rate"] == 0.0

        assert teacher.get(path, params={"policy": "median"}).status_code == 422
        assert teacher.get(path, params={"policy": "selected"}).status_code == 422
        assert (
            teacher.get(
                path, params={"policy": "selected", "attempt_id": str(uuid4())}
            ).status_code
            == 404
        )

        active_attempt = seed_attempt(
            engine,
            tenant,
            exam["assignment"]["id"],
            s1,
            2,
            item_rows(
                items,
                [
                    {"response": {"option_id": "a"}, "points": None},
                    {"response": None, "points": None},
                ],
            ),
            status="under_review",
        )
        pending = teacher.get(
            path, params={"policy": "selected", "attempt_id": active_attempt}
        )
        assert pending.status_code == 422
        assert pending.json()["code"] == "invalid_attempt"

        text_body = last.text + best.text + selected.text
        assert "answer_key" not in text_body
        for external_id in ("00001", "00002", "00003", "00004"):
            assert external_id not in text_body


def test_analytics_excludes_attempts_from_other_versions(scenario) -> None:
    app, ids, emails, engine = scenario
    tenant = ids["north"]
    with ExitStack() as stack:
        teacher = stack.enter_context(TestClient(app, base_url=ORIGIN))
        csrf = login(teacher, emails["teacher"], tenant)
        exam = make_exam(teacher, csrf, ids, create_question_pair(teacher, csrf, ids))
        items = exam["version_items"]
        s1, s2 = ids["student_1"], ids["student_2"]
        seed_attempt(
            engine,
            tenant,
            exam["assignment"]["id"],
            s1,
            1,
            item_rows(
                items,
                [
                    {"response": {"option_id": "a"}, "points": 2},
                    {"response": {"option_ids": ["a", "c"]}, "points": 2},
                ],
            ),
        )
        seed_attempt(
            engine,
            tenant,
            exam["assignment"]["id"],
            s2,
            1,
            item_rows(
                items,
                [
                    {"response": {"option_id": "b"}, "points": 0},
                    {"response": {"option_ids": ["a"]}, "points": 0},
                ],
            ),
        )

        new_question = make_question(
            teacher,
            csrf,
            tenant,
            ids["math"],
            body={
                "options": [
                    {"id": "a", "text": "Opción A"},
                    {"id": "b", "text": "Opción B"},
                ]
            },
            answer_key={"correct": "a"},
        )
        version = teacher.post(
            f"{API}/tenants/{tenant}/assessments/{exam['assessment_id']}/versions",
            json={
                "items": [
                    {
                        "question_version_id": new_question,
                        "position": 0,
                        "max_points": "4.00",
                    }
                ]
            },
            headers=write_headers(csrf),
        )
        assert version.status_code == 201, version.text
        published = teacher.post(
            f"{API}/tenants/{tenant}/assessments/"
            f"{exam['assessment_id']}/versions/2/publish",
            headers=write_headers(csrf),
        )
        assert published.status_code == 200, published.text
        with engine.begin() as conn:
            exam_version_two = conn.execute(
                text(
                    "SELECT id FROM exam_versions WHERE tenant_id = :tenant "
                    "AND assessment_id = :assessment AND version = 2"
                ),
                {"tenant": tenant, "assessment": exam["assessment_id"]},
            ).scalar_one()
            version_two_items = conn.execute(
                text(
                    "SELECT id, question_version_id, position, max_points "
                    "FROM version_items WHERE tenant_id = :tenant "
                    "AND exam_version_id = :version ORDER BY position"
                ),
                {"tenant": tenant, "version": exam_version_two},
            ).all()
            conn.execute(
                text(
                    "UPDATE assignments SET exam_version_id = :version "
                    "WHERE tenant_id = :tenant AND id = :assignment"
                ),
                {
                    "version": exam_version_two,
                    "tenant": tenant,
                    "assignment": exam["assignment"]["id"],
                },
            )
        current_items = [
            {
                "id": row[0],
                "question_version_id": row[1],
                "position": row[2],
                "max_points": row[3],
            }
            for row in version_two_items
        ]
        seed_attempt(
            engine,
            tenant,
            exam["assignment"]["id"],
            ids["student_3"],
            1,
            item_rows(current_items, [{"response": {"option_id": "a"}, "points": 4}]),
        )

        path = (
            f"{API}/tenants/{tenant}/assignments/{exam['assignment']['id']}/analytics"
        )
        response = teacher.get(path)
        assert response.status_code == 200, response.text
        body = response.json()
        assert body["assignment"]["version"] == 2
        assert len(body["items"]) == 1
        assert body["items"][0]["item_id"] == str(current_items[0]["id"])
        assert body["items"][0]["answered"] == 1
        assert body["items"][0]["correct_rate"] == 1.0
        assert body["n"] == {"eligible": 1, "answered": 1, "missing": 11}


def test_analytics_permissions_and_unknown_assignment(scenario) -> None:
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
        login(teacher2, emails["teacher2"], tenant)
        login(admin, emails["admin"], tenant)
        login(director, emails["director"], tenant)
        login(supervisor, emails["supervisor"], tenant)
        login(south, emails["south_admin"], ids["south"])
        exam = make_exam(teacher, csrf, ids, create_question_pair(teacher, csrf, ids))
        path = (
            f"{API}/tenants/{tenant}/assignments/{exam['assignment']['id']}/analytics"
        )
        for client in (teacher, admin, director, supervisor):
            assert client.get(path).status_code == 200
        assert teacher2.get(path).status_code == 404
        assert south.get(path).status_code == 404
        assert (
            teacher.get(
                f"{API}/tenants/{tenant}/assignments/{uuid4()}/analytics"
            ).status_code
            == 404
        )
        assert (
            admin.get(
                f"{API}/tenants/{tenant}/assignments/{uuid4()}/analytics"
            ).status_code
            == 404
        )


def test_analytics_marks_negative_discrimination_for_review(scenario) -> None:
    app, ids, emails, engine = scenario
    tenant = ids["north"]
    with ExitStack() as stack:
        teacher = stack.enter_context(TestClient(app, base_url=ORIGIN))
        csrf = login(teacher, emails["teacher"], tenant)
        exam = make_exam(teacher, csrf, ids, create_question_pair(teacher, csrf, ids))
        items = exam["version_items"]
        # 10 students: item 1 is correct for the weak students only, so its
        # corrected item-total correlation is negative.
        for index in range(1, 11):
            student = ids[f"student_{index}"]
            strong = index <= 5
            first_points = 0 if strong else 2
            second_points = 2 if strong else 0
            seed_attempt(
                engine,
                tenant,
                exam["assignment"]["id"],
                student,
                1,
                item_rows(
                    items,
                    [
                        {
                            "response": {"option_id": "a" if not strong else "b"},
                            "points": first_points,
                        },
                        {
                            "response": {"option_ids": ["a", "c"] if strong else ["b"]},
                            "points": second_points,
                        },
                    ],
                ),
            )
        path = (
            f"{API}/tenants/{tenant}/assignments/{exam['assignment']['id']}/analytics"
        )
        response = teacher.get(path)
        assert response.status_code == 200, response.text
        first = response.json()["items"][0]
        assert first["answered"] == 10
        assert first["discrimination"] == -1.0
        assert first["reason"] is None
        assert "review" in first["flags"]
        assert response.json()["reliability"]["alpha"] is None
        assert response.json()["reliability"]["n"] == 10


def test_hard_flag_uses_the_inclusive_reference_threshold(scenario) -> None:
    app, ids, emails, engine = scenario
    tenant = ids["north"]
    with ExitStack() as stack:
        teacher = stack.enter_context(TestClient(app, base_url=ORIGIN))
        csrf = login(teacher, emails["teacher"], tenant)
        question = make_question(
            teacher,
            csrf,
            tenant,
            ids["math"],
            body={
                "options": [
                    {"id": "a", "text": "Opción A"},
                    {"id": "b", "text": "Opción B"},
                ]
            },
            answer_key={"correct": "a"},
            points="20.00",
        )
        exam = make_exam(teacher, csrf, ids, [(question, "20.00", "single_choice")])
        seed_attempt(
            engine,
            tenant,
            exam["assignment"]["id"],
            ids["student_1"],
            1,
            item_rows(
                exam["version_items"],
                [{"response": {"option_id": "a"}, "points": 7}],
            ),
        )
        path = (
            f"{API}/tenants/{tenant}/assignments/{exam['assignment']['id']}/analytics"
        )
        response = teacher.get(path)
        assert response.status_code == 200, response.text
        item = response.json()["items"][0]
        assert item["partial_rate"] == 0.35
        assert item["difficulty"] == 0.35
        assert item["flags"] == ["hard"]
