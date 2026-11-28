"""Concurrency probes for attempt start and idempotent submit."""

import json
import os
import threading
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


@pytest.fixture(scope="module")
def env():
    from app.auth.domain import hash_password
    from app.main import create_app

    schema = f"verifier_conc_{uuid4().hex}"
    admin = create_engine(URL, hide_parameters=True)
    engine = create_engine(
        URL,
        hide_parameters=True,
        connect_args={"options": f"-csearch_path={schema}"},
    )
    with admin.begin() as conn:
        conn.exec_driver_sql(f"CREATE SCHEMA {schema}")
    cfg = Config(os.path.join(os.path.dirname(__file__), "..", "alembic.ini"))
    try:
        with engine.begin() as conn:
            cfg.attributes["connection"] = conn
            command.upgrade(cfg, "head")
            ids = {
                k: uuid4()
                for k in (
                    "tenant",
                    "teacher",
                    "subject",
                    "group",
                    "student",
                    "assessment",
                )
            }
            if True:
                c = conn
                c.execute(
                    text(
                        "INSERT INTO tenants (id, slug, name) VALUES (:t,'north','N')"
                    ),
                    {"t": ids["tenant"]},
                )
                c.execute(
                    text(
                        "INSERT INTO users (id, email_normalized, password_hash) "
                        "VALUES (:u,'t@e.test',:p)"
                    ),
                    {"u": ids["teacher"], "p": hash_password(PASSWORD)},
                )
                c.execute(
                    text(
                        "INSERT INTO memberships (id, tenant_id, user_id, role) "
                        "VALUES (gen_random_uuid(),:t,:u,'teacher')"
                    ),
                    {"t": ids["tenant"], "u": ids["teacher"]},
                )
                c.execute(
                    text(
                        "INSERT INTO subjects (id, tenant_id, code, name) "
                        "VALUES (:s,:t,'M','M')"
                    ),
                    {"s": ids["subject"], "t": ids["tenant"]},
                )
                c.execute(
                    text(
                        "INSERT INTO groups (id, tenant_id, subject_id, "
                        "owner_user_id, school_year, grade, section) "
                        "VALUES (:g,:t,:s,:u,2026,'7','A')"
                    ),
                    {
                        "g": ids["group"],
                        "t": ids["tenant"],
                        "s": ids["subject"],
                        "u": ids["teacher"],
                    },
                )
                c.execute(
                    text(
                        "INSERT INTO students (id, tenant_id, external_id, "
                        "first_name, last_name) "
                        "VALUES (:st,:t,'00123','A','B')"
                    ),
                    {"st": ids["student"], "t": ids["tenant"]},
                )
                c.execute(
                    text(
                        "INSERT INTO enrollments (id, tenant_id, group_id, "
                        "student_id) VALUES (gen_random_uuid(),:t,:g,:s)"
                    ),
                    {"t": ids["tenant"], "g": ids["group"], "s": ids["student"]},
                )
        app = create_app(auth_engine=engine, auth_origin=ORIGIN)
        app.state.auth_engine = engine
        app.state.auth_origin = ORIGIN
        app.state.dummy_hash = hash_password("dummy")
        yield app, ids, engine
    finally:
        engine.dispose()
        with admin.begin() as conn:
            conn.exec_driver_sql(f"DROP SCHEMA {schema} CASCADE")
        admin.dispose()


