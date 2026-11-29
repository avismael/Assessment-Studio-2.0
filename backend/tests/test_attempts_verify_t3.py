"""Independent verifier probes for F2 T3 (RUN-01..04)."""

import hashlib
import json
import os
import re
from datetime import datetime, timedelta, timezone
from uuid import uuid4

import pytest
from alembic import command
from alembic.config import Config
from fastapi.testclient import TestClient
from sqlalchemy import create_engine, text

URL = os.environ.get("TEST_DATABASE_URL")
pytestmark = pytest.mark.skipif(
    not URL, reason="Set TEST_DATABASE_URL to a disposable PostgreSQL database"
)
API = "/api/v1"
ORIGIN = "https://demo.example.test"
PASSWORD = "synthetic verifier credential"
OTHER_ORIGIN = "https://evil.example.test"

PIN_FIELDS = {
    "student_id",
    "external_id",
    "first_name",
    "last_name",
    "pin",
}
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
RECEIPT_FIELDS = {
    "attempt_id",
    "submitted_at",
    "exam_version",
    "status",
    "assignment_code",
}


def utcnow():
    return datetime.now(timezone.utc)


def iso(value):
    return value.isoformat()


@pytest.fixture(scope="module")
def env():
    from app.auth.domain import hash_password
    from app.main import create_app

    schema = f"verifier_t3_{uuid4().hex}"
    admin = create_engine(URL, hide_parameters=True)
    engine = create_engine(
        URL,
        hide_parameters=True,
        connect_args={"options": f"-csearch_path={schema}"},
    )
    with admin.begin() as conn:
        conn.exec_driver_sql(f"CREATE SCHEMA {schema}")
    config = Config(os.path.join(os.path.dirname(__file__), "..", "alembic.ini"))
    try:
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
                    "south_teacher",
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
            conn.execute(
                text(
                    "INSERT INTO tenants (id, slug, name) VALUES "
                    "(:north, 'north', 'North'), (:south, 'south', 'South')"
                ),
                ids,
            )
            for key, email in (
                ("teacher", "teacher@example.test"),
                ("teacher2", "teacher2@example.test"),
                ("admin", "admin@example.test"),
                ("director", "director@example.test"),
                ("south_admin", "south@example.test"),
                ("south_teacher", "southteacher@example.test"),
            ):
                conn.execute(
                    text(
                        "INSERT INTO users (id, email_normalized, password_hash) "
                        "VALUES (:id, :email, :pw)"
                    ),
                    {"id": ids[key], "email": email, "pw": hash_password(PASSWORD)},
                )
            for key, tenant, role in (
                ("teacher", "north", "teacher"),
                ("teacher2", "north", "teacher"),
                ("admin", "north", "admin"),
                ("director", "north", "director"),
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
                    "(:science, :north, 'SCI', 'Science'), "
                    "(:math_south, :south, 'MATH', 'Mathematics')"
                ),
                ids,
            )
            conn.execute(
                text(
                    "INSERT INTO groups (id, tenant_id, subject_id, owner_user_id, "
                    "school_year, grade, section) VALUES "
                    "(:group_teacher, :north, :math, :teacher, 2026, '7', 'A'), "
                    "(:group_teacher2, :north, :science, :teacher2, 2026, '8', 'B'), "
                    "(:group_south, :south, :math_south, :south_teacher, 2026, '7', 'A')"
                ),
                ids,
            )
            conn.execute(
                text(
                    "INSERT INTO students (id, tenant_id, external_id, first_name, "
                    "last_name) VALUES "
                    "(:student_one, :north, '00123', 'Ana', 'Lopez'), "
                    "(:student_two, :north, '00124', 'Beto', 'Ruiz'), "
                    "(:student_south, :south, '00123', 'Carla', 'Sur')"
                ),
                ids,
            )
            conn.execute(
                text(
                    "INSERT INTO enrollments (id, tenant_id, group_id, student_id) "
                    "VALUES (gen_random_uuid(), :north, :group_teacher, :student_one), "
                    "(gen_random_uuid(), :north, :group_teacher, :student_two), "
                    "(gen_random_uuid(), :south, :group_south, :student_south)"
                ),
                ids,
            )
        app = create_app(auth_engine=engine, auth_origin=ORIGIN)
        app.state.auth_engine = engine
        app.state.auth_origin = ORIGIN
        app.state.dummy_hash = hash_password("verifier-dummy")
        yield app, ids, engine
    finally:
        engine.dispose()
        with admin.begin() as conn:
            conn.exec_driver_sql(f"DROP SCHEMA {schema} CASCADE")
        admin.dispose()


PEERS = {"n": 0}


def unique_host():
    PEERS["n"] += 1
    n = PEERS["n"]
    return f"198.19.{n // 250}.{n % 250 + 1}"


def client(env, host=None, jar=None):
    return TestClient(
        env[0], base_url=ORIGIN, client=(host or unique_host(), 51000), cookies=jar
    )


def login_env(env, key, host=None):
    c = client(env, host)
    return c, staff_login(env, c, key)


def staff_login(env, c, key="teacher"):
    email = {
        "teacher": "teacher@example.test",
        "teacher2": "teacher2@example.test",
        "admin": "admin@example.test",
        "director": "director@example.test",
        "south_admin": "south@example.test",
        "south_teacher": "southteacher@example.test",
    }[key]
    response = c.post(
        f"{API}/auth/login",
        json={
            "email": email,
            "password": PASSWORD,
            "tenant_id": str(
                env[1]["south" if key in ("south_admin", "south_teacher") else "north"]
            ),
        },
        headers={"Origin": ORIGIN},
    )
    assert response.status_code == 200, response.text
    return response.json()["csrf_token"]


def write_headers(csrf, origin=ORIGIN):
    headers = {"Origin": origin}
    if csrf is not None:
        headers["X-CSRF-Token"] = csrf
    return headers


def question(
    env,
    c,
    csrf,
    stem,
    type_="true_false",
    body=None,
    key=None,
    tenant="north",
    subject="math",
):
    response = c.post(
        f"{API}/tenants/{env[1][tenant]}/questions",
        json={
            "subject_id": str(env[1][subject]),
            "type": type_,
            "stem": stem,
            "points": "2.00",
            "bloom": "apply",
            "difficulty": 3,
            "tags": ["verifier"],
            "body": body or {},
            "answer_key": key or {"correct": True},
        },
        headers=write_headers(csrf),
    )
    assert response.status_code == 201, response.text
    return response.json()


