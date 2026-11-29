from contextlib import ExitStack
from datetime import datetime, timedelta, timezone
from os import environ
from pathlib import Path
from uuid import uuid4

import pytest
from alembic import command as alembic_command
from alembic.config import Config
from fastapi.testclient import TestClient
from sqlalchemy import create_engine, text

API = "/api/v1"
ORIGIN = "https://demo.example.test"
PASSWORD = "synthetic test credential"

SUPPORT_FIELDS = {
    "attempt_id",
    "status",
    "paused",
    "paused_at",
    "extra_attempts",
    "deadline_at",
    "messages",
}
MESSAGE_FIELDS = {"id", "body", "created_at", "acknowledged_at"}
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


@pytest.fixture
def scenario():
    yield from support_environment()


def support_environment():
    url = environ.get("TEST_DATABASE_URL")
    if not url:
        pytest.skip("Set TEST_DATABASE_URL to a disposable PostgreSQL database")

    from app.auth.domain import hash_password
    from app.main import create_app

    schema = f"support_{uuid4().hex}"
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
            alembic_command.upgrade(config, "head")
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
                    "committee",
                    "south_admin",
                    "south_teacher",
                    "math",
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
                "supervisor": "supervisor@example.test",
                "committee": "committee@example.test",
                "south_admin": "south@example.test",
                "south_teacher": "south.teacher@example.test",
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
                ("committee", "north", "committee"),
                ("south_admin", "south", "admin"),
                ("south_teacher", "south", "teacher"),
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
                    "(:group_teacher2, :north, :math, :teacher2, 2026, '8', 'B'), "
                    "(:group_south, :south, :math_south, :south_teacher, 2026, "
                    "'7', 'A')"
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


def make_question(
    client: TestClient,
    csrf: str,
    tenant_id,
    subject_id,
    stem: str,
    *,
    qtype: str = "true_false",
    points: str = "2.50",
    body: dict | None = None,
    answer_key: dict | None = None,
):
    response = client.post(
        f"{API}/tenants/{tenant_id}/questions",
        json={
            "subject_id": str(subject_id),
            "type": qtype,
            "stem": stem,
            "points": points,
            "bloom": "apply",
            "difficulty": 3,
            "tags": ["synthetic"],
            "body": body or {},
            "answer_key": answer_key or {"correct": True},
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
    tenant: str = "north",
    subject: str = "math",
    group: str = "group_teacher",
    questions: int = 2,
    duration: int = 3600,
    attempts: int = 2,
    starts_at: datetime | None = None,
    ends_at: datetime | None = None,
) -> dict:
    tenant_id = ids[tenant]
    current = datetime.now(timezone.utc)
    start = starts_at or current - timedelta(minutes=5)
    end = ends_at or current + timedelta(hours=2)
    created = client.post(
        f"{API}/tenants/{tenant_id}/assessments",
        json={"subject_id": str(ids[subject]), "name": "Evaluación sintética"},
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
            ids[subject],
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
            "policy": {"order": "fixed", "feedback": "score"},
        },
        headers=write_headers(csrf),
    )
    assert assignment.status_code == 201, assignment.text
    return assignment.json()


def generate_pins(client: TestClient, csrf: str, tenant_id, assignment_id) -> dict:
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
    key: str,
    body: dict | None = None,
):
    return client.post(
        f"{API}/student/attempts/{attempt_id}/submit",
        headers=write_headers(csrf, **{"Idempotency-Key": key}),
        json=body or {},
    )


def event(
    kind: str,
    occurred_at: datetime | None = None,
    payload: dict | None = None,
    event_id=None,
) -> dict:
    return {
        "event_id": str(event_id or uuid4()),
        "type": kind,
        "occurred_at": (occurred_at or datetime.now(timezone.utc)).isoformat(),
        "payload": payload or {},
    }