def make_exam(app, ids, *, duration=3600, attempts=2):
    c = TestClient(app, base_url=ORIGIN, client=("10.9.9.1", 5000))
    login = c.post(
        f"{API}/auth/login",
        json={
            "email": "t@e.test",
            "password": PASSWORD,
            "tenant_id": str(ids["tenant"]),
        },
        headers={"Origin": ORIGIN},
    )
    assert login.status_code == 200
    csrf = login.json()["csrf_token"]
    headers = {"Origin": ORIGIN, "X-CSRF-Token": csrf}
    created = c.post(
        f"{API}/tenants/{ids['tenant']}/assessments",
        json={"subject_id": str(ids["subject"]), "name": "C"},
        headers=headers,
    )
    assessment = created.json()["id"]
    q = c.post(
        f"{API}/tenants/{ids['tenant']}/questions",
        json={
            "subject_id": str(ids["subject"]),
            "type": "true_false",
            "stem": "Q",
            "points": "1.00",
            "bloom": "apply",
            "difficulty": 3,
            "tags": [],
            "body": {},
            "answer_key": {"correct": True},
        },
        headers=headers,
    )
    version = c.post(
        f"{API}/tenants/{ids['tenant']}/assessments/{assessment}/versions",
        json={
            "items": [
                {
                    "question_version_id": q.json()["version_id"],
                    "position": 0,
                    "max_points": "1.00",
                }
            ]
        },
        headers=headers,
    )
    assert version.status_code == 201
    assert (
        c.post(
            f"{API}/tenants/{ids['tenant']}/assessments/{assessment}/versions/1/publish",
            headers=headers,
        ).status_code
        == 200
    )
    with app.state.auth_engine.connect() as conn:
        exam_version = str(
            conn.scalar(
                text(
                    "SELECT id FROM exam_versions WHERE tenant_id = :t AND assessment_id = :a"
                ),
                {"t": ids["tenant"], "a": assessment},
            )
        )
    assignment = c.post(
        f"{API}/tenants/{ids['tenant']}/assignments",
        json={
            "group_id": str(ids["group"]),
            "exam_version_id": exam_version,
            "starts_at": (
                datetime.now(timezone.utc) - timedelta(minutes=5)
            ).isoformat(),
            "ends_at": (datetime.now(timezone.utc) + timedelta(hours=2)).isoformat(),
            "duration_seconds": duration,
            "max_attempts": attempts,
            "policy": {"order": "fixed", "feedback": "score"},
        },
        headers=headers,
    )
    assert assignment.status_code == 201, assignment.text
    pins = c.post(
        f"{API}/tenants/{ids['tenant']}/assignments/{assignment.json()['id']}/pins",
        headers=headers,
    )
    pin = {row["external_id"]: row["pin"] for row in pins.json()}["00123"]
    grant = TestClient(app, base_url=ORIGIN, client=("10.9.9.2", 5000)).post(
        f"{API}/student/access",
        json={
            "tenant_slug": "north",
            "assignment_code": assignment.json()["code"],
            "nie": "00123",
            "pin": pin,
        },
    )
    assert grant.status_code == 200, grant.text
    return assignment.json(), grant.json()


def parallel(app, calls):
    barrier = threading.Barrier(len(calls))
    results = [None] * len(calls)
    cookies = None

    def run(index, fn):
        client = TestClient(app, base_url=ORIGIN, client=("10.9.9.2", 5000))
        for name, value in cookies.items():
            client.cookies.set(name, value)
        barrier.wait()
        results[index] = fn(client)

    first = TestClient(app, base_url=ORIGIN, client=("10.9.9.2", 5000))
    cookies = first.cookies
    threads = [threading.Thread(target=run, args=(i, fn)) for i, fn in enumerate(calls)]
    for thread in threads:
        thread.start()
    for thread in threads:
        thread.join()
    return results


def test_concurrent_start_creates_one_attempt(env):
    app, ids, engine = env
    assignment, grant = make_exam(app, ids)
    _cookies = TestClient(app, base_url=ORIGIN, client=("10.9.9.2", 5000))

    def starter(client):
        return client.post(
            f"{API}/student/attempts",
            headers={
                "Origin": ORIGIN,
                "X-CSRF-Token": grant["csrf_token"],
            },
        )

    # seed the cookie jar used inside the threads
    _login_client = TestClient(app, base_url=ORIGIN, client=("10.9.9.2", 5000))
    pins = None
    with engine.connect() as conn:
        pins = conn.scalar(text("SELECT count(*) FROM enrollment_pins"))
    assert pins == 1
    # obtain a fresh student cookie to share
    staff = TestClient(app, base_url=ORIGIN, client=("10.9.9.1", 5000))
    staff_login = staff.post(
        f"{API}/auth/login",
        json={
            "email": "t@e.test",
            "password": PASSWORD,
            "tenant_id": str(ids["tenant"]),
        },
        headers={"Origin": ORIGIN},
    )
    csrf = staff_login.json()["csrf_token"]
    new_pins = staff.post(
        f"{API}/tenants/{ids['tenant']}/assignments/{assignment['id']}/pins",
        headers={"Origin": ORIGIN, "X-CSRF-Token": csrf},
    ).json()
    pin = {row["external_id"]: row["pin"] for row in new_pins}["00123"]
    fresh = TestClient(app, base_url=ORIGIN, client=("10.9.9.2", 5000)).post(
        f"{API}/student/access",
        json={
            "tenant_slug": "north",
            "assignment_code": assignment["code"],
            "nie": "00123",
            "pin": pin,
        },
    )
    assert fresh.status_code == 200
    student_csrf = fresh.json()["csrf_token"]
    token = fresh.cookies.get("__Host-student_session")

    barrier = threading.Barrier(4)
    results = []

    def run():
        client = TestClient(app, base_url=ORIGIN, client=("10.9.9.2", 5000))
        client.cookies.set("__Host-student_session", token)
        barrier.wait()
        results.append(
            client.post(
                f"{API}/student/attempts",
                headers={
                    "Origin": ORIGIN,
                    "X-CSRF-Token": student_csrf,
                },
            )
        )

    threads = [threading.Thread(target=run) for _ in range(4)]
    for thread in threads:
        thread.start()
    for thread in threads:
        thread.join()
    codes = sorted(r.status_code for r in results)
    assert codes == [200, 200, 200, 200], [r.text for r in results]
    assert len({r.json()["attempt_id"] for r in results}) == 1
    with engine.connect() as conn:
        assert conn.scalar(text("SELECT count(*) FROM attempts")) == 1


