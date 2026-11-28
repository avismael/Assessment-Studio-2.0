from contextlib import ExitStack
from datetime import datetime, timedelta, timezone
from decimal import Decimal
from os import environ
from pathlib import Path
from uuid import UUID, uuid4

import pytest
from alembic import command
from alembic.config import Config
from fastapi.testclient import TestClient
from sqlalchemy import create_engine, text

API = "/api/v1"
ORIGIN = "https://demo.example.test"
PASSWORD = "synthetic test credential"

TOTALS_FIELDS = {
    "attempt_id",
    "status",
    "earned_points",
    "max_points",
    "score",
    "graded_at",
}
REVISION_FIELDS = {
    "id",
    "answer_id",
    "source",
    "status",
    "points",
    "rationale",
    "reviewer_id",
    "created_at",
}
PANEL_FIELDS = {
    "student_id",
    "external_id",
    "first_name",
    "last_name",
    "attempt_id",
    "status",
    "started_at",
    "submitted_at",
    "last_seen_at",
    "earned_points",
    "max_points",
    "score",
}
AUDIT_FIELDS = {
    "id",
    "actor_user_id",
    "action",
    "target_type",
    "target_id",
    "result",
    "correlation_id",
    "metadata",
    "created_at",
}


@pytest.fixture
def scenario():
    url = environ.get("TEST_DATABASE_URL")
    if not url:
        pytest.skip("Set TEST_DATABASE_URL to a disposable PostgreSQL database")

    from app.auth.domain import hash_password
    from app.main import create_app

    schema = f"grading_api_{uuid4().hex}"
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
                    "science",
                    "math_south",
                    "group_teacher",
                    "group_teacher2",
                    "group_south",
                    "student_one",
                    "student_two",
                    "student_three",
                    "student_four",
                    "student_five",
                    "student_six",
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
                    "(:science, :north, 'SCI', 'Science'), "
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
                    "(:group_teacher2, :north, :science, :teacher2, 2026, '8', 'B'), "
                    "(:group_south, :south, :math_south, :south_admin, 2026, '7', 'A')"
                ),
                ids,
            )
            conn.execute(
                text(
                    "INSERT INTO students "
                    "(id, tenant_id, external_id, first_name, last_name) VALUES "
                    "(:one, :north, '00123', 'Ana', 'Lopez'), "
                    "(:two, :north, '00124', 'Beto', 'Ruiz'), "
                    "(:three, :north, '00125', 'Carla', 'Sur'), "
                    "(:four, :north, '00126', 'Diego', 'Vega'), "
                    "(:five, :north, '00127', 'Elena', 'Torres'), "
                    "(:six, :north, '00128', 'Franco', 'Umanzor'), "
                    "(:student_south, :south, '00123', 'Sofia', 'Sur')"
                ),
                {
                    **ids,
                    "one": ids["student_one"],
                    "two": ids["student_two"],
                    "three": ids["student_three"],
                    "four": ids["student_four"],
                    "five": ids["student_five"],
                    "six": ids["student_six"],
                },
            )
            conn.execute(
                text(
                    "INSERT INTO enrollments (id, tenant_id, group_id, student_id) "
                    "VALUES "
                    "(gen_random_uuid(), :north, :group, :one), "
                    "(gen_random_uuid(), :north, :group, :two), "
                    "(gen_random_uuid(), :north, :group, :three), "
                    "(gen_random_uuid(), :north, :group, :four), "
                    "(gen_random_uuid(), :north, :group, :five), "
                    "(gen_random_uuid(), :north, :group, :six), "
                    "(gen_random_uuid(), :south, :group_south, :student_south)"
                ),
                {
                    **ids,
                    "one": ids["student_one"],
                    "two": ids["student_two"],
                    "three": ids["student_three"],
                    "four": ids["student_four"],
                    "five": ids["student_five"],
                    "six": ids["student_six"],
                    "group": ids["group_teacher"],
                    "group_south": ids["group_south"],
                },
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
    client: TestClient,
    csrf: str,
    ids,
    questions: list[tuple[str, str]],
    *,
    group: str = "group_teacher",
    duration: int = 3600,
    attempts: int = 2,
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
    items = [
        {
            "question_version_id": version_id,
            "position": position,
            "max_points": max_points,
        }
        for position, (version_id, max_points) in enumerate(questions)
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
                "SELECT id FROM exam_versions "
                "WHERE tenant_id = :tenant AND assessment_id = :assessment"
            ),
            {"tenant": tenant_id, "assessment": assessment_id},
        ).scalar_one()
    assignment = client.post(
        f"{API}/tenants/{tenant_id}/assignments",
        json={
            "group_id": str(ids[group]),
            "exam_version_id": str(exam_version),
            "starts_at": (now - timedelta(minutes=5)).isoformat(),
            "ends_at": (now + timedelta(hours=2)).isoformat(),
            "duration_seconds": duration,
            "max_attempts": attempts,
            "policy": {"order": "fixed", "feedback": "score"},
        },
        headers=write_headers(csrf),
    )
    assert assignment.status_code == 201, assignment.text
    return assignment.json()