def post_events(
    client: TestClient,
    csrf: str,
    attempt_id: str,
    events: list[dict],
    *,
    origin: bool = True,
    csrf_header: bool = True,
):
    headers = {}
    if origin:
        headers["Origin"] = ORIGIN
    if csrf_header:
        headers["X-CSRF-Token"] = csrf
    return client.post(
        f"{API}/student/attempts/{attempt_id}/events",
        json={"events": events},
        headers=headers,
    )


def support_state(client: TestClient, attempt_id: str):
    return client.get(f"{API}/student/attempts/{attempt_id}/support")


def acknowledge(client: TestClient, csrf: str, attempt_id: str, message_id: str):
    return client.post(
        f"{API}/student/attempts/{attempt_id}/messages/{message_id}/ack",
        headers=write_headers(csrf),
    )


def command(
    client: TestClient,
    csrf: str,
    tenant_id,
    attempt_id: str,
    key: str,
    kind: str,
    motive: str = "Synthetic motive",
    payload: dict | None = None,
):
    return client.post(
        f"{API}/tenants/{tenant_id}/attempts/{attempt_id}/commands",
        headers=write_headers(csrf, **{"Idempotency-Key": key}),
        json={"kind": kind, "motive": motive, "payload": payload or {}},
    )


def counts(engine, tables: tuple[str, ...]) -> tuple[int, ...]:
    with engine.connect() as conn:
        return tuple(
            conn.execute(text(f"SELECT count(*) FROM {table}")).scalar_one()
            for table in tables
        )


def test_events_deduplicate_and_aggregate_incidents(scenario) -> None:
    app, ids, emails, engine = scenario
    with ExitStack() as stack:
        teacher = stack.enter_context(TestClient(app, base_url=ORIGIN))
        csrf = login(teacher, emails["teacher"], ids["north"])
        assignment = make_exam(teacher, csrf, ids, engine)
        pins = generate_pins(teacher, csrf, ids["north"], assignment["id"])
        student = stack.enter_context(TestClient(app, base_url=ORIGIN))
        student_csrf, attempt = begin(student, "north", assignment, "00123", pins)
        attempt_id = attempt["attempt_id"]
        assert set(attempt) == ATTEMPT_FIELDS

        current = datetime.now(timezone.utc)
        first = [
            event("visibility_hidden", current, {"source": "synthetic"}),
            event("visibility_hidden", current + timedelta(seconds=1)),
        ]
        response = post_events(student, student_csrf, attempt_id, first)
        assert response.status_code == 200, response.text
        body = response.json()
        assert body["accepted"] == 2
        assert body["duplicates"] == 0
        assert len(body["incidents"]) == 1
        incident = body["incidents"][0]
        assert set(incident) == {"id", "kind", "state", "occurrences"}
        assert incident["kind"] == "focus_lost"
        assert incident["state"] == "open"
        assert incident["occurrences"] == 2

        replay = post_events(student, student_csrf, attempt_id, first)
        assert replay.status_code == 200, replay.text
        replay_body = replay.json()
        assert replay_body["accepted"] == 0
        assert replay_body["duplicates"] == 2
        assert replay_body["incidents"][0]["occurrences"] == 2
        assert counts(engine, ("attempt_events", "incidents", "attempt_commands")) == (
            2,
            1,
            0,
        )

        mapping = [
            ("fullscreen_exit", "focus_lost"),
            ("heartbeat_missed", "connection_lost"),
            ("network_lost", "connection_lost"),
            ("camera_unavailable", "camera_issue"),
            ("permission_denied", "camera_issue"),
            ("preflight_failed", "preflight_issue"),
        ]
        mapped = [
            event(kind, current + timedelta(seconds=index + 2))
            for index, (kind, _) in enumerate(mapping)
        ]
        response = post_events(student, student_csrf, attempt_id, mapped)
        assert response.status_code == 200, response.text
        by_kind = {
            item["kind"]: item["occurrences"] for item in response.json()["incidents"]
        }
        assert by_kind == {
            "focus_lost": 3,
            "connection_lost": 2,
            "camera_issue": 2,
            "preflight_issue": 1,
        }

        informational = [
            event("visibility_visible", current + timedelta(seconds=20)),
            event("fullscreen_enter", current + timedelta(seconds=21)),
            event("network_restored", current + timedelta(seconds=22)),
        ]
        response = post_events(student, student_csrf, attempt_id, informational)
        assert response.status_code == 200, response.text
        assert response.json()["accepted"] == 3
        assert {
            item["kind"]: item["occurrences"] for item in response.json()["incidents"]
        } == by_kind

        with engine.connect() as conn:
            status = conn.execute(
                text("SELECT status FROM attempts WHERE id = :attempt"),
                {"attempt": attempt_id},
            ).scalar_one()
            types = (
                conn.execute(
                    text(
                        "SELECT type FROM attempt_events "
                        "WHERE attempt_id = :attempt ORDER BY received_at, id"
                    ),
                    {"attempt": attempt_id},
                )
                .scalars()
                .all()
            )
        assert status == "active"
        assert set(types) <= {
            "visibility_hidden",
            "visibility_visible",
            "fullscreen_exit",
            "fullscreen_enter",
            "heartbeat_missed",
            "network_lost",
            "network_restored",
            "camera_unavailable",
            "permission_denied",
            "preflight_failed",
        }