def exam(
    env,
    c,
    csrf,
    *,
    questions=1,
    duration=3600,
    attempts=2,
    policy=None,
    starts_at=None,
    ends_at=None,
    subject="math",
    tenant="north",
    group="group_teacher",
    types=None,
):
    ids = env[1]
    now = utcnow()
    start = starts_at or now - timedelta(minutes=5)
    end = ends_at or now + timedelta(hours=2)
    created = c.post(
        f"{API}/tenants/{ids[tenant]}/assessments",
        json={"subject_id": str(ids[subject]), "name": f"Verifier {uuid4().hex[:6]}"},
        headers=write_headers(csrf),
    )
    assert created.status_code == 201, created.text
    assessment_id = created.json()["id"]
    items = []
    for position in range(questions):
        if types:
            body, key = types[position]
        else:
            body, key = {}, {"correct": True}
        q = question(
            env,
            c,
            csrf,
            f"Stem {position} {uuid4().hex[:6]}",
            body=body,
            key=key,
            tenant=tenant,
            subject=subject,
        )
        items.append(
            {
                "question_version_id": q["version_id"],
                "position": position,
                "max_points": "2.00",
            }
        )
    version = c.post(
        f"{API}/tenants/{ids[tenant]}/assessments/{assessment_id}/versions",
        json={"items": items},
        headers=write_headers(csrf),
    )
    assert version.status_code == 201, version.text
    published = c.post(
        f"{API}/tenants/{ids[tenant]}/assessments/{assessment_id}/versions/1/publish",
        headers=write_headers(csrf),
    )
    assert published.status_code == 200, published.text
    with env[2].connect() as conn:
        exam_version = str(
            conn.scalar(
                text(
                    "SELECT id FROM exam_versions WHERE tenant_id = :t "
                    "AND assessment_id = :a AND version = 1"
                ),
                {"t": ids[tenant], "a": assessment_id},
            )
        )
    assignment = c.post(
        f"{API}/tenants/{ids[tenant]}/assignments",
        json={
            "group_id": str(ids[group]),
            "exam_version_id": exam_version,
            "starts_at": iso(start),
            "ends_at": iso(end),
            "duration_seconds": duration,
            "max_attempts": attempts,
            "policy": policy or {"order": "fixed", "feedback": "score"},
        },
        headers=write_headers(csrf),
    )
    assert assignment.status_code == 201, assignment.text
    return assignment.json()


def pins(env, c, csrf, assignment, tenant="north"):
    response = c.post(
        f"{API}/tenants/{env[1][tenant]}/assignments/{assignment['id']}/pins",
        headers=write_headers(csrf),
    )
    return response


def pin_map(response):
    assert response.status_code == 200, response.text
    return {row["external_id"]: row["pin"] for row in response.json()}


def access(c, slug, code, nie, pin):
    return c.post(
        f"{API}/student/access",
        json={"tenant_slug": slug, "assignment_code": code, "nie": nie, "pin": pin},
    )


def enter(env, assignment, nie="00123", host="10.10.0.3", tenant="north"):
    c = client(env, host)
    staff, csrf = login_env(env, "teacher" if tenant == "north" else "south_teacher")
    pm = pin_map(pins(env, staff, csrf, assignment, tenant))
    response = access(c, tenant, assignment["code"], nie, pm[nie])
    assert response.status_code == 200, response.text
    return c, response.json()


def rows_hash(engine, sql, params=None):
    with engine.connect() as conn:
        rows = conn.execute(text(sql), params or {}).all()
    return hashlib.sha256(repr([tuple(map(str, r)) for r in rows]).encode()).hexdigest()


def detail(response):
    return response.json()


def test_pin_generation_rotation_owner_only_and_hashed(env):
    c, csrf = login_env(env, "teacher")
    assignment = exam(env, c, csrf)
    first = pins(env, c, csrf, assignment)
    assert first.status_code == 200, first.text
    body = first.json()
    assert len(body) == 2
    assert {row["external_id"] for row in body} == {"00123", "00124"}
    for row in body:
        assert set(row) == PIN_FIELDS
        assert re.fullmatch(r"[A-Za-z0-9_-]+", row["pin"])
    old = {row["external_id"]: row["pin"] for row in body}
    with env[2].connect() as conn:
        stored = conn.execute(
            text(
                "SELECT pin_digest, rotated_at FROM enrollment_pins "
                "WHERE tenant_id = :t"
            ),
            {"t": env[1]["north"]},
        ).all()
        assert len(stored) == 2
        for row in body:
            assert hashlib.sha256(row["pin"].encode()).digest() in {
                bytes(r.pin_digest) for r in stored
            }
        for row in body:
            assert (
                conn.scalar(
                    text(
                        "SELECT count(*) FROM enrollment_pins "
                        "WHERE convert_to(:plain, 'UTF8') = pin_digest"
                    ),
                    {"plain": row["pin"]},
                )
                == 0
            )

    second = pins(env, c, csrf, assignment)
    new = pin_map(second)
    assert all(new[nie] != old[nie] for nie in old)
    with env[2].connect() as conn:
        assert (
            conn.scalar(
                text(
                    "SELECT count(*) FROM enrollment_pins WHERE tenant_id = :t "
                    "AND rotated_at IS NOT NULL"
                ),
                {"t": env[1]["north"]},
            )
            == 2
        )

    student = client(env, "10.10.0.9")
    assert (
        access(student, "north", assignment["code"], "00123", old["00123"]).status_code
        == 401
    )
    assert (
        access(student, "north", assignment["code"], "00123", new["00123"]).status_code
        == 200
    )

    for key, tenant, status, code in (
        ("teacher2", "north", 404, "assignment_not_found"),
        ("admin", "north", 403, "permission_denied"),
        ("director", "north", 403, "permission_denied"),
        ("teacher", "south", 404, "tenant_not_found"),
        ("south_admin", "north", 404, "tenant_not_found"),
    ):
        other, other_csrf = login_env(env, key)
        response = other.post(
            f"{API}/tenants/{env[1][tenant]}/assignments/{assignment['id']}/pins",
            headers=write_headers(other_csrf),
        )
        assert response.status_code == status, (key, response.text)
        assert detail(response)["code"] == code

    assert (
        c.post(
            f"{API}/tenants/{env[1]['north']}/assignments/{assignment['id']}/pins"
        ).status_code
        == 403
    )
    assert (
        c.post(
            f"{API}/tenants/{env[1]['north']}/assignments/{assignment['id']}/pins",
            headers={"Origin": ORIGIN},
        ).json()["code"]
        == "invalid_csrf"
    )