def generate_pins(
    client: TestClient, csrf: str, tenant_id, assignment_id
) -> dict[str, dict]:
    response = client.post(
        f"{API}/tenants/{tenant_id}/assignments/{assignment_id}/pins",
        headers=write_headers(csrf),
    )
    assert response.status_code == 200, response.text
    return {row["external_id"]: row for row in response.json()}


def begin(
    client: TestClient, slug: str, assignment: dict, nie: str, pins: dict
) -> tuple[str, dict]:
    response = client.post(
        f"{API}/student/access",
        json={
            "tenant_slug": slug,
            "assignment_code": assignment["code"],
            "nie": nie,
            "pin": pins[nie]["pin"],
        },
    )
    assert response.status_code == 200, response.text
    csrf = response.json()["csrf_token"]
    started = client.post(f"{API}/student/attempts", headers=write_headers(csrf))
    assert started.status_code == 200, started.text
    return csrf, started.json()


def answer(
    client: TestClient, csrf: str, attempt_id: str, item_id: str, response
) -> None:
    saved = client.put(
        f"{API}/student/attempts/{attempt_id}/answers/{item_id}",
        json={"response": response},
        headers=write_headers(csrf),
    )
    assert saved.status_code == 200, saved.text


def submit(client: TestClient, csrf: str, attempt_id: str) -> dict:
    response = client.post(
        f"{API}/student/attempts/{attempt_id}/submit",
        headers=write_headers(csrf, **{"Idempotency-Key": f"submit-{attempt_id}"}),
    )
    assert response.status_code == 200, response.text
    return response.json()


def grade_headers(csrf: str) -> dict[str, str]:
    return write_headers(csrf)


def grade_attempt(client: TestClient, csrf: str, tenant_id, attempt_id):
    return client.post(
        f"{API}/tenants/{tenant_id}/attempts/{attempt_id}/grade",
        headers=grade_headers(csrf),
    )


def review(client: TestClient, tenant_id, attempt_id):
    return client.get(f"{API}/tenants/{tenant_id}/attempts/{attempt_id}/review")


def manual_grade(
    client: TestClient,
    csrf: str,
    tenant_id,
    answer_id,
    *,
    status: str,
    points=None,
    rationale: str = "Revisión sintética",
):
    return client.post(
        f"{API}/tenants/{tenant_id}/answers/{answer_id}/grade",
        json={"status": status, "points": points, "rationale": rationale},
        headers=grade_headers(csrf),
    )


def counts(engine) -> tuple[int, int]:
    with engine.connect() as conn:
        return (
            conn.execute(text("SELECT count(*) FROM grade_revisions")).scalar_one(),
            conn.execute(text("SELECT count(*) FROM audit_events")).scalar_one(),
        )


