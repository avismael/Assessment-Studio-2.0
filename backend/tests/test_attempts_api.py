from contextlib import ExitStack
from datetime import datetime, timedelta, timezone
from hashlib import sha256
from os import environ
from pathlib import Path
from re import fullmatch
from uuid import uuid4

import pytest
from alembic import command
from alembic.config import Config
from fastapi.testclient import TestClient
from sqlalchemy import create_engine, text

API = "/api/v1"
ORIGIN = "https://demo.example.test"
PASSWORD = "synthetic test credential"

PIN_FIELDS = {"student_id", "external_id", "first_name", "last_name", "pin"}
ACCESS_FIELDS = {
    "first_name",
    "last_name",
    "assignment_id",
    "starts_at",
    "ends_at",
    "csrf_token",
    "expires_at",
}
ATTEMPT_FIELDS = {
    "attempt_id",
    "status",
    "started_at",
    "deadline_at",
    "submitted_at",
    "assignment_code",
    "items",
    "answers",
}
ITEM_FIELDS = {
    "item_id",
    "position",
    "type",
    "stem",
    "body",
    "points",
    "max_points",
}
ANSWER_FIELDS = {"item_id", "response", "revision", "server_received_at"}
SAVED_FIELDS = {"item_id", "revision", "server_received_at"}
RECEIPT_FIELDS = {
    "attempt_id",
    "submitted_at",
    "exam_version",
    "status",
    "assignment_code",
}