def test_event_validation_is_atomic_and_bounded(scenario) -> None:
    app, ids, emails, engine = scenario
    with ExitStack() as stack:
        teacher = stack.enter_context(TestClient(app, base_url=ORIGIN))
        csrf = login(teacher, emails["teacher"], ids["north"])
        assignment = make_exam(teacher, csrf, ids, engine)
        pins = generate_pins(teacher, csrf, ids["north"], assignment["id"])
        student = stack.enter_context(TestClient(app, base_url=ORIGIN))
        student_csrf, attempt = begin(student, "north", assignment, "00123", pins)
        attempt_id = attempt["attempt_id"]
        current = datetime.now(timezone.utc)

        def rejected(events: list[dict], code: str = "invalid_event") -> None:
            response = post_events(student, student_csrf, attempt_id, events)
            assert response.status_code == 422, response.text
            assert response.json()["code"] == code
            assert counts(engine, ("attempt_events", "incidents")) == (0, 0)

        rejected([], "invalid_request")
        rejected(
            [event("visibility_hidden") for _ in range(51)],
            "invalid_request",
        )
        rejected([event("unknown_signal")])
        rejected([event("visibility_hidden", payload={"blob": "x" * 2100})])
        rejected(
            [
                event("visibility_hidden"),
                {
                    "event_id": str(uuid4()),
                    "type": "visibility_hidden",
                    "occurred_at": "not-a-timestamp",
                    "payload": {},
                },
            ],
            "invalid_request",
        )
        rejected(
            [
                {
                    "event_id": str(uuid4()),
                    "type": "visibility_hidden",
                    "occurred_at": "2026-01-01T00:00:00",
                    "payload": {},
                }
            ],
            "invalid_request",
        )
        rejected(
            [
                event("visibility_hidden"),
                {
                    "event_id": str(uuid4()),
                    "type": "visibility_hidden",
                    "occurred_at": current.isoformat(),
                    "payload": {},
                },
                {
                    "event_id": str(uuid4()),
                    "type": "unknown_signal",
                    "occurred_at": current.isoformat(),
                    "payload": {},
                },
            ]
        )

        repeated = event("visibility_hidden", current)
        response = post_events(student, student_csrf, attempt_id, [repeated, repeated])
        assert response.status_code == 200, response.text
        assert response.json()["accepted"] == 1
        assert response.json()["duplicates"] == 1