def test_auto_grade_scores_every_objective_type(scenario) -> None:
    app, ids, emails, engine = scenario
    tenant = ids["north"]
    with ExitStack() as stack:
        teacher = stack.enter_context(TestClient(app, base_url=ORIGIN))
        student = stack.enter_context(TestClient(app, base_url=ORIGIN))
        csrf = login(teacher, emails["teacher"], tenant)

        specs = [
            (
                "true_false",
                "Verdadero sintético",
                {},
                {"correct": True},
                "2.00",
            ),
            (
                "single_choice",
                "Selección sintética",
                {
                    "options": [
                        {"id": "a", "text": "Opción A"},
                        {"id": "b", "text": "Opción B"},
                    ]
                },
                {"correct": "a"},
                "2.00",
            ),
            (
                "multiple_choice",
                "Selección múltiple sintética",
                {
                    "options": [
                        {"id": "a", "text": "Opción A"},
                        {"id": "b", "text": "Opción B"},
                        {"id": "c", "text": "Opción C"},
                    ]
                },
                {"correct": ["a", "c"]},
                "2.00",
            ),
            (
                "short_answer",
                "Respuesta corta sintética",
                {},
                {"accepted": ["Corazón"], "case_sensitive": False},
                "2.00",
            ),
            (
                "numeric",
                "Numérica sintética",
                {},
                {"value": "1.5", "tolerance": "0.25"},
                "2.00",
            ),
            (
                "fill_blank",
                "Color {{b1}} y color {{b2}}",
                {"blanks": [{"id": "b1"}, {"id": "b2"}]},
                {
                    "blanks": {"b1": ["rojo", "red"], "b2": ["azul"]},
                    "case_sensitive": False,
                },
                "3.00",
            ),
            (
                "matching",
                "Relacionar sintético",
                {
                    "left": [
                        {"id": "l1", "text": "Uno"},
                        {"id": "l2", "text": "Dos"},
                        {"id": "l3", "text": "Tres"},
                    ],
                    "right": [
                        {"id": "r1", "text": "First"},
                        {"id": "r2", "text": "Second"},
                        {"id": "r3", "text": "Third"},
                    ],
                },
                {"pairs": {"l1": "r1", "l2": "r2", "l3": "r3"}},
                "3.00",
            ),
            (
                "ordering",
                "Ordenar sintético",
                {
                    "items": [
                        {"id": "a", "text": "Uno"},
                        {"id": "b", "text": "Dos"},
                        {"id": "c", "text": "Tres"},
                        {"id": "d", "text": "Cuatro"},
                    ]
                },
                {"order": ["a", "b", "c", "d"]},
                "3.00",
            ),
            (
                "single_choice",
                "Sin responder",
                {
                    "options": [
                        {"id": "a", "text": "Opción A"},
                        {"id": "b", "text": "Opción B"},
                    ]
                },
                {"correct": "a"},
                "2.00",
            ),
        ]
        questions = []
        for question_type, stem, body, answer_key, maximum in specs:
            version_id = make_question(
                teacher,
                csrf,
                tenant,
                ids["math"],
                question_type=question_type,
                stem=stem,
                body=body,
                answer_key=answer_key,
            )
            questions.append((version_id, maximum))
        assignment = make_exam(teacher, csrf, ids, questions)
        pins = generate_pins(teacher, csrf, tenant, assignment["id"])
        student_csrf, attempt = begin(student, "north", assignment, "00123", pins)
        attempt_id = attempt["attempt_id"]
        items = attempt["items"]
        responses = [
            {"value": True},
            {"option_id": "b"},
            {"option_ids": ["a", "b"]},
            {"text": "  CORAZÓN "},
            {"value": "3/2"},
            {"blanks": {"b1": "red", "b2": "verde"}},
            {"pairs": {"l1": "r1", "l2": "r3", "l3": "r2"}},
            {"order": ["a", "x", "c"]},
            None,
        ]
        for item, response in zip(items, responses, strict=True):
            if response is not None:
                answer(student, student_csrf, attempt_id, item["item_id"], response)
        submit(student, student_csrf, attempt_id)

        graded = grade_attempt(teacher, csrf, tenant, attempt_id)
        assert graded.status_code == 200, graded.text
        body = graded.json()
        assert set(body) == TOTALS_FIELDS
        assert body["attempt_id"] == attempt_id
        assert body["status"] == "graded"
        assert body["earned_points"] == "10.00"
        assert body["max_points"] == "21.00"
        assert body["score"] == "4.8"
        assert body["graded_at"] is not None

        reviewed = review(teacher, tenant, attempt_id)
        assert reviewed.status_code == 200, reviewed.text
        assert reviewed.json()["status"] == "graded"
        review_items = reviewed.json()["items"]
        assert len(review_items) == 9
        expected = [
            "2.00",
            "0.00",
            "0.00",
            "2.00",
            "2.00",
            "1.50",
            "1.00",
            "1.50",
            None,
        ]
        for item, points in zip(review_items, expected, strict=True):
            assert set(item) == {
                "item_id",
                "answer_id",
                "type",
                "stem",
                "max_points",
                "response",
                "latest",
            }
            if points is None:
                assert item["latest"] is None
                continue
            assert item["latest"]["source"] == "objective"
            assert item["latest"]["status"] == "confirmed"
            assert item["latest"]["points"] == points
            assert item["latest"]["rationale"] is None
        assert "answer_key" not in reviewed.text
        assert "correct" not in reviewed.text

        with engine.connect() as conn:
            revisions = conn.execute(
                text(
                    "SELECT source, status, count(*) FROM grade_revisions "
                    "GROUP BY source, status"
                )
            ).all()
            stored = conn.execute(
                text(
                    "SELECT status, earned_points, max_points, score "
                    "FROM attempts WHERE id = :id"
                ),
                {"id": attempt_id},
            ).one()
            audit = conn.execute(
                text(
                    "SELECT actor_user_id, action, target_type, target_id, "
                    "result, metadata FROM audit_events "
                    "WHERE tenant_id = :tenant"
                ),
                {"tenant": tenant},
            ).one()
        assert [tuple(row) for row in revisions] == [("objective", "confirmed", 8)]
        assert tuple(stored) == (
            "graded",
            Decimal("10.00"),
            Decimal("21.00"),
            Decimal("4.8"),
        )
        assert audit.action == "attempt.grade"
        assert audit.target_type == "attempt"
        assert audit.target_id == UUID(attempt_id)
        assert audit.actor_user_id == ids["teacher"]
        assert audit.result == "success"
        assert audit.metadata == {
            "status": "graded",
            "objective_revisions": 8,
            "earned_points": "10.00",
            "max_points": "21.00",
        }

        before = counts(engine)
        repeated = grade_attempt(teacher, csrf, tenant, attempt_id)
        assert repeated.status_code == 409
        assert repeated.json()["code"] == "already_graded"
        assert counts(engine) == before
        with engine.connect() as conn:
            assert (
                conn.execute(
                    text("SELECT status FROM attempts WHERE id = :id"),
                    {"id": attempt_id},
                ).scalar_one()
                == "graded"
            )