def test_concurrent_submit_same_key_returns_one_receipt(env):
    app, ids, engine = env
    assignment, grant = make_exam(app, ids)
    _student = TestClient(app, base_url=ORIGIN, client=("10.9.9.3", 5000))
    staff = TestClient(app, base_url=ORIGIN, client=("10.9.9.1", 5000))
    login = staff.post(
        f"{API}/auth/login",
        json={
            "email": "t@e.test",
            "password": PASSWORD,
            "tenant_id": str(ids["tenant"]),
        },
        headers={"Origin": ORIGIN},
    )
    csrf = login.json()["csrf_token"]
    new_pins = staff.post(
        f"{API}/tenants/{ids['tenant']}/assignments/{assignment['id']}/pins",
        headers={"Origin": ORIGIN, "X-CSRF-Token": csrf},
    ).json()
    pin = {row["external_id"]: row["pin"] for row in new_pins}["00123"]
    fresh = TestClient(app, base_url=ORIGIN, client=("10.9.9.3", 5000)).post(
        f"{API}/student/access",
        json={
            "tenant_slug": "north",
            "assignment_code": assignment["code"],
            "nie": "00123",
            "pin": pin,
        },
    )
    assert fresh.status_code == 200
    student_csrf = fresh.json()["csrf_token"]
    token = fresh.cookies.get("__Host-student_session")
    state = TestClient(app, base_url=ORIGIN, client=("10.9.9.3", 5000))
    state.cookies.set("__Host-student_session", token)
    attempt = state.post(
        f"{API}/student/attempts",
        headers={
            "Origin": ORIGIN,
            "X-CSRF-Token": student_csrf,
        },
    ).json()

    barrier = threading.Barrier(4)
    results = []

    def run():
        client = TestClient(app, base_url=ORIGIN, client=("10.9.9.3", 5000))
        client.cookies.set("__Host-student_session", token)
        barrier.wait()
        results.append(
            client.post(
                f"{API}/student/attempts/{attempt['attempt_id']}/submit",
                headers={
                    "Origin": ORIGIN,
                    "X-CSRF-Token": student_csrf,
                    "Idempotency-Key": "concurrent-key-01",
                },
            )
        )

    threads = [threading.Thread(target=run) for _ in range(4)]
    for thread in threads:
        thread.start()
    for thread in threads:
        thread.join()
    codes = sorted(r.status_code for r in results)
    print("CONCURRENT SUBMIT CODES", codes, [r.text[:120] for r in results])
    assert codes == [200, 200, 200, 200], codes
    assert len({json.dumps(r.json(), sort_keys=True) for r in results}) == 1
    with engine.connect() as conn:
        assert (
            conn.scalar(
                text("SELECT count(*) FROM attempts WHERE id = :a"),
                {"a": attempt["attempt_id"]},
            )
            == 1
        )
        assert (
            conn.scalar(
                text("SELECT count(*) FROM idempotency_records WHERE scope = :s"),
                {"s": f"submit:{attempt['attempt_id']}"},
            )
            == 1
        )
        assert (
            conn.scalar(
                text("SELECT count(*) FROM idempotency_records WHERE scope = :s"),
                {"s": f"submit:{attempt['attempt_id']}"},
            )
            == 1
        )