def test_events_require_own_attempt_csrf_and_an_active_attempt(scenario) -> None:
    app, ids, emails, engine = scenario
    with ExitStack() as stack:
        teacher = stack.enter_context(TestClient(app, base_url=ORIGIN))
        csrf = login(teacher, emails["teacher"], ids["north"])
        assignment = make_exam(teacher, csrf, ids, engine)
        pins = generate_pins(teacher, csrf, ids["north"], assignment["id"])

        first = stack.enter_context(TestClient(app, base_url=ORIGIN))
        first_csrf, first_attempt = begin(first, "north", assignment, "00123", pins)
        second = stack.enter_context(TestClient(app, base_url=ORIGIN))
        second_csrf, second_attempt = begin(second, "north", assignment, "00124", pins)
        attempt_id = first_attempt["attempt_id"]

        foreign = post_events(
            second, second_csrf, attempt_id, [event("visibility_hidden")]
        )
        assert foreign.status_code == 404
        assert foreign.json()["code"] == "attempt_not_found"

        south_teacher = stack.enter_context(TestClient(app, base_url=ORIGIN))
        south_csrf = login(south_teacher, emails["south_teacher"], ids["south"])
        south_assignment = make_exam(
            south_teacher,
            south_csrf,
            ids,
            engine,
            tenant="south",
            subject="math_south",
            group="group_south",
        )
        south_pins = generate_pins(
            south_teacher, south_csrf, ids["south"], south_assignment["id"]
        )
        south_student = stack.enter_context(TestClient(app, base_url=ORIGIN))
        south_student_csrf, _ = begin(
            south_student, "south", south_assignment, "00123", south_pins
        )
        cross_tenant = post_events(
            south_student,
            south_student_csrf,
            attempt_id,
            [event("visibility_hidden")],
        )
        assert cross_tenant.status_code == 404
        assert cross_tenant.json()["code"] == "attempt_not_found"

        for headers, code in (
            ({"X-CSRF-Token": first_csrf}, "invalid_origin"),
            ({"Origin": ORIGIN}, "invalid_csrf"),
        ):
            response = first.post(
                f"{API}/student/attempts/{attempt_id}/events",
                json={"events": [event("visibility_hidden")]},
                headers=headers,
            )
            assert response.status_code == 403
            assert response.json()["code"] == code

        staff_cookie = post_events(
            teacher, csrf, attempt_id, [event("visibility_hidden")]
        )
        assert staff_cookie.status_code == 401
        assert staff_cookie.json()["code"] == "invalid_session"
        assert counts(engine, ("attempt_events", "incidents")) == (0, 0)

        response = submit(first, first_csrf, attempt_id, "submit-key-0001")
        assert response.status_code == 200, response.text
        closed = post_events(
            first, first_csrf, attempt_id, [event("visibility_hidden")]
        )
        assert closed.status_code == 409
        assert closed.json()["code"] == "attempt_closed"
        assert counts(engine, ("attempt_events", "incidents")) == (0, 0)

        with engine.begin() as conn:
            conn.execute(
                text(
                    "UPDATE attempts SET started_at = now() - interval '2 hours', "
                    "deadline_at = now() - interval '1 hour' "
                    "WHERE id = :attempt"
                ),
                {"attempt": second_attempt["attempt_id"]},
            )
        other = post_events(
            second,
            second_csrf,
            second_attempt["attempt_id"],
            [event("visibility_hidden")],
        )
        assert other.status_code == 409
        assert other.json()["code"] == "attempt_closed"
        with engine.connect() as conn:
            expired_status = conn.execute(
                text("SELECT status FROM attempts WHERE id = :attempt"),
                {"attempt": second_attempt["attempt_id"]},
            ).scalar_one()
        assert expired_status == "expired"
        assert counts(engine, ("attempt_events", "incidents")) == (0, 0)