def test_manual_revisions_pending_absent_and_zero_are_distinct(scenario) -> None:
    app, ids, emails, engine = scenario
    tenant = ids["north"]
    with ExitStack() as stack:
        teacher = stack.enter_context(TestClient(app, base_url=ORIGIN))
        ana = stack.enter_context(TestClient(app, base_url=ORIGIN))
        beto = stack.enter_context(TestClient(app, base_url=ORIGIN))
        diego = stack.enter_context(TestClient(app, base_url=ORIGIN))
        elena = stack.enter_context(TestClient(app, base_url=ORIGIN))
        franco = stack.enter_context(TestClient(app, base_url=ORIGIN))
        csrf = login(teacher, emails["teacher"], tenant)

        version_one = make_question(
            teacher,
            csrf,
            tenant,
            ids["math"],
            question_type="single_choice",
            stem="Pregunta uno",
            body={
                "options": [
                    {"id": "a", "text": "Opción A"},
                    {"id": "b", "text": "Opción B"},
                ]
            },
            answer_key={"correct": "a"},
        )
        version_two = make_question(
            teacher,
            csrf,
            tenant,
            ids["math"],
            question_type="single_choice",
            stem="Pregunta dos",
            body={
                "options": [
                    {"id": "a", "text": "Opción A"},
                    {"id": "b", "text": "Opción B"},
                ]
            },
            answer_key={"correct": "a"},
        )
        assignment = make_exam(
            teacher, csrf, ids, [(version_one, "5.00"), (version_two, "5.00")]
        )
        pins = generate_pins(teacher, csrf, tenant, assignment["id"])

        ana_csrf, ana_attempt = begin(ana, "north", assignment, "00123", pins)
        answer(
            ana,
            ana_csrf,
            ana_attempt["attempt_id"],
            ana_attempt["items"][0]["item_id"],
            {"option_id": "a"},
        )
        answer(
            ana,
            ana_csrf,
            ana_attempt["attempt_id"],
            ana_attempt["items"][1]["item_id"],
            {"option_id": "b"},
        )
        submit(ana, ana_csrf, ana_attempt["attempt_id"])
        assert (
            grade_attempt(teacher, csrf, tenant, ana_attempt["attempt_id"]).status_code
            == 200
        )
        ana_items = review(teacher, tenant, ana_attempt["attempt_id"]).json()["items"]
        ana_second = ana_items[1]["answer_id"]

        pending = manual_grade(
            teacher,
            csrf,
            tenant,
            ana_second,
            status="pending",
            rationale="Revisar la segunda respuesta",
        )
        assert pending.status_code == 200, pending.text
        assert pending.json()["attempt"]["status"] == "under_review"
        assert pending.json()["attempt"]["score"] is None
        assert pending.json()["attempt"]["earned_points"] == "5.00"

        confirmed = manual_grade(
            teacher,
            csrf,
            tenant,
            ana_second,
            status="confirmed",
            points="3.50",
            rationale="Se acepta la respuesta con puntaje parcial",
        )
        assert confirmed.status_code == 200, confirmed.text
        assert confirmed.json()["revision"]["source"] == "manual"
        assert confirmed.json()["revision"]["status"] == "confirmed"
        assert confirmed.json()["revision"]["points"] == "3.50"
        assert confirmed.json()["revision"]["rationale"] == (
            "Se acepta la respuesta con puntaje parcial"
        )
        assert confirmed.json()["revision"]["reviewer_id"] == str(ids["teacher"])
        assert confirmed.json()["attempt"]["status"] == "graded"
        assert confirmed.json()["attempt"]["earned_points"] == "8.50"
        assert confirmed.json()["attempt"]["score"] == "8.5"

        history = review(teacher, tenant, ana_attempt["attempt_id"]).json()["items"][1]
        assert history["latest"]["status"] == "confirmed"
        with engine.connect() as conn:
            revisions = conn.execute(
                text(
                    "SELECT points, source, status, rationale, reviewer_id "
                    "FROM grade_revisions WHERE answer_id = :answer "
                    "ORDER BY created_at, id"
                ),
                {"answer": ana_second},
            ).all()
        assert len(revisions) == 3
        assert revisions[0].source == "objective"
        assert revisions[0].status == "confirmed"
        assert revisions[0].points == 0
        assert revisions[1].source == "manual"
        assert revisions[1].status == "pending"
        assert revisions[1].points is None
        assert revisions[1].rationale == "Revisar la segunda respuesta"
        assert revisions[2].status == "confirmed"
        assert revisions[2].points == Decimal("3.50")
        assert revisions[2].reviewer_id == ids["teacher"]

        beto_csrf, beto_attempt = begin(beto, "north", assignment, "00124", pins)
        answer(
            beto,
            beto_csrf,
            beto_attempt["attempt_id"],
            beto_attempt["items"][0]["item_id"],
            {"option_id": "a"},
        )
        answer(
            beto,
            beto_csrf,
            beto_attempt["attempt_id"],
            beto_attempt["items"][1]["item_id"],
            {"option_id": "b"},
        )
        submit(beto, beto_csrf, beto_attempt["attempt_id"])
        assert (
            grade_attempt(teacher, csrf, tenant, beto_attempt["attempt_id"]).status_code
            == 200
        )
        beto_items = review(teacher, tenant, beto_attempt["attempt_id"]).json()["items"]
        assert (
            manual_grade(
                teacher,
                csrf,
                tenant,
                beto_items[1]["answer_id"],
                status="pending",
                rationale="Pendiente de revisión",
            ).status_code
            == 200
        )

        diego_csrf, diego_attempt = begin(diego, "north", assignment, "00126", pins)
        submit(diego, diego_csrf, diego_attempt["attempt_id"])
        zero = grade_attempt(teacher, csrf, tenant, diego_attempt["attempt_id"])
        assert zero.status_code == 200, zero.text
        assert zero.json()["earned_points"] == "0.00"
        assert zero.json()["max_points"] == "10.00"
        assert zero.json()["score"] == "0.0"

        begin(elena, "north", assignment, "00127", pins)
        _, franco_attempt = begin(franco, "north", assignment, "00128", pins)
        with engine.begin() as conn:
            conn.execute(
                text("UPDATE attempts SET status = 'expired' WHERE id = :id"),
                {"id": franco_attempt["attempt_id"]},
            )
            conn.execute(
                text(
                    "UPDATE students SET external_id = '-00125', "
                    "first_name = '=cmd' WHERE id = :id"
                ),
                {"id": ids["student_three"]},
            )

        panel = teacher.get(
            f"{API}/tenants/{tenant}/assignments/{assignment['id']}/attempts"
        )
        assert panel.status_code == 200, panel.text
        rows = panel.json()
        assert [row["last_name"] for row in rows] == [
            "Lopez",
            "Ruiz",
            "Sur",
            "Torres",
            "Umanzor",
            "Vega",
        ]
        for row in rows:
            assert set(row) == PANEL_FIELDS
        by_name = {row["last_name"]: row for row in rows}
        assert by_name["Lopez"]["status"] == "graded"
        assert (by_name["Lopez"]["earned_points"], by_name["Lopez"]["score"]) == (
            "8.50",
            "8.5",
        )
        assert by_name["Ruiz"]["status"] == "under_review"
        assert by_name["Ruiz"]["earned_points"] is None
        assert by_name["Ruiz"]["score"] is None
        assert by_name["Sur"]["status"] == "absent"
        assert by_name["Sur"]["attempt_id"] is None
        assert by_name["Sur"]["earned_points"] is None
        assert by_name["Torres"]["status"] == "active"
        assert by_name["Torres"]["last_seen_at"] is not None
        assert by_name["Umanzor"]["status"] == "expired"
        assert (by_name["Vega"]["earned_points"], by_name["Vega"]["score"]) == (
            "0.00",
            "0.0",
        )
        assert "answer_key" not in panel.text
        assert "correct" not in panel.text

        csv_response = teacher.get(
            f"{API}/tenants/{tenant}/groups/{ids['group_teacher']}/grades"
        )
        assert csv_response.status_code == 200, csv_response.text
        assert csv_response.headers["content-type"].startswith("text/csv")
        assert "attachment" in csv_response.headers["content-disposition"]
        lines = csv_response.text.split("\r\n")
        assert lines[0] == "external_id,first,last,status,earned,max,score"
        assert lines[1] == "00123,Ana,Lopez,graded,8.50,10.00,8.5"
        assert lines[2] == "00124,Beto,Ruiz,pending,,,"
        assert lines[3] == "'-00125,'=cmd,Sur,absent,,,"
        assert lines[4] == "00127,Elena,Torres,active,,,"
        assert lines[5] == "00128,Franco,Umanzor,expired,,,"
        assert lines[6] == "00126,Diego,Vega,graded,0.00,10.00,0.0"

        with engine.connect() as conn:
            audit = conn.execute(
                text(
                    "SELECT actor_user_id, action, target_type, target_id, result "
                    "FROM audit_events WHERE tenant_id = :tenant "
                    "ORDER BY created_at, id"
                ),
                {"tenant": tenant},
            ).all()
        actions = [row.action for row in audit]
        assert actions.count("attempt.grade") == 3
        assert actions.count("answer.grade") == 3
        for row in audit:
            assert row.actor_user_id == ids["teacher"]
            assert row.result == "success"