def test_pin_rotation_revokes_sessions_and_resumes_attempt(env):
    staff, csrf = login_env(env, "teacher")
    assignment = exam(env, staff, csrf, attempts=2)
    jar = client(env, "10.10.0.5")
    pm = pin_map(pins(env, staff, csrf, assignment))
    grant = access(jar, "north", assignment["code"], "00123", pm["00123"])
    assert grant.status_code == 200
    csrf_student = grant.json()["csrf_token"]
    attempt = jar.post(f"{API}/student/attempts", headers=write_headers(csrf_student))
    assert attempt.status_code == 200, attempt.text
    attempt_id = attempt.json()["attempt_id"]

    rotated = pins(env, staff, csrf, assignment)
    assert rotated.status_code == 200
    revoked = jar.get(f"{API}/student/attempts/{attempt_id}")
    assert revoked.status_code == 401
    assert detail(revoked)["code"] == "invalid_session"

    new_pins = pin_map(rotated)
    again = access(jar, "north", assignment["code"], "00123", new_pins["00123"])
    assert again.status_code == 200
    csrf_student = again.json()["csrf_token"]
    resumed = jar.post(f"{API}/student/attempts", headers=write_headers(csrf_student))
    assert resumed.status_code == 200, resumed.text
    assert resumed.json()["attempt_id"] == attempt_id


def test_access_generic_errors_and_cookie_flags(env):
    staff, csrf = login_env(env, "teacher")
    assignment = exam(env, staff, csrf)
    pm = pin_map(pins(env, staff, csrf, assignment))
    c = client(env, "10.10.0.11")
    responses = [
        access(c, "northx", assignment["code"], "00123", pm["00123"]),
        access(c, "north", "NOSUCH", "00123", pm["00123"]),
        access(c, "north", assignment["code"], "99999", pm["00123"]),
        access(c, "north", assignment["code"], "00123", "wrong-pin-value"),
        access(c, "north", assignment["code"], "00124", pm["00123"]),
    ]
    for response in responses:
        assert response.status_code == 401, response.text
        assert detail(response) == {
            "code": "invalid_access",
            "message": "Invalid access",
            "request_id": None,
            "details": None,
        }
        assert response.headers["Cache-Control"] == "no-store"

    ok = access(
        client(env, "10.10.0.12"), "north", assignment["code"], "00123", pm["00123"]
    )
    assert ok.status_code == 200
    assert set(ok.json()) == ACCESS_FIELDS
    cookie = ok.headers["set-cookie"]
    assert cookie.startswith("__Host-student_session=")
    assert "HttpOnly" in cookie and "Secure" in cookie
    assert "SameSite=strict" in cookie and "Path=/" in cookie
    assert "Domain=" not in cookie
    assert "Max-Age=1800" in cookie


def test_staff_and_student_cookie_separation(env):
    staff, csrf = login_env(env, "teacher")
    assignment = exam(env, staff, csrf)
    pm = pin_map(pins(env, staff, csrf, assignment))
    student = client(env, "10.10.0.13")
    access(student, "north", assignment["code"], "00123", pm["00123"])
    student_token = student.cookies.get("__Host-student_session")
    assert student_token and len(student_token) == 43

    # staff cookie is not accepted by student routes
    staff_me = staff.get(f"{API}/auth/me")
    assert staff_me.status_code == 200
    borrowed = client(
        env,
        "10.10.0.14",
        jar={"__Host-staff_session": staff.cookies.get("__Host-staff_session")},
    )
    assert borrowed.get(f"{API}/student/attempts/{uuid4()}").status_code == 401

    # student cookie is not accepted by staff routes
    mixed = client(env, "10.10.0.15", jar={"__Host-student_session": student_token})
    rejected = mixed.get(f"{API}/auth/me")
    assert rejected.status_code == 401
    assert detail(rejected)["code"] == "invalid_session"
    assert "staff" in detail(rejected)["message"]
    assert mixed.get(f"{API}/tenants/{env[1]['north']}/assignments").status_code == 401


def test_start_resume_deadline_and_state_redaction(env):
    staff, csrf = login_env(env, "teacher")
    assignment = exam(env, staff, csrf, questions=4, duration=1800)
    student, grant = enter(env, assignment, host="10.10.0.16")
    student_csrf = grant["csrf_token"]

    first = student.post(f"{API}/student/attempts", headers=write_headers(student_csrf))
    assert first.status_code == 200, first.text
    state = first.json()
    assert set(state) == ATTEMPT_FIELDS
    assert state["status"] == "active"
    assert state["submitted_at"] is None
    assert state["assignment_code"] == assignment["code"]
    for item in state["items"]:
        assert set(item) == ITEM_FIELDS
    assert [item["position"] for item in state["items"]] == [0, 1, 2, 3]

    started = datetime.fromisoformat(state["started_at"])
    deadline = datetime.fromisoformat(state["deadline_at"])
    ends_at = datetime.fromisoformat(grant["ends_at"])
    assert abs((deadline - started).total_seconds() - 1800) < 5
    assert deadline <= ends_at

    second = student.post(
        f"{API}/student/attempts", headers=write_headers(student_csrf)
    )
    assert second.status_code == 200
    assert second.json()["attempt_id"] == state["attempt_id"]
    assert [i["item_id"] for i in second.json()["items"]] == [
        i["item_id"] for i in state["items"]
    ]

    fetched = student.get(f"{API}/student/attempts/{state['attempt_id']}")
    assert fetched.status_code == 200
    assert fetched.json()["deadline_at"] == state["deadline_at"]

    blob = json.dumps(fetched.json()).lower()
    for forbidden in (
        "answer_key",
        "external_id",
        '"nie"',
        "correct",
        "score",
        "grade",
        "accommodation",
    ):
        assert forbidden not in blob, forbidden

    def keys(value):
        if isinstance(value, dict):
            for key, inner in value.items():
                yield key
                yield from keys(inner)
        elif isinstance(value, list):
            for inner in value:
                yield from keys(inner)

    seen = set(keys(fetched.json()))
    assert not seen & {"answer_key", "external_id", "nie", "correct", "score"}


