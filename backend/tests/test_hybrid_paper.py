from contextlib import ExitStack
from datetime import datetime, timedelta, timezone
from decimal import Decimal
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

SHEET_FIELDS = {
    "id",
    "code",
    "variant_id",
    "variant_label",
    "student",
    "attempt_id",
    "attempt_status",
}
STUDENT_FIELDS = {"id", "external_id", "first_name", "last_name"}
PAPER_FIELDS = {
    "code",
    "assignment_id",
    "assignment_code",
    "exam_version_id",
    "variant_id",
    "variant_label",
    "student",
    "attempt",
}
ATTEMPT_FIELDS = {"id", "status", "earned_points", "max_points", "score"}
ENTRY_FIELDS = {
    "sheet_code",
    "attempt_id",
    "status",
    "earned_points",
    "max_points",
    "score",
    "graded_at",
    "item_count",
    "outcome",
}


@pytest.fixture
def scenario():
    url = environ.get("TEST_DATABASE_URL")
    if not url:
        pytest.skip("Set TEST_DATABASE_URL to a disposable PostgreSQL database")

    from app.auth.domain import hash_password
    from app.main import create_app

    schema = f"hybrid_paper_{uuid4().hex}"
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
    stem: str,
    answer_key: dict,
) -> str:
    response = client.post(
        f"{API}/tenants/{tenant_id}/questions",
        json={
            "subject_id": str(subject_id),
            "type": "single_choice",
            "stem": stem,
            "points": "5.00",
            "bloom": "apply",
            "difficulty": 3,
            "tags": ["synthetic"],
            "body": {
                "options": [
                    {"id": "a", "text": "Opción A"},
                    {"id": "b", "text": "Opción B"},
                    {"id": "c", "text": "Opción C"},
                ]
            },
            "answer_key": answer_key,
        },
        headers=write_headers(csrf),
    )
    assert response.status_code == 201, response.text
    return response.json()["version_id"]