def test_student_support_state_messages_and_ack(scenario) -> None:
    app, ids, emails, engine = scenario
    with ExitStack() as stack:
        teacher = stack.enter_context(TestClient(app, base_url=ORIGIN))
        csrf = login(teacher, emails["teacher"], ids["north"])
        assignment = make_exam(teacher, csrf, ids, engine)
        pins = generate_pins(teacher, csrf, ids["north"], assignment["id"])
        student = stack.enter_context(TestClient(app, base_url=ORIGIN))
        student_csrf, attempt = begin(student, "north", assignment, "00123", pins)
        attempt_id = attempt["attempt_id"]

        initial = support_state(student, attempt_id)
        assert initial.status_code == 200, initial.text
        body = initial.json()
        assert set(body) == SUPPORT_FIELDS
        assert body["attempt_id"] == attempt_id
        assert body["status"] == "active"
        assert body["paused"] is False
        assert body["paused_at"] is None
        assert body["extra_attempts"] == 0
        assert body["messages"] == []

        created = command(
            teacher,
            csrf,
            ids["north"],
            attempt_id,
            "message-key-0001",
            "message",
            payload={"body": "Mensaje sintético"},
        )
        assert created.status_code == 200, created.text
        message_id = created.json()["result"]["message_id"]

        current = support_state(student, attempt_id).json()
        assert len(current["messages"]) == 1
        message = current["messages"][0]
        assert set(message) == MESSAGE_FIELDS
        assert message["id"] == message_id
        assert message["body"] == "Mensaje sintético"
        assert message["acknowledged_at"] is None

        acked = acknowledge(student, student_csrf, attempt_id, message_id)
        assert acked.status_code == 200, acked.text
        assert set(acked.json()) == {"message_id", "acknowledged_at"}
        assert acked.json()["message_id"] == message_id
        first_ack = acked.json()["acknowledged_at"]
        assert first_ack is not None
        repeat = acknowledge(student, student_csrf, attempt_id, message_id)
        assert repeat.status_code == 200
        assert repeat.json()["acknowledged_at"] == first_ack

        second = stack.enter_context(TestClient(app, base_url=ORIGIN))
        _, second_attempt = begin(second, "north", assignment, "00124", pins)
        second_message = command(
            teacher,
            csrf,
            ids["north"],
            second_attempt["attempt_id"],
            "message-key-0002",
            "message",
            payload={"body": "Otro mensaje"},
        ).json()["result"]["message_id"]
        wrong_attempt = acknowledge(student, student_csrf, attempt_id, second_message)
        assert wrong_attempt.status_code == 404
        assert wrong_attempt.json()["code"] == "message_not_found"
        assert support_state(student, second_attempt["attempt_id"]).status_code == 404

        for index in range(21):
            response = command(
                teacher,
                csrf,
                ids["north"],
                attempt_id,
                f"message-bulk-{index:04d}",
                "message",
                payload={"body": f"Mensaje {index:02d}"},
            )
            assert response.status_code == 200, response.text
        bulk = support_state(student, attempt_id).json()["messages"]
        assert len(bulk) == 20
        assert [item["body"] for item in bulk] == [
            f"Mensaje {index:02d}" for index in range(1, 21)
        ]

        assert (
            answer(
                student,
                student_csrf,
                attempt_id,
                attempt["items"][0]["item_id"],
                {"response": {"value": True}},
            ).status_code
            == 200
        )
        paused = command(
            teacher, csrf, ids["north"], attempt_id, "pause-key-0001", "pause"
        )
        assert paused.status_code == 200, paused.text
        legacy = student.get(f"{API}/student/attempts/{attempt_id}")
        assert legacy.status_code == 200, legacy.text
        assert set(legacy.json()) == ATTEMPT_FIELDS
        paused_state = support_state(student, attempt_id).json()
        assert paused_state["paused"] is True
        assert paused_state["paused_at"] is not None
        blocked = answer(
            student,
            student_csrf,
            attempt_id,
            attempt["items"][1]["item_id"],
            {"response": {"value": False}},
        )
        assert blocked.status_code == 409
        assert blocked.json()["code"] == "attempt_paused"
        assert len(support_state(student, attempt_id).json()["messages"]) == 20
        submitted = submit(student, student_csrf, attempt_id, "submit-key-0002")
        assert submitted.status_code == 200, submitted.text
        with engine.connect() as conn:
            status = conn.execute(
                text("SELECT status FROM attempts WHERE id = :attempt"),
                {"attempt": attempt_id},
            ).scalar_one()
        assert status == "submitted"