def test_window_before_and_after(env):
    staff, csrf = login_env(env, "teacher")
    future = exam(
        env,
        staff,
        csrf,
        starts_at=utcnow() + timedelta(minutes=10),
        ends_at=utcnow() + timedelta(hours=2),
    )
    pm = pin_map(pins(env, staff, csrf, future))
    early = access(
        client(env, "10.10.0.17"), "north", future["code"], "00123", pm["00123"]
    )
    assert early.status_code == 403
    assert detail(early) == {
        "code": "assignment_closed",
        "message": "Access is not available",
        "request_id": None,
        "details": None,
    }

    past = exam(
        env,
        staff,
        csrf,
        starts_at=utcnow() - timedelta(hours=2),
        ends_at=utcnow() - timedelta(minutes=1),
    )
    pm = pin_map(pins(env, staff, csrf, past))
    late = access(
        client(env, "10.10.0.18"), "north", past["code"], "00123", pm["00123"]
    )
    assert late.status_code == 403
    assert detail(late)["code"] == "assignment_closed"


def test_max_attempts_extra_time_cap_and_server_deadline(env):
    staff, csrf = login_env(env, "teacher")
    assignment = exam(env, staff, csrf, attempts=1, duration=600)
    student, grant = enter(env, assignment, host="10.10.0.19")
    csrf_student = grant["csrf_token"]
    started = student.post(
        f"{API}/student/attempts", headers=write_headers(csrf_student)
    )
    assert started.status_code == 200
    attempt_id = started.json()["attempt_id"]
    submitted = student.post(
        f"{API}/student/attempts/{attempt_id}/submit",
        headers=write_headers(csrf_student) | {"Idempotency-Key": "verify-key-0001"},
    )
    assert submitted.status_code == 200, submitted.text
    limited = student.post(
        f"{API}/student/attempts", headers=write_headers(csrf_student)
    )
    assert limited.status_code == 409
    assert detail(limited) == {
        "code": "attempt_limit_reached",
        "message": "No attempts left",
        "request_id": None,
        "details": None,
    }

    # accommodation extra time, capped by ends_at
    capped = exam(
        env,
        staff,
        csrf,
        attempts=1,
        duration=1800,
        ends_at=utcnow() + timedelta(minutes=45),
    )
    with env[2].begin() as conn:
        conn.execute(
            text(
                "UPDATE enrollments SET accommodation = CAST(:a AS jsonb) "
                "WHERE tenant_id = :t AND group_id = :g AND student_id = :s"
            ),
            {
                "a": '{"extra_time_percent": 100}',
                "t": env[1]["north"],
                "g": env[1]["group_teacher"],
                "s": env[1]["student_one"],
            },
        )
    c, grant = enter(env, capped, host="10.10.0.20")
    state = c.post(
        f"{API}/student/attempts", headers=write_headers(grant["csrf_token"])
    ).json()
    deadline = datetime.fromisoformat(state["deadline_at"])
    ends_at = datetime.fromisoformat(grant["ends_at"])
    assert abs((deadline - ends_at).total_seconds()) < 2

    with env[2].begin() as conn:
        conn.execute(
            text(
                "UPDATE enrollments SET accommodation = CAST(:a AS jsonb) "
                "WHERE tenant_id = :t AND group_id = :g AND student_id = :s"
            ),
            {
                "a": '{"extra_time_percent": 50}',
                "t": env[1]["north"],
                "g": env[1]["group_teacher"],
                "s": env[1]["student_one"],
            },
        )
    extended = exam(
        env,
        staff,
        csrf,
        attempts=1,
        duration=3600,
        ends_at=utcnow() + timedelta(hours=5),
    )
    c, grant = enter(env, extended, host="10.10.0.21")
    state = c.post(
        f"{API}/student/attempts", headers=write_headers(grant["csrf_token"])
    ).json()
    started = datetime.fromisoformat(state["started_at"])
    deadline = datetime.fromisoformat(state["deadline_at"])
    assert abs((deadline - started).total_seconds() - 5400) < 60

    # a hand-edited out-of-range accommodation is ignored, not honoured
    with env[2].begin() as conn:
        conn.execute(
            text(
                "UPDATE enrollments SET accommodation = CAST(:a AS jsonb) "
                "WHERE tenant_id = :t AND group_id = :g AND student_id = :s"
            ),
            {
                "a": '{"extra_time_percent": 150}',
                "t": env[1]["north"],
                "g": env[1]["group_teacher"],
                "s": env[1]["student_one"],
            },
        )
    ignored = exam(env, staff, csrf, attempts=1, duration=3600)
    c, grant = enter(env, ignored, host="10.10.0.22")
    state = c.post(
        f"{API}/student/attempts", headers=write_headers(grant["csrf_token"])
    ).json()
    started = datetime.fromisoformat(state["started_at"])
    deadline = datetime.fromisoformat(state["deadline_at"])
    assert abs((deadline - started).total_seconds() - 3600) < 60
    with env[2].begin() as conn:
        conn.execute(
            text(
                "UPDATE enrollments SET accommodation = CAST('{}' AS jsonb) "
                "WHERE tenant_id = :t AND group_id = :g AND student_id = :s"
            ),
            {
                "t": env[1]["north"],
                "g": env[1]["group_teacher"],
                "s": env[1]["student_one"],
            },
        )