def test_roles_csrf_validation_and_audit_are_enforced(scenario) -> None:
    app, ids, emails, engine = scenario
    tenant = ids["north"]
    with ExitStack() as stack:
        teacher = stack.enter_context(TestClient(app, base_url=ORIGIN))
        teacher2 = stack.enter_context(TestClient(app, base_url=ORIGIN))
        admin = stack.enter_context(TestClient(app, base_url=ORIGIN))
        director = stack.enter_context(TestClient(app, base_url=ORIGIN))
        supervisor = stack.enter_context(TestClient(app, base_url=ORIGIN))
        south = stack.enter_context(TestClient(app, base_url=ORIGIN))
        student = stack.enter_context(TestClient(app, base_url=ORIGIN))
        csrf = login(teacher, emails["teacher"], tenant)
        csrf2 = login(teacher2, emails["teacher2"], tenant)
        admin_csrf = login(admin, emails["admin"], tenant)
        director_csrf = login(director, emails["director"], tenant)
        supervisor_csrf = login(supervisor, emails["supervisor"], tenant)
        south_csrf = login(south, emails["south_admin"], ids["south"])

        version = make_question(
            teacher,
            csrf,
            tenant,
            ids["math"],
            question_type="single_choice",
            stem="Pregunta única",
            body={
                "options": [
                    {"id": "a", "text": "Opción A"},
                    {"id": "b", "text": "Opción B"},
                ]
            },
            answer_key={"correct": "a"},
        )
        assignment = make_exam(teacher, csrf, ids, [(version, "10.00")])
        pins = generate_pins(teacher, csrf, tenant, assignment["id"])
        student_csrf, attempt = begin(student, "north", assignment, "00123", pins)
        answer(
            student,
            student_csrf,
            attempt["attempt_id"],
            attempt["items"][0]["item_id"],
            {"option_id": "a"},
        )
        submit(student, student_csrf, attempt["attempt_id"])
        attempt_id = attempt["attempt_id"]
        grade_path = f"{API}/tenants/{tenant}/attempts/{attempt_id}/grade"

        for actor, token, status, code in (
            (teacher2, csrf2, 404, "attempt_not_found"),
            (admin, admin_csrf, 403, "permission_denied"),
            (director, director_csrf, 403, "permission_denied"),
            (supervisor, supervisor_csrf, 403, "permission_denied"),
            (south, south_csrf, 404, "tenant_not_found"),
        ):
            response = actor.post(grade_path, headers=write_headers(token))
            assert response.status_code == status, response.text
            assert response.json()["code"] == code
        for headers, code in (
            ({"X-CSRF-Token": csrf}, "invalid_origin"),
            ({"Origin": ORIGIN}, "invalid_csrf"),
        ):
            response = teacher.post(grade_path, headers=headers)
            assert response.status_code == 403
            assert response.json()["code"] == code
        assert counts(engine) == (0, 0)
        with engine.connect() as conn:
            assert (
                conn.execute(
                    text("SELECT status FROM attempts WHERE id = :id"),
                    {"id": attempt_id},
                ).scalar_one()
                == "submitted"
            )

        graded = teacher.post(grade_path, headers=write_headers(csrf))
        assert graded.status_code == 200, graded.text
        assert counts(engine) == (1, 1)
        before = counts(engine)
        answer_id = review(teacher, tenant, attempt_id).json()["items"][0]["answer_id"]

        invalid_bodies = [
            {"status": "confirmed", "points": "10.01", "rationale": "Muy alta"},
            {"status": "confirmed", "points": None, "rationale": "Sin puntos"},
            {"status": "pending", "points": "1.00", "rationale": "Pendiente"},
            {"status": "draft", "points": None, "rationale": "Estado"},
            {"status": "confirmed", "points": "-0.01", "rationale": "Negativo"},
            {"status": "confirmed", "points": "1.234", "rationale": "Precisión"},
            {"status": "confirmed", "points": "1.00"},
            {"status": "confirmed", "points": True, "rationale": "Booleano"},
            {
                "status": "confirmed",
                "points": "1.00",
                "rationale": "Extra",
                "answer_key": "x",
            },
        ]
        answer_path = f"{API}/tenants/{tenant}/answers/{answer_id}/grade"
        for body in invalid_bodies:
            response = teacher.post(answer_path, json=body, headers=write_headers(csrf))
            assert response.status_code == 422, (body, response.text)
        assert (
            teacher.post(
                f"{API}/tenants/{tenant}/answers/{uuid4()}/grade",
                json={"status": "pending", "points": None, "rationale": "Ajeno"},
                headers=write_headers(csrf),
            ).status_code
            == 404
        )
        for actor, token, status in (
            (teacher2, csrf2, 404),
            (admin, admin_csrf, 403),
            (south, south_csrf, 404),
        ):
            response = actor.post(
                answer_path,
                json={"status": "pending", "points": None, "rationale": "Ajeno"},
                headers=write_headers(token),
            )
            assert response.status_code == status, response.text
        assert counts(engine) == before

        for actor, status in ((admin, 200), (director, 200)):
            response = actor.get(f"{API}/tenants/{tenant}/attempts/{attempt_id}/review")
            assert response.status_code == status, response.text
            assert response.json()["items"][0]["latest"]["points"] == "10.00"
        assert review(teacher2, tenant, attempt_id).status_code == 404
        assert review(supervisor, tenant, attempt_id).status_code == 403

        panel_path = f"{API}/tenants/{tenant}/assignments/{assignment['id']}/attempts"
        assert teacher2.get(panel_path).status_code == 404
        assert supervisor.get(panel_path).status_code == 403
        assert admin.get(panel_path).status_code == 200
        assert director.get(panel_path).status_code == 200

        grades_path = f"{API}/tenants/{tenant}/groups/{ids['group_teacher']}/grades"
        assert teacher2.get(grades_path).status_code == 404
        assert supervisor.get(grades_path).status_code == 403
        assert admin.get(grades_path).status_code == 200
        assert director.get(grades_path).status_code == 200

        with engine.begin() as conn:
            conn.execute(
                text("""
                    INSERT INTO audit_events
                        (id, tenant_id, actor_user_id, action, target_type,
                         target_id, result, correlation_id, metadata)
                    VALUES
                        (gen_random_uuid(), :tenant, NULL, 'manual.note',
                         'attempt', :attempt, 'success', gen_random_uuid(),
                         CAST(:metadata AS jsonb))
                """),
                {
                    "tenant": tenant,
                    "attempt": attempt_id,
                    "metadata": (
                        '{"status": "graded", "answer_key": {"correct": "a"}, '
                        '"response": "secret", "nested": {"token": "x"}}'
                    ),
                },
            )

        audit_path = f"{API}/tenants/{tenant}/audit"
        assert teacher.get(audit_path).status_code == 403
        assert supervisor.get(audit_path).status_code == 403
        for actor in (admin, director):
            response = actor.get(audit_path)
            assert response.status_code == 200, response.text
            events = response.json()
            assert len(events) == 2
            for event in events:
                assert set(event) == AUDIT_FIELDS
            sanitized = next(
                event for event in events if event["action"] == "manual.note"
            )
            assert sanitized["metadata"] == {"status": "graded", "nested": {}}
            assert "answer_key" not in response.text
            assert "secret" not in response.text
        limited = admin.get(f"{API}/tenants/{tenant}/audit?limit=1")
        assert limited.status_code == 200, limited.text
        assert len(limited.json()) == 1
        assert admin.get(f"{API}/tenants/{tenant}/audit?limit=0").status_code == 422