@pytest.fixture
def scenario():
    url = environ.get("TEST_DATABASE_URL")
    if not url:
        pytest.skip("Set TEST_DATABASE_URL to a disposable PostgreSQL database")

    from app.auth.domain import hash_password
    from app.main import create_app

    schema = f"attempts_api_{uuid4().hex}"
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
                    "south_admin",
                    "math",
                    "science",
                    "math_south",
                    "group_teacher",
                    "group_teacher2",
                    "group_south",
                    "student_one",
                    "student_two",
                    "student_south",
                )
            }
            emails = {
                "teacher": "teacher@example.test",
                "teacher2": "teacher2@example.test",
                "admin": "admin@example.test",
                "director": "director@example.test",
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
                    "(:student_one, :north, '00123', 'Ana', 'Lopez'), "
                    "(:student_two, :north, '00124', 'Beto', 'Ruiz'), "
                    "(:student_south, :south, '00123', 'Carla', 'Sur')"
                ),
                ids,
            )
            conn.execute(
                text(
                    "INSERT INTO enrollments (id, tenant_id, group_id, student_id) "
                    "VALUES (gen_random_uuid(), :north, :group_teacher, "
                    ":student_one), (gen_random_uuid(), :north, :group_teacher, "
                    ":student_two), (gen_random_uuid(), :south, :group_south, "
                    ":student_south)"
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


def make_question(client: TestClient, csrf: str, tenant_id, subject_id, stem: str):
    response = client.post(
        f"{API}/tenants/{tenant_id}/questions",
        json={
            "subject_id": str(subject_id),
            "type": "true_false",
            "stem": stem,
            "points": "2.50",
            "bloom": "apply",
            "difficulty": 3,
            "tags": ["synthetic"],
            "body": {},
            "answer_key": {"correct": True},
        },
        headers=write_headers(csrf),
    )
    assert response.status_code == 201, response.text
    return response.json()


def exam_version_id(engine, tenant_id, assessment_id) -> str:
    with engine.connect() as conn:
        return str(
            conn.execute(
                text(
                    "SELECT id FROM exam_versions "
                    "WHERE tenant_id = :tenant AND assessment_id = :assessment "
                    "AND version = 1"
                ),
                {"tenant": tenant_id, "assessment": assessment_id},
            ).scalar_one()
        )


def make_exam(
    client: TestClient,
    csrf: str,
    ids,
    engine,
    *,
    group: str = "group_teacher",
    questions: int = 1,
    duration: int = 3600,
    attempts: int = 2,
    policy: dict | None = None,
    starts_at: datetime | None = None,
    ends_at: datetime | None = None,
) -> dict:
    tenant_id = ids["north"]
    now = datetime.now(timezone.utc)
    start = starts_at or now - timedelta(minutes=5)
    end = ends_at or now + timedelta(hours=2)
    created = client.post(
        f"{API}/tenants/{tenant_id}/assessments",
        json={"subject_id": str(ids["math"]), "name": "Evaluación sintética"},
        headers=write_headers(csrf),
    )
    assert created.status_code == 201, created.text
    assessment_id = created.json()["id"]
    items = []
    for position in range(questions):
        question = make_question(
            client,
            csrf,
            tenant_id,
            ids["math"],
            f"Enunciado sintético {position}",
        )
        items.append(
            {
                "question_version_id": question["version_id"],
                "position": position,
                "max_points": "2.00",
            }
        )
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
    exam_version = exam_version_id(engine, tenant_id, assessment_id)
    assignment = client.post(
        f"{API}/tenants/{tenant_id}/assignments",
        json={
            "group_id": str(ids[group]),
            "exam_version_id": exam_version,
            "starts_at": start.isoformat(),
            "ends_at": end.isoformat(),
            "duration_seconds": duration,
            "max_attempts": attempts,
            "policy": policy or {"order": "fixed", "feedback": "score"},
        },
        headers=write_headers(csrf),
    )
    assert assignment.status_code == 201, assignment.text
    return assignment.json()


def generate_pins(client: TestClient, csrf: str, tenant_id) -> dict[str, dict]:
    listing = client.get(f"{API}/tenants/{tenant_id}/assignments")
    assert listing.status_code == 200, listing.text
    assignment_id = listing.json()[0]["id"]
    response = client.post(
        f"{API}/tenants/{tenant_id}/assignments/{assignment_id}/pins",
        headers=write_headers(csrf),
    )
    assert response.status_code == 200, response.text
    return {row["external_id"]: row for row in response.json()}


def access(client: TestClient, slug: str, code: str, nie: str, pin: str):
    return client.post(
        f"{API}/student/access",
        json={
            "tenant_slug": slug,
            "assignment_code": code,
            "nie": nie,
            "pin": pin,
        },
    )


def grant(client: TestClient, slug: str, code: str, nie: str, pins: dict) -> str:
    response = access(client, slug, code, nie, pins[nie]["pin"])
    assert response.status_code == 200, response.text
    return response.json()["csrf_token"]


def start(client: TestClient, csrf: str):
    return client.post(f"{API}/student/attempts", headers=write_headers(csrf))


def begin(client: TestClient, slug: str, assignment: dict, nie: str, pins: dict):
    csrf = grant(client, slug, assignment["code"], nie, pins)
    response = start(client, csrf)
    assert response.status_code == 200, response.text
    return csrf, response.json()


def answer(client: TestClient, csrf: str, attempt_id: str, item_id: str, body):
    return client.put(
        f"{API}/student/attempts/{attempt_id}/answers/{item_id}",
        json=body,
        headers=write_headers(csrf),
    )


def submit(
    client: TestClient,
    csrf: str,
    attempt_id: str,
    key: str | None,
    body: dict | None = None,
):
    headers = write_headers(csrf)
    if key is not None:
        headers["Idempotency-Key"] = key
    return client.post(
        f"{API}/student/attempts/{attempt_id}/submit", headers=headers, json=body
    )


def counts(engine) -> tuple[int, ...]:
    with engine.connect() as conn:
        return tuple(
            conn.execute(text(f"SELECT count(*) FROM {table}")).scalar_one()
            for table in (
                "enrollment_pins",
                "access_sessions",
                "attempts",
                "attempt_items",
                "answers",
                "idempotency_records",
            )
        )


def test_teacher_pins_are_hashed_rotated_and_scoped(scenario) -> None:
    app, ids, emails, engine = scenario
    with ExitStack() as stack:
        teacher = stack.enter_context(TestClient(app, base_url=ORIGIN))
        teacher2 = stack.enter_context(TestClient(app, base_url=ORIGIN))
        admin = stack.enter_context(TestClient(app, base_url=ORIGIN))
        director = stack.enter_context(TestClient(app, base_url=ORIGIN))
        south = stack.enter_context(TestClient(app, base_url=ORIGIN))
        csrf = login(teacher, emails["teacher"], ids["north"])
        csrf2 = login(teacher2, emails["teacher2"], ids["north"])
        admin_csrf = login(admin, emails["admin"], ids["north"])
        director_csrf = login(director, emails["director"], ids["north"])
        south_csrf = login(south, emails["south_admin"], ids["south"])
        assignment = make_exam(teacher, csrf, ids, engine, questions=2)
        path = f"{API}/tenants/{ids['north']}/assignments/{assignment['id']}/pins"

        for actor, token, status, code in (
            (teacher2, csrf2, 404, "assignment_not_found"),
            (admin, admin_csrf, 403, "permission_denied"),
            (director, director_csrf, 403, "permission_denied"),
            (south, south_csrf, 404, "tenant_not_found"),
        ):
            response = actor.post(path, headers=write_headers(token))
            assert response.status_code == status, response.text
            assert response.json()["code"] == code
        for headers, code in (
            ({"X-CSRF-Token": csrf}, "invalid_origin"),
            ({"Origin": ORIGIN}, "invalid_csrf"),
        ):
            response = teacher.post(path, headers=headers)
            assert response.status_code == 403
            assert response.json()["code"] == code
        assert (
            teacher.post(
                f"{API}/tenants/{ids['north']}/assignments/{uuid4()}/pins",
                headers=write_headers(csrf),
            ).status_code
            == 404
        )
        assert counts(engine)[0] == 0

        first = teacher.post(path, headers=write_headers(csrf))
        assert first.status_code == 200, first.text
        rows = first.json()
        assert len(rows) == 2
        assert [row["external_id"] for row in rows] == ["00123", "00124"]
        for row in rows:
            assert set(row) == PIN_FIELDS
            assert fullmatch(r"^[A-Za-z0-9_-]{12}$", row["pin"])
        assert rows[0]["first_name"] == "Ana"
        assert rows[0]["last_name"] == "Lopez"
        assert rows[0]["pin"] != rows[1]["pin"]

        with engine.connect() as conn:
            stored = conn.execute(
                text("""
                    SELECT pin_digest, octet_length(pin_digest) AS size,
                           rotated_at, to_jsonb(p)::text AS body
                    FROM enrollment_pins AS p
                    ORDER BY created_at, id
                """)
            ).all()
        assert len(stored) == 2
        for row in stored:
            assert row.size == 32
            assert row.rotated_at is None
        assert {bytes(row.pin_digest) for row in stored} == {
            sha256(row["pin"].encode()).digest() for row in rows
        }
        assert all(
            pin["pin"] not in stored_row.body for pin in rows for stored_row in stored
        )

        second = teacher.post(path, headers=write_headers(csrf))
        assert second.status_code == 200, second.text
        rotated = second.json()
        assert [row["external_id"] for row in rotated] == ["00123", "00124"]
        assert {row["pin"] for row in rotated}.isdisjoint({row["pin"] for row in rows})
        with engine.connect() as conn:
            assert (
                conn.execute(
                    text("""
                        SELECT count(*) FROM enrollment_pins
                        WHERE rotated_at IS NOT NULL
                    """)
                ).scalar_one()
                == 2
            )

        student = stack.enter_context(TestClient(app, base_url=ORIGIN))
        old = access(student, "north", assignment["code"], "00123", rows[0]["pin"])
        assert old.status_code == 401
        assert old.json()["code"] == "invalid_access"
        fresh = access(student, "north", assignment["code"], "00123", rotated[0]["pin"])
        assert fresh.status_code == 200, fresh.text


def test_access_is_generic_and_uses_a_separate_cookie(scenario) -> None:
    app, ids, emails, engine = scenario
    with ExitStack() as stack:
        teacher = stack.enter_context(TestClient(app, base_url=ORIGIN))
        csrf = login(teacher, emails["teacher"], ids["north"])
        assignment = make_exam(teacher, csrf, ids, engine, questions=2)
        pins = generate_pins(teacher, csrf, ids["north"])

        student = stack.enter_context(TestClient(app, base_url=ORIGIN))
        failures = [
            access(
                student, "unknown", assignment["code"], "00123", pins["00123"]["pin"]
            ),
            access(student, "north", "BADCODE", "00123", pins["00123"]["pin"]),
            access(student, "north", assignment["code"], "99999", pins["00123"]["pin"]),
            access(student, "north", assignment["code"], "00123", "wrong-pin-value"),
        ]
        for failure in failures:
            assert failure.status_code == 401
            assert failure.json()["code"] == "invalid_access"
        assert len({repr(failure.json()) for failure in failures}) == 1
        assert "00123" not in failures[0].text

        response = access(
            student, "north", assignment["code"], "00123", pins["00123"]["pin"]
        )
        assert response.status_code == 200, response.text
        body = response.json()
        assert set(body) == ACCESS_FIELDS
        assert body["first_name"] == "Ana"
        assert body["last_name"] == "Lopez"
        assert body["assignment_id"] == assignment["id"]
        assert fullmatch(r"^[0-9a-f]{64}$", body["csrf_token"])
        assert "00123" not in response.text
        assert "student_id" not in response.text
        assert "answer_key" not in response.text
        assert "correct" not in response.text

        cookie = response.headers["set-cookie"]
        assert "__Host-student_session=" in cookie
        assert "__Host-staff_session" not in cookie
        assert "HttpOnly" in cookie
        assert "Secure" in cookie
        assert "Path=/" in cookie
        assert "SameSite=strict" in cookie
        assert "Max-Age=1800" in cookie

        raw_token = student.cookies.get("__Host-student_session")
        with engine.connect() as conn:
            stored = conn.execute(
                text(
                    "SELECT token_digest, to_jsonb(s)::text AS body "
                    "FROM access_sessions AS s"
                )
            ).one()
        assert bytes(stored.token_digest) == sha256(raw_token.encode()).digest()
        assert raw_token not in stored.body

        staff_attempt = teacher.post(
            f"{API}/student/attempts", headers=write_headers(csrf)
        )
        assert staff_attempt.status_code == 401
        assert staff_attempt.json()["code"] == "invalid_session"
        assert teacher.get(f"{API}/student/attempts/{uuid4()}").status_code == 401
        assert student.get(f"{API}/auth/me").status_code == 401
        assert student.get(f"{API}/auth/me").json()["code"] == "invalid_session"
        assert (
            student.get(f"{API}/tenants/{ids['north']}/assignments").status_code == 401
        )


def test_start_resume_items_and_server_deadline(scenario) -> None:
    app, ids, emails, engine = scenario
    with ExitStack() as stack:
        teacher = stack.enter_context(TestClient(app, base_url=ORIGIN))
        csrf = login(teacher, emails["teacher"], ids["north"])
        assignment = make_exam(teacher, csrf, ids, engine, questions=2)
        pins = generate_pins(teacher, csrf, ids["north"])

        student = stack.enter_context(TestClient(app, base_url=ORIGIN))
        student_csrf, attempt = begin(student, "north", assignment, "00123", pins)
        assert set(attempt) == ATTEMPT_FIELDS
        assert attempt["status"] == "active"
        assert attempt["assignment_code"] == assignment["code"]
        assert attempt["submitted_at"] is None
        assert attempt["answers"] == []
        assert [item["position"] for item in attempt["items"]] == [0, 1]
        for item in attempt["items"]:
            assert set(item) == ITEM_FIELDS
            assert item["type"] == "true_false"
            assert item["points"] == "2.50"
            assert item["max_points"] == "2.00"
            assert item["body"] == {}
        assert "answer_key" not in str(attempt)
        assert "correct" not in str(attempt)

        started = datetime.fromisoformat(attempt["started_at"])
        deadline = datetime.fromisoformat(attempt["deadline_at"])
        ends = datetime.fromisoformat(assignment["ends_at"])
        assert deadline - started == timedelta(seconds=3600)
        assert deadline <= ends

        injected = student.post(
            f"{API}/student/attempts",
            json={"deadline_at": (started + timedelta(days=1)).isoformat()},
            headers=write_headers(student_csrf),
        )
        assert injected.status_code == 200, injected.text
        assert injected.json()["attempt_id"] == attempt["attempt_id"]
        assert injected.json()["deadline_at"] == attempt["deadline_at"]
        assert counts(engine)[2] == 1

        with engine.begin() as conn:
            conn.execute(
                text(
                    "UPDATE access_sessions SET expires_at = "
                    "now() - interval '1 second'"
                )
            )
        assert (
            student.get(f"{API}/student/attempts/{attempt['attempt_id']}").status_code
            == 401
        )
        resumed_csrf = grant(student, "north", assignment["code"], "00123", pins)
        resumed = start(student, resumed_csrf)
        assert resumed.status_code == 200, resumed.text
        assert resumed.json()["attempt_id"] == attempt["attempt_id"]
        assert counts(engine)[2] == 1
        student_csrf = resumed_csrf

        with engine.begin() as conn:
            conn.execute(
                text(
                    "UPDATE attempts SET started_at = now() - "
                    "interval '2 hours', deadline_at = now() - "
                    "interval '1 hour' WHERE id = :id"
                ),
                {"id": attempt["attempt_id"]},
            )
        expired = student.get(f"{API}/student/attempts/{attempt['attempt_id']}")
        assert expired.status_code == 200
        assert expired.json()["status"] == "expired"
        assert "answer_key" not in expired.text
        assert "correct" not in expired.text
        late = answer(
            student,
            student_csrf,
            attempt["attempt_id"],
            attempt["items"][0]["item_id"],
            {"response": {"value": True}},
        )
        assert late.status_code == 409
        assert late.json()["code"] == "attempt_expired"
        late_submit = submit(
            student, student_csrf, attempt["attempt_id"], "late-submit-key"
        )
        assert late_submit.status_code == 409
        assert late_submit.json()["code"] == "attempt_expired"
        with engine.connect() as conn:
            assert (
                conn.execute(
                    text("SELECT status FROM attempts WHERE id = :id"),
                    {"id": attempt["attempt_id"]},
                ).scalar_one()
                == "expired"
            )
            assert (
                conn.execute(text("SELECT count(*) FROM attempt_items")).scalar_one()
                == 2
            )


def test_window_and_attempt_limits_with_accommodation(scenario) -> None:
    app, ids, emails, engine = scenario
    with ExitStack() as stack:
        teacher = stack.enter_context(TestClient(app, base_url=ORIGIN))
        csrf = login(teacher, emails["teacher"], ids["north"])
        now = datetime.now(timezone.utc)
        single = make_exam(teacher, csrf, ids, engine, attempts=1)
        future = make_exam(
            teacher,
            csrf,
            ids,
            engine,
            duration=60,
            starts_at=now + timedelta(hours=1),
            ends_at=now + timedelta(hours=2),
        )
        past = make_exam(
            teacher,
            csrf,
            ids,
            engine,
            duration=60,
            starts_at=now - timedelta(hours=2),
            ends_at=now - timedelta(hours=1),
        )
        capped = make_exam(
            teacher,
            csrf,
            ids,
            engine,
            duration=1000,
            ends_at=now + timedelta(seconds=1500),
        )
        pins = generate_pins(teacher, csrf, ids["north"])
        with engine.begin() as conn:
            conn.execute(
                text("""
                    UPDATE enrollments SET accommodation =
                        '{"extra_time_percent": 100}'::jsonb
                    WHERE student_id = :student
                """),
                {"student": ids["student_one"]},
            )

        student = stack.enter_context(TestClient(app, base_url=ORIGIN))
        single_csrf, attempt = begin(student, "north", single, "00123", pins)
        assert (
            submit(
                student, single_csrf, attempt["attempt_id"], "single-attempt-key"
            ).status_code
            == 200
        )
        assert start(student, single_csrf).status_code == 409
        assert start(student, single_csrf).json()["code"] == "attempt_limit_reached"

        closed = access(student, "north", future["code"], "00123", pins["00123"]["pin"])
        assert closed.status_code == 403
        assert closed.json()["code"] == "assignment_closed"
        ended = access(student, "north", past["code"], "00123", pins["00123"]["pin"])
        assert ended.status_code == 403
        assert ended.json()["code"] == "assignment_closed"

        capped_csrf, capped_attempt = begin(student, "north", capped, "00123", pins)
        assert datetime.fromisoformat(capped_attempt["deadline_at"]) == (
            datetime.fromisoformat(capped["ends_at"])
        )

        other = stack.enter_context(TestClient(app, base_url=ORIGIN))
        other_csrf, plain_attempt = begin(other, "north", capped, "00124", pins)
        assert datetime.fromisoformat(
            plain_attempt["deadline_at"]
        ) - datetime.fromisoformat(plain_attempt["started_at"]) == timedelta(
            seconds=1000
        )

        with engine.begin() as conn:
            conn.execute(
                text("""
                    UPDATE assignments
                    SET starts_at = now() + interval '1 hour',
                        ends_at = now() + interval '2 hours'
                    WHERE id = :id
                """),
                {"id": capped["id"]},
            )
        closed_start = start(student, capped_csrf)
        assert closed_start.status_code == 403
        assert closed_start.json()["code"] == "assignment_closed"
        assert start(other, other_csrf).status_code == 403


def test_answers_autosave_revisions_and_conflicts(scenario) -> None:
    app, ids, emails, engine = scenario
    with ExitStack() as stack:
        teacher = stack.enter_context(TestClient(app, base_url=ORIGIN))
        csrf = login(teacher, emails["teacher"], ids["north"])
        assignment = make_exam(teacher, csrf, ids, engine, questions=2)
        pins = generate_pins(teacher, csrf, ids["north"])
        student = stack.enter_context(TestClient(app, base_url=ORIGIN))
        student_csrf, attempt = begin(student, "north", assignment, "00123", pins)
        attempt_id = attempt["attempt_id"]
        first_item = attempt["items"][0]["item_id"]
        second_item = attempt["items"][1]["item_id"]

        first = answer(
            student, student_csrf, attempt_id, first_item, {"response": {"a": 1}}
        )
        assert first.status_code == 200, first.text
        assert set(first.json()) == SAVED_FIELDS
        assert first.json()["item_id"] == first_item
        assert first.json()["revision"] == 1

        second = answer(
            student,
            student_csrf,
            attempt_id,
            first_item,
            {"response": {"a": 2}, "expected_revision": 1},
        )
        assert second.status_code == 200, second.text
        assert second.json()["revision"] == 2

        conflict = answer(
            student,
            student_csrf,
            attempt_id,
            first_item,
            {"response": {"a": 3}, "expected_revision": 1},
        )
        assert conflict.status_code == 409
        assert conflict.json()["code"] == "revision_conflict"

        loaded = student.get(f"{API}/student/attempts/{attempt_id}")
        assert loaded.status_code == 200
        assert "answer_key" not in loaded.text
        assert "correct" not in loaded.text
        saved = loaded.json()["answers"]
        assert len(saved) == 1
        assert set(saved[0]) == ANSWER_FIELDS
        assert saved[0]["response"] == {"a": 2}
        assert saved[0]["revision"] == 2

        fresh = answer(
            student,
            student_csrf,
            attempt_id,
            second_item,
            {"response": [True], "expected_revision": 0},
        )
        assert fresh.status_code == 200, fresh.text
        assert fresh.json()["revision"] == 1
        stale = answer(
            student,
            student_csrf,
            attempt_id,
            second_item,
            {"response": [False], "expected_revision": 5},
        )
        assert stale.status_code == 409

        for payload in (
            {"response": "plain text"},
            {"response": 5},
            {"response": None},
            {"response": {"a": 1}, "extra": True},
            {"response": {"a": 1}, "expected_revision": True},
        ):
            rejected = answer(student, student_csrf, attempt_id, first_item, payload)
            assert rejected.status_code == 422, (payload, rejected.text)
        missing = answer(
            student, student_csrf, attempt_id, str(uuid4()), {"response": {"a": 1}}
        )
        assert missing.status_code == 404
        assert missing.json()["code"] == "item_not_found"

        for headers, code in (
            ({"X-CSRF-Token": student_csrf}, "invalid_origin"),
            ({"Origin": ORIGIN}, "invalid_csrf"),
            (write_headers(csrf), "invalid_csrf"),
        ):
            denied = student.put(
                f"{API}/student/attempts/{attempt_id}/answers/{first_item}",
                json={"response": {"a": 9}},
                headers=headers,
            )
            assert denied.status_code == 403
            assert denied.json()["code"] == code

        with engine.connect() as conn:
            assert conn.execute(text("SELECT count(*) FROM answers")).scalar_one() == 2
            revision = conn.execute(
                text("SELECT revision FROM answers WHERE attempt_item_id = :item"),
                {"item": first_item},
            ).scalar_one()
            assert revision == 2


def test_submit_idempotency_receipt_and_expired_submission(scenario) -> None:
    app, ids, emails, engine = scenario
    with ExitStack() as stack:
        teacher = stack.enter_context(TestClient(app, base_url=ORIGIN))
        csrf = login(teacher, emails["teacher"], ids["north"])
        assignment = make_exam(teacher, csrf, ids, engine, questions=2, attempts=3)
        pins = generate_pins(teacher, csrf, ids["north"])
        student = stack.enter_context(TestClient(app, base_url=ORIGIN))
        student_csrf, attempt = begin(student, "north", assignment, "00123", pins)
        attempt_id = attempt["attempt_id"]
        item_id = attempt["items"][0]["item_id"]
        assert (
            answer(
                student, student_csrf, attempt_id, item_id, {"response": {"a": 1}}
            ).status_code
            == 200
        )

        missing_key = submit(student, student_csrf, attempt_id, None)
        assert missing_key.status_code == 422
        assert missing_key.json()["code"] == "invalid_idempotency_key"
        short_key = submit(student, student_csrf, attempt_id, "short")
        assert short_key.status_code == 422
        assert (
            student.get(f"{API}/student/attempts/{attempt_id}").json()["status"]
            == "active"
        )
        assert counts(engine)[5] == 0

        key = "submit-key-00000001"
        receipt = submit(student, student_csrf, attempt_id, key)
        assert receipt.status_code == 200, receipt.text
        body = receipt.json()
        assert set(body) == RECEIPT_FIELDS
        assert body["attempt_id"] == attempt_id
        assert body["exam_version"] == 1
        assert body["status"] == "submitted"
        assert body["assignment_code"] == assignment["code"]
        assert "answer_key" not in receipt.text
        assert "correct" not in receipt.text
        assert "score" not in receipt.text

        repeated = submit(student, student_csrf, attempt_id, key)
        assert repeated.status_code == 200
        assert repeated.json() == body

        state = student.get(f"{API}/student/attempts/{attempt_id}")
        assert state.status_code == 200
        assert state.json()["status"] == "submitted"
        assert len(state.json()["answers"]) == 1
        stored_receipt = student.get(f"{API}/student/attempts/{attempt_id}/receipt")
        assert stored_receipt.status_code == 200
        assert stored_receipt.json() == body

        closed = answer(
            student, student_csrf, attempt_id, item_id, {"response": {"a": 2}}
        )
        assert closed.status_code == 409
        assert closed.json()["code"] == "attempt_closed"

        different = submit(student, student_csrf, attempt_id, "submit-key-00000002")
        assert different.status_code == 409
        assert different.json()["code"] == "submit_conflict"

        second = start(student, student_csrf)
        assert second.status_code == 200, second.text
        second_attempt = second.json()
        assert second_attempt["attempt_id"] != attempt_id
        assert second_attempt["status"] == "active"
        active_receipt = student.get(
            f"{API}/student/attempts/{second_attempt['attempt_id']}/receipt"
        )
        assert active_receipt.status_code == 409
        assert active_receipt.json()["code"] == "receipt_unavailable"

        second_item = second_attempt["items"][0]["item_id"]
        assert (
            answer(
                student,
                student_csrf,
                second_attempt["attempt_id"],
                second_item,
                {"response": {"a": 4}},
            ).status_code
            == 200
        )
        with engine.begin() as conn:
            conn.execute(
                text(
                    "UPDATE attempts SET started_at = now() - "
                    "interval '2 hours', deadline_at = now() - "
                    "interval '1 hour' WHERE id = :id"
                ),
                {"id": second_attempt["attempt_id"]},
            )
        expired = submit(
            student, student_csrf, second_attempt["attempt_id"], "submit-key-00000003"
        )
        assert expired.status_code == 409
        assert expired.json()["code"] == "attempt_expired"
        with engine.connect() as conn:
            assert (
                conn.execute(
                    text("SELECT status FROM attempts WHERE id = :id"),
                    {"id": second_attempt["attempt_id"]},
                ).scalar_one()
                == "expired"
            )
            assert (
                conn.execute(
                    text(
                        "SELECT count(*) FROM answers AS a "
                        "JOIN attempt_items AS i ON i.id = a.attempt_item_id "
                        "WHERE i.attempt_id = :id"
                    ),
                    {"id": second_attempt["attempt_id"]},
                ).scalar_one()
                == 1
            )
            assert (
                conn.execute(
                    text("SELECT count(*) FROM idempotency_records")
                ).scalar_one()
                == 1
            )
        assert (
            student.get(
                f"{API}/student/attempts/{second_attempt['attempt_id']}/receipt"
            ).status_code
            == 409
        )

        third = start(student, student_csrf)
        assert third.status_code == 200, third.text
        third_id = third.json()["attempt_id"]
        body_key = "submit-key-00000004"
        with_body = submit(
            student, student_csrf, third_id, body_key, {"acknowledged": True}
        )
        assert with_body.status_code == 200, with_body.text
        same_body = submit(
            student, student_csrf, third_id, body_key, {"acknowledged": True}
        )
        assert same_body.status_code == 200
        assert same_body.json() == with_body.json()
        other_body = submit(
            student, student_csrf, third_id, body_key, {"acknowledged": False}
        )
        assert other_body.status_code == 409
        assert other_body.json()["code"] == "submit_conflict"
        with engine.connect() as conn:
            assert (
                conn.execute(
                    text("SELECT count(*) FROM idempotency_records")
                ).scalar_one()
                == 2
            )


def test_cross_student_and_tenant_isolation(scenario) -> None:
    app, ids, emails, engine = scenario
    with ExitStack() as stack:
        teacher = stack.enter_context(TestClient(app, base_url=ORIGIN))
        csrf = login(teacher, emails["teacher"], ids["north"])
        assignment = make_exam(teacher, csrf, ids, engine, questions=2)
        pins = generate_pins(teacher, csrf, ids["north"])
        first = stack.enter_context(TestClient(app, base_url=ORIGIN))
        second = stack.enter_context(TestClient(app, base_url=ORIGIN))
        south = stack.enter_context(TestClient(app, base_url=ORIGIN))
        first_csrf, attempt = begin(first, "north", assignment, "00123", pins)
        second_csrf = grant(second, "north", assignment["code"], "00124", pins)

        for response in (
            second.get(f"{API}/student/attempts/{attempt['attempt_id']}"),
            second.get(f"{API}/student/attempts/{attempt['attempt_id']}/receipt"),
            answer(
                second,
                second_csrf,
                attempt["attempt_id"],
                attempt["items"][0]["item_id"],
                {"response": {"a": 1}},
            ),
            submit(second, second_csrf, attempt["attempt_id"], "cross-student-key"),
        ):
            assert response.status_code == 404
            assert response.json()["code"] == "attempt_not_found"

        foreign = access(
            south, "south", assignment["code"], "00123", pins["00123"]["pin"]
        )
        assert foreign.status_code == 401
        assert foreign.json()["code"] == "invalid_access"
        assert (
            first.get(f"{API}/student/attempts/{uuid4()}").json()["code"]
            == "attempt_not_found"
        )
        assert first_csrf


def test_access_rate_limit_is_per_peer(scenario) -> None:
    app, ids, emails, engine = scenario
    with ExitStack() as stack:
        teacher = stack.enter_context(TestClient(app, base_url=ORIGIN))
        csrf = login(teacher, emails["teacher"], ids["north"])
        assignment = make_exam(teacher, csrf, ids, engine)
        pins = generate_pins(teacher, csrf, ids["north"])
        student = stack.enter_context(TestClient(app, base_url=ORIGIN))

        for _ in range(10):
            response = access(
                student, "north", assignment["code"], "00123", "wrong-pin-value"
            )
            assert response.status_code == 401
        limited = access(
            student, "north", assignment["code"], "00123", pins["00123"]["pin"]
        )
        assert limited.status_code == 429
        assert limited.json()["code"] == "access_limited"
        assert int(limited.headers["retry-after"]) >= 1
        assert (
            access(
                student, "north", assignment["code"], "00123", pins["00123"]["pin"]
            ).status_code
            == 429
        )
        with engine.connect() as conn:
            assert (
                conn.execute(text("SELECT count(*) FROM access_sessions")).scalar_one()
                == 0
            )


def test_student_mutations_require_origin_and_csrf(scenario) -> None:
    app, ids, emails, engine = scenario
    with ExitStack() as stack:
        teacher = stack.enter_context(TestClient(app, base_url=ORIGIN))
        csrf = login(teacher, emails["teacher"], ids["north"])
        assignment = make_exam(teacher, csrf, ids, engine)
        pins = generate_pins(teacher, csrf, ids["north"])
        student = stack.enter_context(TestClient(app, base_url=ORIGIN))
        student_csrf = grant(student, "north", assignment["code"], "00123", pins)

        cases = (
            ({"X-CSRF-Token": student_csrf}, "invalid_origin"),
            (
                {"Origin": "https://other.example.test", "X-CSRF-Token": student_csrf},
                "invalid_origin",
            ),
            ({"Origin": ORIGIN}, "invalid_csrf"),
            (write_headers(csrf), "invalid_csrf"),
        )
        for headers, code in cases:
            response = student.post(f"{API}/student/attempts", headers=headers)
            assert response.status_code == 403
            assert response.json()["code"] == code
        with engine.connect() as conn:
            assert conn.execute(text("SELECT count(*) FROM attempts")).scalar_one() == 0

        started = start(student, student_csrf)
        assert started.status_code == 200
        attempt = started.json()
        unauthenticated = TestClient(app, base_url=ORIGIN).get(
            f"{API}/student/attempts/{attempt['attempt_id']}"
        )
        assert unauthenticated.status_code == 401
        tampered = TestClient(app, base_url=ORIGIN)
        tampered.cookies.set("__Host-student_session", "x" * 43)
        assert (
            tampered.get(f"{API}/student/attempts/{attempt['attempt_id']}").status_code
            == 401
        )
        plain = student.get(f"{API}/student/attempts/{attempt['attempt_id']}")
        assert plain.status_code == 200
        assert plain.json()["attempt_id"] == attempt["attempt_id"]


def test_submit_idempotency_key_is_scoped_per_attempt(scenario) -> None:
    app, ids, emails, engine = scenario
    with ExitStack() as stack:
        teacher = stack.enter_context(TestClient(app, base_url=ORIGIN))
        csrf = login(teacher, emails["teacher"], ids["north"])
        assignment = make_exam(teacher, csrf, ids, engine, questions=1, attempts=2)
        pins = generate_pins(teacher, csrf, ids["north"])
        student = stack.enter_context(TestClient(app, base_url=ORIGIN))
        student_csrf, first = begin(student, "north", assignment, "00123", pins)
        key = "submit-key-shared-01"
        first_receipt = submit(student, student_csrf, first["attempt_id"], key)
        assert first_receipt.status_code == 200
        second = start(student, student_csrf)
        assert second.status_code == 200
        second_attempt = second.json()
        second_receipt = submit(
            student, student_csrf, second_attempt["attempt_id"], key
        )
        assert second_receipt.status_code == 200, second_receipt.text
        assert second_receipt.json()["attempt_id"] == second_attempt["attempt_id"]
        assert second_receipt.json() != first_receipt.json()


def test_pin_rotation_revokes_existing_access_sessions(scenario) -> None:
    app, ids, emails, engine = scenario
    with ExitStack() as stack:
        teacher = stack.enter_context(TestClient(app, base_url=ORIGIN))
        csrf = login(teacher, emails["teacher"], ids["north"])
        assignment = make_exam(teacher, csrf, ids, engine, questions=1)
        pins = generate_pins(teacher, csrf, ids["north"])
        student = stack.enter_context(TestClient(app, base_url=ORIGIN))
        student_csrf, attempt = begin(student, "north", assignment, "00123", pins)
        rotated = teacher.post(
            f"{API}/tenants/{ids['north']}/assignments/{assignment['id']}/pins",
            headers=write_headers(csrf),
        )
        assert rotated.status_code == 200
        revoked = student.get(f"{API}/student/attempts/{attempt['attempt_id']}")
        assert revoked.status_code == 401
        assert revoked.json()["code"] == "invalid_session"
        fresh = access(
            student, "north", assignment["code"], "00123", rotated.json()[0]["pin"]
        )
        assert fresh.status_code == 200
        assert (
            student.get(f"{API}/student/attempts/{attempt['attempt_id']}").status_code
            == 200
        )