def test_answer_revisions_conflicts_and_no_partial_writes(env):
    staff, csrf = login_env(env, "teacher")
    assignment = exam(
        env, staff, csrf, questions=2, policy={"order": "random", "feedback": "score"}
    )
    student, grant = enter(env, assignment, host="10.10.0.23")
    csrf_student = grant["csrf_token"]
    state = student.post(
        f"{API}/student/attempts", headers=write_headers(csrf_student)
    ).json()
    attempt_id = state["attempt_id"]
    item_id = state["items"][0]["item_id"]
    answers_sql = "SELECT attempt_item_id, response, revision FROM answers ORDER BY attempt_item_id"

    saved = student.put(
        f"{API}/student/attempts/{attempt_id}/answers/{item_id}",
        json={"response": {"value": "a"}, "expected_revision": 0},
        headers=write_headers(csrf_student),
    )
    assert saved.status_code == 200, saved.text
    assert set(saved.json()) == {"item_id", "revision", "server_received_at"}
    assert saved.json()["revision"] == 1

    updated = student.put(
        f"{API}/student/attempts/{attempt_id}/answers/{item_id}",
        json={"response": {"value": "b"}, "expected_revision": 1},
        headers=write_headers(csrf_student),
    )
    assert updated.status_code == 200
    assert updated.json()["revision"] == 2

    before = rows_hash(env[2], answers_sql)
    conflict = student.put(
        f"{API}/student/attempts/{attempt_id}/answers/{item_id}",
        json={"response": {"value": "stale"}, "expected_revision": 1},
        headers=write_headers(csrf_student),
    )
    assert conflict.status_code == 409
    assert detail(conflict) == {
        "code": "revision_conflict",
        "message": "Answer revision conflict",
        "request_id": None,
        "details": None,
    }
    assert rows_hash(env[2], answers_sql) == before

    future_item = state["items"][1]["item_id"]
    stale_new = student.put(
        f"{API}/student/attempts/{attempt_id}/answers/{future_item}",
        json={"response": {"value": "x"}, "expected_revision": 3},
        headers=write_headers(csrf_student),
    )
    assert stale_new.status_code == 409
    assert rows_hash(env[2], answers_sql) == before

    for payload in (5, "text", None, True):
        invalid = student.put(
            f"{API}/student/attempts/{attempt_id}/answers/{item_id}",
            json={"response": payload},
            headers=write_headers(csrf_student),
        )
        assert invalid.status_code == 422, (payload, invalid.text)
        assert detail(invalid)["code"] == "invalid_answer"
        assert detail(invalid)["message"] == "response must be a JSON object or array"
    assert rows_hash(env[2], answers_sql) == before

    bad_revision = student.put(
        f"{API}/student/attempts/{attempt_id}/answers/{item_id}",
        json={"response": {"value": "c"}, "expected_revision": "2"},
        headers=write_headers(csrf_student),
    )
    assert bad_revision.status_code == 422
    assert detail(bad_revision)["code"] == "invalid_request"

    extra = student.put(
        f"{API}/student/attempts/{attempt_id}/answers/{item_id}",
        json={"response": {"value": "c"}, "extra": 1},
        headers=write_headers(csrf_student),
    )
    assert extra.status_code == 422

    unconditional = student.put(
        f"{API}/student/attempts/{attempt_id}/answers/{item_id}",
        json={"response": {"value": "c"}},
        headers=write_headers(csrf_student),
    )
    assert unconditional.status_code == 200
    assert unconditional.json()["revision"] == 3

    stored = student.get(f"{API}/student/attempts/{attempt_id}").json()
    assert stored["answers"] == [
        {
            "item_id": item_id,
            "response": {"value": "c"},
            "revision": 3,
            "server_received_at": unconditional.json()["server_received_at"],
        }
    ]


def test_cross_student_and_cross_tenant_are_404(env):
    staff, csrf = login_env(env, "teacher")
    assignment = exam(env, staff, csrf, attempts=3)
    owner, grant = enter(env, assignment, host="10.10.0.30")
    state = owner.post(
        f"{API}/student/attempts", headers=write_headers(grant["csrf_token"])
    ).json()
    attempt_id = state["attempt_id"]
    item_id = state["items"][0]["item_id"]

    other, other_grant = enter(env, assignment, nie="00124", host="10.10.0.31")
    other_csrf = other_grant["csrf_token"]
    assert other.get(f"{API}/student/attempts/{attempt_id}").status_code == 404
    put = other.put(
        f"{API}/student/attempts/{attempt_id}/answers/{item_id}",
        json={"response": {"value": "x"}},
        headers=write_headers(other_csrf),
    )
    assert put.status_code == 404
    assert detail(put)["code"] == "attempt_not_found"
    submit = other.post(
        f"{API}/student/attempts/{attempt_id}/submit",
        headers=write_headers(other_csrf) | {"Idempotency-Key": "cross-student-1"},
    )
    assert submit.status_code == 404
    assert other.get(f"{API}/student/attempts/{attempt_id}/receipt").status_code == 404

    staff_south, csrf_south = login_env(env, "south_teacher")
    southern = exam(
        env,
        staff_south,
        csrf_south,
        tenant="south",
        subject="math_south",
        group="group_south",
        attempts=1,
    )
    pm = pin_map(pins(env, staff_south, csrf_south, southern, tenant="south"))
    south_student = client(env, "10.10.0.32")
    assert (
        access(
            south_student, "south", southern["code"], "00123", pm["00123"]
        ).status_code
        == 200
    )
    assert south_student.get(f"{API}/student/attempts/{attempt_id}").status_code == 404

    # same NIE in another tenant cannot borrow the north PIN
    mixed = access(
        client(env, "10.10.0.33"),
        "south",
        southern["code"],
        "00123",
        pin_map(pins(env, staff, csrf, assignment))["00123"],
    )
    assert mixed.status_code == 401