def make_exam(client: TestClient, csrf: str, ids) -> dict:
    tenant_id = ids["north"]
    now = datetime.now(timezone.utc)
    created = client.post(
        f"{API}/tenants/{tenant_id}/assessments",
        json={"subject_id": str(ids["math"]), "name": "Evaluación sintética"},
        headers=write_headers(csrf),
    )
    assert created.status_code == 201, created.text
    assessment_id = created.json()["id"]
    versions = [
        make_question(
            client,
            csrf,
            tenant_id,
            ids["math"],
            stem="Pregunta uno",
            answer_key={"correct": "a"},
        ),
        make_question(
            client,
            csrf,
            tenant_id,
            ids["math"],
            stem="Pregunta dos",
            answer_key={"correct": "b"},
        ),
    ]
    version = client.post(
        f"{API}/tenants/{tenant_id}/assessments/{assessment_id}/versions",
        json={
            "items": [
                {
                    "question_version_id": question,
                    "position": position,
                    "max_points": "5.00",
                }
                for position, question in enumerate(versions)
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
    return {**assignment.json(), "question_versions": versions}


def create_variant(client, csrf, tenant_id, assignment_id, label="A") -> dict:
    response = client.post(
        f"{API}/tenants/{tenant_id}/assignments/{assignment_id}/variants",
        json={"labels": [label]},
        headers=write_headers(csrf),
    )
    assert response.status_code == 201, response.text
    return response.json()[0]


def variant_detail(client, tenant_id, assignment_id, variant_id) -> dict:
    response = client.get(
        f"{API}/tenants/{tenant_id}/assignments/{assignment_id}/variants/{variant_id}"
    )
    assert response.status_code == 200, response.text
    return response.json()


def generate_sheets(client, csrf, tenant_id, assignment_id, variant_id) -> list:
    response = client.post(
        f"{API}/tenants/{tenant_id}/assignments/{assignment_id}/sheets/generate",
        json={"variant_id": variant_id},
        headers=write_headers(csrf),
    )
    assert response.status_code == 201, response.text
    return response.json()


def enter(client, csrf, tenant_id, code, key, answers):
    return client.post(
        f"{API}/tenants/{tenant_id}/paper/sheets/{code}/entries",
        json={"answers": answers},
        headers=write_headers(csrf, **{"Idempotency-Key": key}),
    )


def counts(engine) -> dict[str, int]:
    tables = (
        "paper_sheets",
        "paper_entries",
        "attempts",
        "attempt_items",
        "answers",
        "grade_revisions",
        "audit_events",
    )
    with engine.connect() as conn:
        return {
            table: conn.execute(text(f"SELECT count(*) FROM {table}")).scalar_one()
            for table in tables
        }


def _assignment_sheet(client, csrf, tenant_id, assignment_id, variant_id, student_id):
    return client.post(
        f"{API}/tenants/{tenant_id}/assignments/{assignment_id}/sheets",
        json={"variant_id": variant_id, "student_id": student_id},
        headers=write_headers(csrf),
    )


def assign_sheet(client, csrf, tenant_id, sheet_id, student_id):
    return client.post(
        f"{API}/tenants/{tenant_id}/paper/sheets/{sheet_id}/assign",
        json={"student_id": str(student_id)},
        headers=write_headers(csrf),
    )


def test_first_entry_creates_and_grades_the_paper_attempt(scenario) -> None:
    app, ids, emails, engine = scenario
    tenant = ids["north"]
    with ExitStack() as stack:
        teacher = stack.enter_context(TestClient(app, base_url=ORIGIN))
        csrf = login(teacher, emails["teacher"], tenant)
        assignment = make_exam(teacher, csrf, ids)
        variant = create_variant(teacher, csrf, tenant, assignment["id"])
        sheets = generate_sheets(teacher, csrf, tenant, assignment["id"], variant["id"])
        assert len(sheets) == 4
        codes = [sheet["code"] for sheet in sheets]
        assert len(set(codes)) == 4
        for sheet in sheets:
            assert set(sheet) == SHEET_FIELDS
            assert len(sheet["code"]) == 10
            assert set(sheet["student"]) == STUDENT_FIELDS

        detail = variant_detail(teacher, tenant, assignment["id"], variant["id"])
        by_question = {item["question_version_id"]: item for item in detail["items"]}
        question_one, question_two = assignment["question_versions"]
        item_one = by_question[question_one]
        item_two = by_question[question_two]
        assert {item_one["position"], item_two["position"]} == {0, 1}

        sheet = next(row for row in sheets if row["student"]["external_id"] == "00123")
        code = sheet["code"]
        paper = teacher.get(f"{API}/tenants/{tenant}/paper/sheets/{code}")
        assert paper.status_code == 200, paper.text
        view = paper.json()
        assert set(view) == PAPER_FIELDS
        assert view["code"] == code
        assert view["variant_label"] == "A"
        assert view["assignment_code"] == assignment["code"]
        assert view["student"]["external_id"] == "00123"
        assert view["attempt"] is None

        answers = [
            {"item_id": item_one["item_id"], "response": {"option_id": "a"}},
            {"item_id": item_two["item_id"], "response": {"option_id": "a"}},
        ]
        response = enter(teacher, csrf, tenant, code, "entry-key-0001", answers)
        assert response.status_code == 200, response.text
        result = response.json()
        assert set(result) == ENTRY_FIELDS
        assert result["sheet_code"] == code
        assert result["status"] == "graded"
        assert result["earned_points"] == "5.00"
        assert result["max_points"] == "10.00"
        assert result["score"] == "5.0"
        assert result["item_count"] == 2
        assert result["outcome"] == "created"
        assert result["graded_at"] is not None

        with engine.connect() as conn:
            attempt = conn.execute(
                text("""
                    SELECT id, status, attempt_no, submitted_at, last_seen_at
                    FROM attempts WHERE id = :id
                """),
                {"id": result["attempt_id"]},
            ).one()
            assert attempt.status == "graded"
            assert attempt.attempt_no == 1
            assert attempt.submitted_at is not None
            assert attempt.last_seen_at is not None
            item_rows = conn.execute(
                text("""
                    SELECT question_version_id, position, max_points
                    FROM attempt_items WHERE attempt_id = :id
                    ORDER BY position
                """),
                {"id": result["attempt_id"]},
            ).all()
            answer_rows = conn.execute(
                text("""
                    SELECT i.position, a.revision, a.response
                    FROM answers AS a
                    JOIN attempt_items AS i ON i.id = a.attempt_item_id
                    WHERE i.attempt_id = :id
                    ORDER BY i.position
                """),
                {"id": result["attempt_id"]},
            ).all()
            revisions = conn.execute(
                text("""
                    SELECT i.position, gr.source, gr.status, gr.points
                    FROM grade_revisions AS gr
                    JOIN answers AS a ON a.id = gr.answer_id
                    JOIN attempt_items AS i ON i.id = a.attempt_item_id
                    WHERE i.attempt_id = :id
                    ORDER BY i.position
                """),
                {"id": result["attempt_id"]},
            ).all()
            audit = conn.execute(
                text("""
                    SELECT actor_user_id, action, target_type, target_id,
                           result, metadata
                    FROM audit_events WHERE tenant_id = :tenant
                """),
                {"tenant": tenant},
            ).one()
        assert [(str(row[0]), row[1]) for row in item_rows] == [
            (item["question_version_id"], item["position"]) for item in detail["items"]
        ]
        expected_answers = sorted(
            (item["position"], 1) for item in (item_one, item_two)
        )
        assert [(row[0], row[1]) for row in answer_rows] == expected_answers
        expected_revisions = sorted(
            [
                (item_one["position"], "objective", "confirmed", Decimal("5.00")),
                (item_two["position"], "objective", "confirmed", Decimal("0.00")),
            ]
        )
        assert [(row[0], row[1], row[2], row[3]) for row in revisions] == (
            expected_revisions
        )
        assert audit.action == "paper.entry"
        assert audit.target_type == "paper_sheet"
        assert str(audit.target_id) == sheet["id"]
        assert audit.actor_user_id == ids["teacher"]
        assert audit.result == "success"
        assert audit.metadata == {
            "sheet_code": code,
            "item_count": 2,
            "outcome": "created",
            "attempt_id": result["attempt_id"],
        }

        after = counts(engine)
        repeated = enter(teacher, csrf, tenant, code, "entry-key-0001", answers)
        assert repeated.status_code == 200, repeated.text
        assert repeated.json() == result
        assert counts(engine) == after

        conflict = enter(
            teacher,
            csrf,
            tenant,
            code,
            "entry-key-0001",
            [
                {"item_id": item_one["item_id"], "response": {"option_id": "b"}},
                {"item_id": item_two["item_id"], "response": {"option_id": "a"}},
            ],
        )
        assert conflict.status_code == 409, conflict.text
        assert conflict.json()["code"] == "entry_conflict"
        assert counts(engine) == after

        corrected = enter(
            teacher,
            csrf,
            tenant,
            code,
            "entry-key-0002",
            [
                {"item_id": item_one["item_id"], "response": {"option_id": "a"}},
                {"item_id": item_two["item_id"], "response": {"option_id": "b"}},
            ],
        )
        assert corrected.status_code == 200, corrected.text
        corrected_result = corrected.json()
        assert corrected_result["earned_points"] == "10.00"
        assert corrected_result["score"] == "10.0"
        assert corrected_result["outcome"] == "corrected"

        with engine.connect() as conn:
            revisions = conn.execute(
                text("""
                    SELECT i.position, gr.points
                    FROM grade_revisions AS gr
                    JOIN answers AS a ON a.id = gr.answer_id
                    JOIN attempt_items AS i ON i.id = a.attempt_item_id
                    WHERE i.attempt_id = :id
                    ORDER BY i.position, gr.created_at, gr.id
                """),
                {"id": result["attempt_id"]},
            ).all()
            answer_revisions = conn.execute(
                text("""
                    SELECT i.position, a.revision
                    FROM answers AS a
                    JOIN attempt_items AS i ON i.id = a.attempt_item_id
                    WHERE i.attempt_id = :id ORDER BY i.position
                """),
                {"id": result["attempt_id"]},
            ).all()
            audit_rows = conn.execute(
                text("""
                    SELECT metadata FROM audit_events WHERE tenant_id = :tenant
                    ORDER BY created_at, id
                """),
                {"tenant": tenant},
            ).all()
        revision_history: dict[int, list[Decimal]] = {}
        for row in revisions:
            revision_history.setdefault(row[0], []).append(row[1])
        assert revision_history[item_one["position"]] == [Decimal("5.00")]
        assert revision_history[item_two["position"]] == [
            Decimal("0.00"),
            Decimal("5.00"),
        ]
        revision_by_position = {row[0]: row[1] for row in answer_revisions}
        assert revision_by_position == {
            item_one["position"]: 1,
            item_two["position"]: 2,
        }
        assert [row.metadata["outcome"] for row in audit_rows] == [
            "created",
            "corrected",
        ]

        before_invalid = counts(engine)
        for key, payload, status in (
            (
                "entry-key-0003",
                [
                    {
                        "item_id": item_one["item_id"],
                        "response": None,
                    }
                ],
                422,
            ),
            ("entry-key-0004", [{"item_id": str(uuid4()), "response": {}}], 422),
            (
                "entry-key-0005",
                [
                    {"item_id": item_one["item_id"], "response": {}},
                    {"item_id": item_one["item_id"], "response": {}},
                ],
                422,
            ),
        ):
            invalid = enter(teacher, csrf, tenant, code, key, payload)
            assert invalid.status_code == status, (key, invalid.text)
            assert counts(engine) == before_invalid
        with engine.connect() as conn:
            totals = conn.execute(
                text(
                    "SELECT earned_points, max_points, score FROM attempts "
                    "WHERE id = :id"
                ),
                {"id": result["attempt_id"]},
            ).one()
        assert tuple(totals) == (
            Decimal("10.00"),
            Decimal("10.00"),
            Decimal("10.0"),
        )


def test_unassigned_sheet_and_invalid_keys_are_rejected(scenario) -> None:
    app, ids, emails, engine = scenario
    tenant = ids["north"]
    with ExitStack() as stack:
        teacher = stack.enter_context(TestClient(app, base_url=ORIGIN))
        csrf = login(teacher, emails["teacher"], tenant)
        assignment = make_exam(teacher, csrf, ids)
        variant = create_variant(teacher, csrf, tenant, assignment["id"])
        blank = _assignment_sheet(
            teacher, csrf, tenant, assignment["id"], variant["id"], None
        )
        assert blank.status_code == 201, blank.text
        assert blank.json()["student"] is None
        code = blank.json()["code"]
        detail = variant_detail(teacher, tenant, assignment["id"], variant["id"])
        answers = [
            {"item_id": detail["items"][0]["item_id"], "response": {"option_id": "a"}}
        ]
        response = enter(teacher, csrf, tenant, code, "entry-key-0006", answers)
        assert response.status_code == 422, response.text
        assert response.json()["code"] == "invalid_entry"
        with engine.connect() as conn:
            assert conn.execute(text("SELECT count(*) FROM attempts")).scalar_one() == 0

        sheet = _assignment_sheet(
            teacher,
            csrf,
            tenant,
            assignment["id"],
            variant["id"],
            str(ids["student_one"]),
        )
        assert sheet.status_code == 201, sheet.text
        code = sheet.json()["code"]
        for key in (None, "short"):
            headers = write_headers(csrf)
            if key is not None:
                headers["Idempotency-Key"] = key
            invalid = teacher.post(
                f"{API}/tenants/{tenant}/paper/sheets/{code}/entries",
                json={"answers": answers},
                headers=headers,
            )
            assert invalid.status_code == 422, invalid.text
            assert invalid.json()["code"] in (
                "invalid_idempotency_key",
                "invalid_request",
            )
        repeated_codes = generate_sheets(
            teacher, csrf, tenant, assignment["id"], variant["id"]
        )
        assert len(repeated_codes) == 4
        assert len({row["id"] for row in repeated_codes}) == 4
        with engine.connect() as conn:
            assert (
                conn.execute(
                    text(
                        "SELECT count(*) FROM paper_sheets "
                        "WHERE assignment_id = :id AND variant_id = :variant "
                        "AND student_id IS NOT NULL"
                    ),
                    {"id": assignment["id"], "variant": variant["id"]},
                ).scalar_one()
                == 4
            )


def test_assign_sheet_student_before_and_after_entry(scenario) -> None:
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
        assignment = make_exam(teacher, csrf, ids)
        variant = create_variant(teacher, csrf, tenant, assignment["id"])
        blank = _assignment_sheet(
            teacher, csrf, tenant, assignment["id"], variant["id"], None
        )
        assert blank.status_code == 201, blank.text
        sheet = blank.json()
        sheet_id = sheet["id"]
        code = sheet["code"]
        sheets_path = f"{API}/tenants/{tenant}/assignments/{assignment['id']}/sheets"
        paper_path = f"{API}/tenants/{tenant}/paper/sheets/{code}"
        assign_path = f"{API}/tenants/{tenant}/paper/sheets/{sheet_id}/assign"

        assert sheet["student"] is None
        assert sheet["attempt_status"] == "unassigned"
        listing = teacher.get(sheets_path)
        assert listing.status_code == 200, listing.text
        listed = next(row for row in listing.json() if row["code"] == code)
        assert listed["student"] is None
        assert listed["attempt_status"] == "unassigned"
        detail = teacher.get(paper_path)
        assert detail.status_code == 200, detail.text
        assert detail.json()["student"] is None
        assert detail.json()["attempt"] is None

        assigned = assign_sheet(teacher, csrf, tenant, sheet_id, ids["student_one"])
        assert assigned.status_code == 200, assigned.text
        assert assigned.json()["student"]["external_id"] == "00123"
        assert assigned.json()["attempt"] is None

        reassigned = assign_sheet(teacher, csrf, tenant, sheet_id, ids["student_two"])
        assert reassigned.status_code == 200, reassigned.text
        assert reassigned.json()["student"]["external_id"] == "00124"

        outside = assign_sheet(teacher, csrf, tenant, sheet_id, ids["student_south"])
        assert outside.status_code == 422, outside.text
        assert outside.json()["code"] == "invalid_sheet"

        for actor, token, status, code_name in (
            (teacher2, csrf2, 404, "assignment_not_found"),
            (admin, admin_csrf, 403, "permission_denied"),
            (director, director_csrf, 403, "permission_denied"),
            (supervisor, supervisor_csrf, 403, "permission_denied"),
            (south, south_csrf, 404, "tenant_not_found"),
        ):
            response = actor.post(
                assign_path,
                json={"student_id": str(ids["student_three"])},
                headers=write_headers(token),
            )
            assert response.status_code == status, response.text
            assert response.json()["code"] == code_name
        assert (
            teacher.post(
                f"{API}/tenants/{ids['south']}/paper/sheets/{sheet_id}/assign",
                json={"student_id": str(ids["student_south"])},
                headers=write_headers(csrf),
            ).status_code
            == 404
        )
        for headers, expected in (
            ({"X-CSRF-Token": csrf}, "invalid_origin"),
            ({"Origin": ORIGIN}, "invalid_csrf"),
        ):
            response = teacher.post(
                assign_path,
                json={"student_id": str(ids["student_three"])},
                headers=headers,
            )
            assert response.status_code == 403
            assert response.json()["code"] == expected

        variant_items = variant_detail(
            teacher, tenant, assignment["id"], variant["id"]
        )["items"]
        answers = [
            {
                "item_id": variant_items[0]["item_id"],
                "response": {"option_id": "a"},
            }
        ]
        entered = enter(teacher, csrf, tenant, code, "assign-key-0001", answers)
        assert entered.status_code == 200, entered.text
        assert entered.json()["status"] == "graded"

        blocked = assign_sheet(teacher, csrf, tenant, sheet_id, ids["student_three"])
        assert blocked.status_code == 409, blocked.text
        assert blocked.json()["code"] == "sheet_already_entered"
        after = teacher.get(paper_path)
        assert after.status_code == 200, after.text
        assert after.json()["student"]["external_id"] == "00124"
        assert after.json()["attempt"]["status"] == "graded"

        with engine.connect() as conn:
            events = conn.execute(
                text("""
                    SELECT actor_user_id, target_type, target_id, metadata
                    FROM audit_events
                    WHERE tenant_id = :tenant AND action = 'paper.assign'
                    ORDER BY created_at, id
                """),
                {"tenant": tenant},
            ).all()
        assert len(events) == 2
        assert [row.metadata["outcome"] for row in events] == [
            "assigned",
            "reassigned",
        ]
        assert events[0].metadata["previous_student_id"] is None
        assert events[1].metadata["previous_student_id"] == str(ids["student_one"])
        assert events[0].metadata["sheet_code"] == code
        for row in events:
            assert row.actor_user_id == ids["teacher"]
            assert row.target_type == "paper_sheet"
            assert str(row.target_id) == sheet_id


def test_paper_permissions_and_cross_tenant(scenario) -> None:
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
        assignment = make_exam(teacher, csrf, ids)
        variant = create_variant(teacher, csrf, tenant, assignment["id"])
        sheets = generate_sheets(teacher, csrf, tenant, assignment["id"], variant["id"])
        code = sheets[0]["code"]
        detail = variant_detail(teacher, tenant, assignment["id"], variant["id"])
        answers = [
            {"item_id": detail["items"][0]["item_id"], "response": {"option_id": "a"}}
        ]
        paper_path = f"{API}/tenants/{tenant}/paper/sheets/{code}"
        entry_path = f"{paper_path}/entries"
        sheets_path = f"{API}/tenants/{tenant}/assignments/{assignment['id']}/sheets"

        for actor, status in ((admin, 200), (director, 200)):
            response = actor.get(paper_path)
            assert response.status_code == status, response.text
            assert response.json()["code"] == code
            listing = actor.get(sheets_path)
            assert listing.status_code == 200, listing.text
            assert len(listing.json()) == 4
            assert (
                actor.post(
                    entry_path,
                    json={"answers": answers},
                    headers=write_headers(
                        admin_csrf if actor is admin else director_csrf,
                        **{"Idempotency-Key": "entry-key-0007"},
                    ),
                ).status_code
                == 403
            )
        for actor, status in ((teacher2, 404), (supervisor, 403)):
            assert actor.get(paper_path).status_code == status
        for actor, token, status in (
            (teacher2, csrf2, 404),
            (supervisor, supervisor_csrf, 403),
            (south, south_csrf, 404),
        ):
            response = actor.post(
                entry_path,
                json={"answers": answers},
                headers=write_headers(token, **{"Idempotency-Key": "entry-key-0008"}),
            )
            assert response.status_code == status, response.text
        assert (
            south.get(f"{API}/tenants/{ids['south']}/paper/sheets/{code}").status_code
            == 404
        )
        for headers, expected in (
            ({"X-CSRF-Token": csrf}, "invalid_origin"),
            ({"Origin": ORIGIN}, "invalid_csrf"),
        ):
            response = teacher.post(
                entry_path,
                json={"answers": answers},
                headers={
                    **headers,
                    "Idempotency-Key": "entry-key-0009",
                },
            )
            assert response.status_code == 403
            assert response.json()["code"] == expected
        assert teacher.get(sheets_path).json()[0]["attempt_status"] == "absent"
        with engine.connect() as conn:
            assert (
                conn.execute(text("SELECT count(*) FROM paper_entries")).scalar_one()
                == 0
            )
            assert conn.execute(text("SELECT count(*) FROM attempts")).scalar_one() == 0