def test_panel_requires_a_real_assignment_and_group(scenario) -> None:
    app, ids, emails, engine = scenario
    tenant = ids["north"]
    with ExitStack() as stack:
        teacher = stack.enter_context(TestClient(app, base_url=ORIGIN))
        admin = stack.enter_context(TestClient(app, base_url=ORIGIN))
        login(teacher, emails["teacher"], tenant)
        admin_csrf = login(admin, emails["admin"], tenant)
        assert (
            teacher.get(
                f"{API}/tenants/{tenant}/assignments/{uuid4()}/attempts"
            ).status_code
            == 404
        )
        assert (
            admin.get(
                f"{API}/tenants/{tenant}/assignments/{uuid4()}/attempts"
            ).status_code
            == 404
        )
        assert (
            teacher.get(f"{API}/tenants/{tenant}/groups/{uuid4()}/grades").status_code
            == 404
        )
        empty = teacher.get(
            f"{API}/tenants/{tenant}/groups/{ids['group_teacher']}/grades"
        )
        assert empty.status_code == 200
        assert empty.text == (
            "external_id,first,last,status,earned,max,score\r\n"
            "00123,Ana,Lopez,absent,,,\r\n"
            "00124,Beto,Ruiz,absent,,,\r\n"
            "00125,Carla,Sur,absent,,,\r\n"
            "00127,Elena,Torres,absent,,,\r\n"
            "00128,Franco,Umanzor,absent,,,\r\n"
            "00126,Diego,Vega,absent,,,\r\n"
        )
        assert (
            admin.get(
                f"{API}/tenants/{tenant}/groups/{ids['group_teacher']}/grades"
            ).status_code
            == 200
        )
        assert (
            admin.post(
                f"{API}/tenants/{tenant}/attempts/{uuid4()}/grade",
                headers=write_headers(admin_csrf),
            ).status_code
            == 403
        )