def test_submit_idempotency_receipt_and_expiry(env):
    staff, csrf = login_env(env, "teacher")
    assignment = exam(env, staff, csrf, attempts=3, duration=3600)
    student, grant = enter(env, assignment, host="10.10.0.40")
    csrf_student = grant["csrf_token"]
    headers = write_headers(csrf_student)
    state = student.post(f"{API}/student/attempts", headers=headers).json()
    attempt_id = state["attempt_id"]
    item_id = state["items"][0]["item_id"]
    student.put(
        f"{API}/student/attempts/{attempt_id}/answers/{item_id}",
        json={"response": {"value": "kept"}},
        headers=headers,
    )

    early = student.get(f"{API}/student/attempts/{attempt_id}/receipt")
    assert early.status_code == 409
    assert detail(early)["code"] == "receipt_unavailable"

    missing = student.post(
        f"{API}/student/attempts/{attempt_id}/submit", headers=headers
    )
    assert missing.status_code == 422
    assert detail(missing)["code"] == "invalid_idempotency_key"
    assert detail(missing)["message"] == "invalid idempotency key"
    for bad_key in ("short", "space key 123", "x" * 129):
        bad = student.post(
            f"{API}/student/attempts/{attempt_id}/submit",
            headers=headers | {"Idempotency-Key": bad_key},
        )
        assert bad.status_code == 422, (bad_key, bad.text)
        assert detail(bad)["code"] == "invalid_idempotency_key"

    first = student.post(
        f"{API}/student/attempts/{attempt_id}/submit",
        headers=headers | {"Idempotency-Key": "verify-submit-0001"},
    )
    assert first.status_code == 200, first.text
    receipt = first.json()
    assert set(receipt) == RECEIPT_FIELDS
    assert receipt["attempt_id"] == attempt_id
    assert receipt["status"] == "submitted"
    assert receipt["exam_version"] == 1
    assert receipt["assignment_code"] == assignment["code"]
    assert datetime.fromisoformat(receipt["submitted_at"]).tzinfo is not None
    assert "score" not in json.dumps(receipt).lower()
    assert "answer_key" not in json.dumps(receipt).lower()

    repeat = student.post(
        f"{API}/student/attempts/{attempt_id}/submit",
        headers=headers | {"Idempotency-Key": "verify-submit-0001"},
    )
    assert repeat.status_code == 200
    assert repeat.json() == receipt
    with env[2].connect() as conn:
        assert (
            conn.scalar(
                text("SELECT count(*) FROM idempotency_records WHERE scope = :s"),
                {"s": f"submit:{attempt_id}"},
            )
            == 1
        )
        submitted_at = conn.scalar(
            text("SELECT submitted_at FROM attempts WHERE id = :a"),
            {"a": attempt_id},
        )

    other_key = student.post(
        f"{API}/student/attempts/{attempt_id}/submit",
        headers=headers | {"Idempotency-Key": "verify-submit-0002"},
    )
    assert other_key.status_code == 409
    assert detail(other_key)["code"] == "submit_conflict"

    different_body = student.post(
        f"{API}/student/attempts/{attempt_id}/submit",
        json={"late": True},
        headers=headers | {"Idempotency-Key": "verify-submit-0001"},
    )
    assert different_body.status_code == 409
    assert detail(different_body)["code"] == "submit_conflict"

    with env[2].connect() as conn:
        assert (
            conn.scalar(
                text("SELECT count(*) FROM idempotency_records WHERE scope = :s"),
                {"s": f"submit:{attempt_id}"},
            )
            == 1
        )
        assert (
            conn.scalar(
                text("SELECT submitted_at FROM attempts WHERE id = :a"),
                {"a": attempt_id},
            )
            == submitted_at
        )
        assert (
            conn.scalar(
                text("SELECT count(*) FROM answers WHERE attempt_item_id = :i"),
                {"i": item_id},
            )
            == 1
        )

    fetched_receipt = student.get(f"{API}/student/attempts/{attempt_id}/receipt")
    assert fetched_receipt.status_code == 200
    assert fetched_receipt.json() == receipt
    final_state = student.get(f"{API}/student/attempts/{attempt_id}").json()
    assert final_state["status"] == "submitted"
    assert final_state["answers"][0]["response"] == {"value": "kept"}

    # second attempt expires: answers kept, submit rejected
    second = student.post(f"{API}/student/attempts", headers=headers).json()
    second_id = second["attempt_id"]
    assert second_id != attempt_id
    second_item = second["items"][0]["item_id"]
    saved = student.put(
        f"{API}/student/attempts/{second_id}/answers/{second_item}",
        json={"response": {"value": "offline"}},
        headers=headers,
    )
    assert saved.status_code == 200
    with env[2].begin() as conn:
        conn.execute(
            text(
                "UPDATE attempts SET started_at = now() - interval '2 hours', "
                "deadline_at = now() - interval '1 hour' WHERE id = :a"
            ),
            {"a": second_id},
        )
    late_submit = student.post(
        f"{API}/student/attempts/{second_id}/submit",
        headers=headers | {"Idempotency-Key": "verify-expired-0001"},
    )
    assert late_submit.status_code == 409
    assert detail(late_submit)["code"] == "attempt_expired"
    expired_state = student.get(f"{API}/student/attempts/{second_id}").json()
    assert expired_state["status"] == "expired"
    assert expired_state["answers"][0]["response"] == {"value": "offline"}
    assert student.get(f"{API}/student/attempts/{second_id}/receipt").status_code == 409
    late_save = student.put(
        f"{API}/student/attempts/{second_id}/answers/{second_item}",
        json={"response": {"value": "late"}},
        headers=headers,
    )
    assert late_save.status_code == 409
    assert detail(late_save)["code"] == "attempt_expired"
    still = student.get(f"{API}/student/attempts/{second_id}").json()
    assert still["answers"][0]["response"] == {"value": "offline"}
    assert still["answers"][0]["revision"] == 1
    with env[2].connect() as conn:
        assert (
            conn.scalar(
                text("SELECT count(*) FROM idempotency_records WHERE scope = :s"),
                {"s": f"submit:{second_id}"},
            )
            == 0
        )


def test_csrf_and_origin(env):
    staff, csrf = login_env(env, "teacher")
    assignment = exam(env, staff, csrf)
    student, grant = enter(env, assignment, host="10.10.0.50")
    csrf_student = grant["csrf_token"]
    state = student.post(
        f"{API}/student/attempts", headers=write_headers(csrf_student)
    ).json()
    attempt_id = state["attempt_id"]
    item_id = state["items"][0]["item_id"]

    no_origin = student.post(
        f"{API}/student/attempts", headers={"X-CSRF-Token": csrf_student}
    )
    assert no_origin.status_code == 403
    assert detail(no_origin)["code"] == "invalid_origin"
    wrong_origin = student.post(
        f"{API}/student/attempts", headers=write_headers(csrf_student, OTHER_ORIGIN)
    )
    assert wrong_origin.status_code == 403
    assert detail(wrong_origin)["code"] == "invalid_origin"
    no_csrf = student.post(f"{API}/student/attempts", headers={"Origin": ORIGIN})
    assert no_csrf.status_code == 403
    assert detail(no_csrf)["code"] == "invalid_csrf"
    wrong_csrf = student.post(
        f"{API}/student/attempts",
        headers={"Origin": ORIGIN, "X-CSRF-Token": "0" * 64},
    )
    assert wrong_csrf.status_code == 403
    assert detail(wrong_csrf)["code"] == "invalid_csrf"

    assert (
        student.put(
            f"{API}/student/attempts/{attempt_id}/answers/{item_id}",
            json={"response": {"value": "x"}},
            headers={"Origin": ORIGIN},
        ).status_code
        == 403
    )
    assert (
        student.post(
            f"{API}/student/attempts/{attempt_id}/submit",
            headers={
                "X-CSRF-Token": csrf_student,
                "Idempotency-Key": "csrf-probe-0001",
            },
        ).status_code
        == 403
    )
    assert student.get(f"{API}/student/attempts/{attempt_id}").status_code == 200
    assert (
        student.get(f"{API}/student/attempts/{attempt_id}").headers["Cache-Control"]
        == "no-store"
    )


def test_rate_limit_namespace_and_no_partial_writes(env):
    staff, csrf = login_env(env, "teacher")
    assignment = exam(env, staff, csrf)
    pm = pin_map(pins(env, staff, csrf, assignment))
    host = "203.0.113.7"
    c = client(env, host)
    before_sessions = rows_hash(
        env[2], "SELECT id, token_digest FROM access_sessions ORDER BY id"
    )
    for _ in range(10):
        response = access(c, "north", assignment["code"], "00123", "bad-pin-value")
        assert response.status_code == 401
    limited = access(c, "north", assignment["code"], "00123", pm["00123"])
    assert limited.status_code == 429
    assert detail(limited) == {
        "code": "access_limited",
        "message": "Too many access attempts",
        "request_id": None,
        "details": None,
    }
    assert int(limited.headers["Retry-After"]) >= 1
    assert "set-cookie" not in limited.headers
    assert (
        rows_hash(env[2], "SELECT id, token_digest FROM access_sessions ORDER BY id")
        == before_sessions
    )

    # staff login from the same peer is a separate counter
    staff_client = client(env, host)
    assert staff_login(env, staff_client) is not None

    # and the student counter stays limited for that peer
    assert (
        access(c, "north", assignment["code"], "00123", pm["00123"]).status_code == 429
    )

    # staff brute force does not block student access from the same peer
    other_host = "203.0.113.8"
    brute = client(env, other_host)
    for _ in range(10):
        bad = brute.post(
            f"{API}/auth/login",
            json={
                "email": "teacher@example.test",
                "password": "wrong",
                "tenant_id": str(env[1]["north"]),
            },
            headers={"Origin": ORIGIN},
        )
        assert bad.status_code in (401, 403)
    locked = brute.post(
        f"{API}/auth/login",
        json={
            "email": "teacher@example.test",
            "password": PASSWORD,
            "tenant_id": str(env[1]["north"]),
        },
        headers={"Origin": ORIGIN},
    )
    assert locked.status_code == 429
    assert detail(locked)["code"] == "login_limited"
    student_ok = access(
        client(env, other_host), "north", assignment["code"], "00123", pm["00123"]
    )
    assert student_ok.status_code == 200


def test_window_and_permission_failures_write_nothing(env):
    staff, csrf = login_env(env, "teacher")
    future = exam(
        env,
        staff,
        csrf,
        starts_at=utcnow() + timedelta(minutes=10),
        ends_at=utcnow() + timedelta(hours=2),
    )
    pm = pin_map(pins(env, staff, csrf, future))
    sessions = rows_hash(env[2], "SELECT id FROM access_sessions ORDER BY id")
    attempts = rows_hash(env[2], "SELECT id FROM attempts ORDER BY id")
    assert (
        access(
            client(env, "10.10.0.60"), "north", future["code"], "00123", pm["00123"]
        ).status_code
        == 403
    )
    assert rows_hash(env[2], "SELECT id FROM access_sessions ORDER BY id") == sessions
    assert rows_hash(env[2], "SELECT id FROM attempts ORDER BY id") == attempts


ALL_TYPES = [
    (
        "single_choice",
        {"options": [{"id": "a", "text": "Uno"}, {"id": "b", "text": "Dos"}]},
        {"correct": "a"},
    ),
    (
        "multiple_choice",
        {
            "options": [
                {"id": "a", "text": "Uno"},
                {"id": "b", "text": "Dos"},
                {"id": "c", "text": "Tres"},
            ]
        },
        {"correct": ["a", "b"]},
    ),
    ("true_false", {}, {"correct": False}),
    ("short_answer", {}, {"accepted": ["verde"], "case_sensitive": False}),
    ("numeric", {}, {"value": "3.5", "tolerance": "0.1"}),
    (
        "fill_blank",
        {"blanks": [{"id": "b1"}, {"id": "b2"}]},
        {"blanks": {"b1": ["agua"], "b2": ["aire"]}, "case_sensitive": True},
    ),
    (
        "matching",
        {
            "left": [{"id": "l1", "text": "A"}, {"id": "l2", "text": "B"}],
            "right": [{"id": "r1", "text": "1"}, {"id": "r2", "text": "2"}],
        },
        {"pairs": {"l1": "r1", "l2": "r2"}},
    ),
    (
        "ordering",
        {
            "items": [
                {"id": "i1", "text": "A"},
                {"id": "i2", "text": "B"},
                {"id": "i3", "text": "C"},
            ]
        },
        {"order": ["i3", "i1", "i2"]},
    ),
]


def test_all_types_state_has_no_answer_material(env):
    staff, csrf = login_env(env, "teacher")
    assignment = exam(
        env,
        staff,
        csrf,
        questions=len(ALL_TYPES),
        policy={"order": "random", "feedback": "score"},
    )
    # re-create with one item per type through the public authoring API
    ids = env[1]
    created = staff.post(
        f"{API}/tenants/{ids['north']}/assessments",
        json={"subject_id": str(ids["math"]), "name": "Verifier all types"},
        headers=write_headers(csrf),
    )
    assert created.status_code == 201
    assessment_id = created.json()["id"]
    items = []
    for position, (type_, body, key) in enumerate(ALL_TYPES):
        stem = "Complete {{b1}} y {{b2}}" if type_ == "fill_blank" else f"Tipo {type_}"
        q = question(env, staff, csrf, stem, type_=type_, body=body, key=key)
        items.append(
            {
                "question_version_id": q["version_id"],
                "position": position,
                "max_points": "1.00",
            }
        )
    version = staff.post(
        f"{API}/tenants/{ids['north']}/assessments/{assessment_id}/versions",
        json={"items": items},
        headers=write_headers(csrf),
    )
    assert version.status_code == 201, version.text
    assert (
        staff.post(
            f"{API}/tenants/{ids['north']}/assessments/{assessment_id}/versions/1/publish",
            headers=write_headers(csrf),
        ).status_code
        == 200
    )
    with env[2].connect() as conn:
        exam_version = str(
            conn.scalar(
                text(
                    "SELECT id FROM exam_versions WHERE tenant_id = :t "
                    "AND assessment_id = :a AND version = 1"
                ),
                {"t": ids["north"], "a": assessment_id},
            )
        )
    assignment = staff.post(
        f"{API}/tenants/{ids['north']}/assignments",
        json={
            "group_id": str(ids["group_teacher"]),
            "exam_version_id": exam_version,
            "starts_at": iso(utcnow() - timedelta(minutes=5)),
            "ends_at": iso(utcnow() + timedelta(hours=2)),
            "duration_seconds": 3600,
            "max_attempts": 1,
            "policy": {"order": "random", "feedback": "score"},
        },
        headers=write_headers(csrf),
    )
    assert assignment.status_code == 201, assignment.text
    student, grant = enter(env, assignment.json())
    state = student.post(
        f"{API}/student/attempts", headers=write_headers(grant["csrf_token"])
    ).json()
    assert len(state["items"]) == 8
    blob = json.dumps(state)
    # Numeric answers are checked as JSON values: a bare "3.5" also occurs
    # inside ISO timestamps such as 03:23:33.521502Z.
    for secret in (
        "verde",
        "agua",
        "aire",
        '"3.5"',
        '"correct"',
        "answer_key",
        '"accepted"',
        '"pairs"',
        '"order":',
    ):
        assert secret not in blob, secret
    by_type = {item["type"]: item for item in state["items"]}
    assert set(by_type) == {type_ for type_, _, _ in ALL_TYPES}
    assert by_type["matching"]["body"] == ALL_TYPES[6][1]
    assert by_type["ordering"]["body"] == ALL_TYPES[7][1]


def test_idempotency_key_is_scoped_per_attempt(env):
    staff, csrf = login_env(env, "teacher")
    assignment = exam(env, staff, csrf, attempts=2)
    student, grant = enter(env, assignment)
    headers = write_headers(grant["csrf_token"])
    state = student.post(f"{API}/student/attempts", headers=headers).json()
    first = student.post(
        f"{API}/student/attempts/{state['attempt_id']}/submit",
        headers=headers | {"Idempotency-Key": "shared-key-0001"},
    )
    assert first.status_code == 200
    second = student.post(f"{API}/student/attempts", headers=headers).json()
    assert second["attempt_id"] != state["attempt_id"]
    other = student.post(
        f"{API}/student/attempts/{second['attempt_id']}/submit",
        headers=headers | {"Idempotency-Key": "shared-key-0001"},
    )
    assert other.status_code == 200, other.text
    assert other.json()["attempt_id"] == second["attempt_id"]
    assert other.json()["submitted_at"] != first.json()["submitted_at"]


def test_expired_access_session_blocks_and_rows_are_not_cleaned(env):
    staff, csrf = login_env(env, "teacher")
    assignment = exam(env, staff, csrf, attempts=2)
    student, grant = enter(env, assignment)
    headers = write_headers(grant["csrf_token"])
    state = student.post(f"{API}/student/attempts", headers=headers).json()
    with env[2].begin() as conn:
        conn.execute(
            text(
                "UPDATE access_sessions SET expires_at = now() - interval '1 minute' "
                "WHERE token_digest = :d"
            ),
            {
                "d": hashlib.sha256(
                    student.cookies.get("__Host-student_session").encode()
                ).digest()
            },
        )
        stored = conn.scalar(
            text("SELECT count(*) FROM access_sessions WHERE expires_at < now()")
        )
    assert stored >= 1
    blocked = student.get(f"{API}/student/attempts/{state['attempt_id']}")
    assert blocked.status_code == 401
    assert detail(blocked)["code"] == "invalid_session"
    assert student.post(f"{API}/student/attempts", headers=headers).status_code == 401

    # re-entering with the same PIN resumes the same attempt
    pm = pin_map(pins(env, staff, csrf, assignment))
    again = access(student, "north", assignment["code"], "00123", pm["00123"])
    assert again.status_code == 200
    resumed = student.post(
        f"{API}/student/attempts",
        headers=write_headers(again.json()["csrf_token"]),
    )
    assert resumed.status_code == 200
    assert resumed.json()["attempt_id"] == state["attempt_id"]
    with env[2].connect() as conn:
        assert (
            conn.scalar(
                text("SELECT count(*) FROM access_sessions WHERE expires_at < now()")
            )
            >= 1
        )


def test_client_cannot_extend_server_deadline(env):
    staff, csrf = login_env(env, "teacher")
    assignment = exam(env, staff, csrf, duration=900)
    student, grant = enter(env, assignment)
    headers = write_headers(grant["csrf_token"])
    base = student.post(f"{API}/student/attempts", headers=headers).json()
    forged = student.post(
        f"{API}/student/attempts",
        json={"deadline_at": "2999-01-01T00:00:00Z", "duration_seconds": 86400},
        headers=headers,
    )
    assert forged.status_code in (200, 422)
    if forged.status_code == 200:
        assert forged.json()["deadline_at"] == base["deadline_at"]
        assert forged.json()["started_at"] == base["started_at"]
    with env[2].connect() as conn:
        db_deadline = conn.scalar(
            text("SELECT deadline_at FROM attempts WHERE id = :a"),
            {"a": base["attempt_id"]},
        )
    assert db_deadline == datetime.fromisoformat(base["deadline_at"])
    forged_save = student.put(
        f"{API}/student/attempts/{base['attempt_id']}/answers/"
        f"{base['items'][0]['item_id']}",
        json={
            "response": {"value": "x"},
            "server_received_at": "2999-01-01T00:00:00Z",
            "deadline_at": "2999-01-01T00:00:00Z",
        },
        headers=headers,
    )
    assert forged_save.status_code == 422
    assert detail(forged_save)["code"] == "invalid_request"


def test_submitted_attempt_rejects_further_writes(env):
    staff, csrf = login_env(env, "teacher")
    assignment = exam(env, staff, csrf, attempts=1)
    student, grant = enter(env, assignment)
    headers = write_headers(grant["csrf_token"])
    state = student.post(f"{API}/student/attempts", headers=headers).json()
    item_id = state["items"][0]["item_id"]
    assert (
        student.put(
            f"{API}/student/attempts/{state['attempt_id']}/answers/{item_id}",
            json={"response": {"value": "before"}},
            headers=headers,
        ).status_code
        == 200
    )
    assert (
        student.post(
            f"{API}/student/attempts/{state['attempt_id']}/submit",
            headers=headers | {"Idempotency-Key": "submitted-immutable-1"},
        ).status_code
        == 200
    )
    after = student.put(
        f"{API}/student/attempts/{state['attempt_id']}/answers/{item_id}",
        json={"response": {"value": "after"}},
        headers=headers,
    )
    assert after.status_code == 409
    assert detail(after)["code"] == "attempt_closed"
    final = student.get(f"{API}/student/attempts/{state['attempt_id']}").json()
    assert final["answers"][0]["response"] == {"value": "before"}
    assert final["status"] == "submitted"
