"""Independent verifier probes for F3 live support."""

import os
import time
from datetime import datetime, timedelta, timezone
from hashlib import sha256
from pathlib import Path
from types import SimpleNamespace
from uuid import uuid4

import pytest
from alembic import command
from alembic.config import Config
from fastapi.testclient import TestClient
from sqlalchemy import create_engine, text
from sqlalchemy.exc import IntegrityError

API = "/api/v1"
ORIGIN = "https://demo.example.test"
PASSWORD = "synthetic probe credential"
NIE_ONE = "00123"
NIE_TWO = "00124"


def _seed(engine, ids):
    from app.auth.domain import hash_password

    users = {
        "teacher": "probe.teacher@example.test",
        "teacher2": "probe.teacher2@example.test",
        "admin": "probe.admin@example.test",
        "director": "probe.director@example.test",
        "supervisor": "probe.supervisor@example.test",
        "committee": "probe.committee@example.test",
        "south_admin": "probe.south@example.test",
        "south_teacher": "probe.south.teacher@example.test",
    }
    with engine.begin() as conn:
        conn.execute(
            text(
                "INSERT INTO tenants (id, slug, name) VALUES (:north, 'probe-north', 'Probe North'), (:south, 'probe-south', 'Probe South')"
            ),
            ids,
        )
        for key, email in users.items():
            conn.execute(
                text(
                    "INSERT INTO users (id, email_normalized, password_hash) VALUES (:id, :email, :pw)"
                ),
                {"id": ids[key], "email": email, "pw": hash_password(PASSWORD)},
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
                    "INSERT INTO memberships (id, tenant_id, user_id, role) VALUES (gen_random_uuid(), :t, :u, :r)"
                ),
                {"t": ids[tenant], "u": ids[key], "r": role},
            )
        for key, tenant, code in (
            ("math", "north", "MATH"),
            ("math_south", "south", "MATH"),
        ):
            conn.execute(
                text(
                    "INSERT INTO subjects (id, tenant_id, code, name) VALUES (:id, :t, :c, 'Mathematics')"
                ),
                {"id": ids[key], "t": ids[tenant], "c": code},
            )
        for key, tenant, subject, owner in (
            ("group_teacher", "north", "math", "teacher"),
            ("group_teacher2", "north", "math", "teacher2"),
            ("group_south", "south", "math_south", "south_teacher"),
        ):
            conn.execute(
                text(
                    "INSERT INTO groups (id, tenant_id, subject_id, owner_user_id, school_year, grade, section) VALUES (:id, :t, :s, :o, 2026, '7', 'A')"
                ),
                {"id": ids[key], "t": ids[tenant], "s": ids[subject], "o": ids[owner]},
            )
        for key, tenant, ext, first, last in (
            ("student_one", "north", NIE_ONE, "Ana", "Lopez"),
            ("student_two", "north", NIE_TWO, "Beto", "Ruiz"),
            ("student_south", "south", NIE_ONE, "Carla", "Sur"),
        ):
            conn.execute(
                text(
                    "INSERT INTO students (id, tenant_id, external_id, first_name, last_name) VALUES (:id, :t, :e, :f, :l)"
                ),
                {"id": ids[key], "t": ids[tenant], "e": ext, "f": first, "l": last},
            )
        for key, student, group in (
            ("enroll_one", "student_one", "group_teacher"),
            ("enroll_two", "student_two", "group_teacher"),
            ("enroll_south", "student_south", "group_south"),
        ):
            conn.execute(
                text(
                    "INSERT INTO enrollments (id, tenant_id, group_id, student_id) VALUES (:id, :t, :g, :s)"
                ),
                {
                    "id": ids[key],
                    "t": ids["north"] if key != "enroll_south" else ids["south"],
                    "g": ids[group],
                    "s": ids[student],
                },
            )
        # Questions: two in the exam, one same-type spare, one different type spare.
        questions = {
            "q_tf": ("true_false", {"correct": True}, "2.50"),
            "q_short": ("short_answer", {"accepted": ["synthetic"]}, "3.00"),
            "q_tf_spare": ("true_false", {"correct": False}, "2.50"),
            "q_short_spare": ("short_answer", {"accepted": ["spare"]}, "3.00"),
            "q_single": ("single_choice", {"correct": "a"}, "2.00"),
        }
        for key, (qtype, answer_key, points) in questions.items():
            conn.execute(
                text(
                    "INSERT INTO questions (id, tenant_id, subject_id, owner_user_id) VALUES (:id, :t, :s, :o)"
                ),
                {
                    "id": ids[key],
                    "t": ids["north"],
                    "s": ids["math"],
                    "o": ids["teacher"],
                },
            )
            conn.execute(
                text(
                    "INSERT INTO question_versions (id, tenant_id, question_id, version, type, stem, body, answer_key, points, bloom, difficulty, tags) "
                    "VALUES (:id, :t, :q, 1, :ty, :stem, '{}'::jsonb, CAST(:ak AS jsonb), :p, 'apply', 3, '[]'::jsonb)"
                ),
                {
                    "id": ids[key + "_v"],
                    "t": ids["north"],
                    "q": ids[key],
                    "ty": qtype,
                    "stem": f"Synthetic {key}",
                    "ak": __import__("json").dumps(answer_key),
                    "p": points,
                },
            )
        conn.execute(
            text(
                "INSERT INTO assessments (id, tenant_id, subject_id, owner_user_id, name) VALUES (:id, :t, :s, :o, 'Probe exam')"
            ),
            {
                "id": ids["assessment"],
                "t": ids["north"],
                "s": ids["math"],
                "o": ids["teacher"],
            },
        )
        conn.execute(
            text(
                "INSERT INTO exam_versions (id, tenant_id, assessment_id, version, status, blueprint, feedback_policy) VALUES (:id, :t, :a, 1, 'draft', '{}'::jsonb, '{}'::jsonb)"
            ),
            {"id": ids["exam_version"], "t": ids["north"], "a": ids["assessment"]},
        )
        for pos, key in enumerate(("q_tf_v", "q_short_v")):
            conn.execute(
                text(
                    "INSERT INTO version_items (id, tenant_id, exam_version_id, question_version_id, position, max_points) VALUES (:id, :t, :e, :q, :p, :m)"
                ),
                {
                    "id": ids[f"vi{pos}"],
                    "t": ids["north"],
                    "e": ids["exam_version"],
                    "q": ids[key],
                    "p": pos,
                    "m": "2.50",
                },
            )
        conn.execute(
            text(
                "UPDATE exam_versions SET status = 'published', published_at = now() WHERE id = :id"
            ),
            {"id": ids["exam_version"]},
        )
        conn.execute(
            text(
                "INSERT INTO assignments (id, tenant_id, group_id, exam_version_id, code, starts_at, ends_at, duration_seconds, max_attempts, policy) "
                "VALUES (:id, :t, :g, :e, 'PROBE1', now() - interval '1 hour', now() + interval '2 hours', 3600, 1, '{}'::jsonb)"
            ),
            {
                "id": ids["assignment"],
                "t": ids["north"],
                "g": ids["group_teacher"],
                "e": ids["exam_version"],
            },
        )
        for key, pin in (("enroll_one", "123456"), ("enroll_two", "654321")):
            conn.execute(
                text(
                    "INSERT INTO enrollment_pins (id, tenant_id, enrollment_id, pin_digest) VALUES (gen_random_uuid(), :t, :e, :p)"
                ),
                {"t": ids["north"], "e": ids[key], "p": sha256(pin.encode()).digest()},
            )


@pytest.fixture
def env():
    url = os.environ.get("TEST_DATABASE_URL")
    if not url:
        pytest.skip("TEST_DATABASE_URL required")
    from app.main import create_app

    schema = f"probe_{uuid4().hex}"
    admin_engine = create_engine(url, hide_parameters=True)
    engine = create_engine(
        url, hide_parameters=True, connect_args={"options": f"-csearch_path={schema}"}
    )
    with admin_engine.begin() as conn:
        conn.exec_driver_sql(f"CREATE SCHEMA {schema}")
    try:
        config = Config(str(Path.cwd() / "alembic.ini"))
        with engine.begin() as conn:
            config.attributes["connection"] = conn
            command.upgrade(config, "head")
        names = (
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
            "enroll_one",
            "enroll_two",
            "enroll_south",
            "assessment",
            "exam_version",
            "vi0",
            "vi1",
            "assignment",
            *[
                f"{k}{suffix}"
                for k in ("q_tf", "q_short", "q_tf_spare", "q_short_spare", "q_single")
                for suffix in ("", "_v")
            ],
        )
        ids = {name: uuid4() for name in names}
        _seed(engine, ids)
        app = create_app(auth_engine=engine, auth_origin=ORIGIN)
        yield SimpleNamespace(app=app, engine=engine, ids=ids)
    finally:
        engine.dispose()
        with admin_engine.begin() as conn:
            conn.exec_driver_sql(f"DROP SCHEMA {schema} CASCADE")
        admin_engine.dispose()


def staff(env, key):
    client = TestClient(env.app, base_url=ORIGIN)
    client.__enter__()
    email = {
        "south_admin": "probe.south@example.test",
        "south_teacher": "probe.south.teacher@example.test",
    }.get(key, f"probe.{key}@example.test")
    response = client.post(
        f"{API}/auth/login",
        json={
            "email": email,
            "password": PASSWORD,
            "tenant_id": str(
                env.ids["north"]
                if key not in {"south_admin", "south_teacher"}
                else env.ids["south"]
            ),
        },
        headers={"Origin": ORIGIN},
    )
    assert response.status_code == 200, response.text
    return client, response.json()["csrf_token"]


def student(env, nie=NIE_ONE, client=None):
    client = client or TestClient(env.app, base_url=ORIGIN)
    client.__enter__()
    access = client.post(
        f"{API}/student/access",
        json={
            "tenant_slug": "probe-north",
            "assignment_code": "PROBE1",
            "nie": nie,
            "pin": "123456" if nie == NIE_ONE else "654321",
        },
    )
    assert access.status_code == 200, access.text
    csrf = access.json()["csrf_token"]
    started = client.post(
        f"{API}/student/attempts", headers={"Origin": ORIGIN, "X-CSRF-Token": csrf}
    )
    assert started.status_code == 200, started.text
    return client, csrf, started.json()


def hdrs(csrf):
    return {"Origin": ORIGIN, "X-CSRF-Token": csrf}


def cmd(
    client, csrf, tenant, attempt, key, kind, motive="Synthetic motive", payload=None
):
    return client.post(
        f"{API}/tenants/{tenant}/attempts/{attempt}/commands",
        headers={**hdrs(csrf), "Idempotency-Key": key},
        json={"kind": kind, "motive": motive, "payload": payload or {}},
    )


def event(kind, at=None, payload=None, event_id=None):
    return {
        "event_id": str(event_id or uuid4()),
        "type": kind,
        "occurred_at": (at or datetime.now(timezone.utc)).isoformat(),
        "payload": payload or {},
    }


def post_events(client, csrf, attempt, events):
    return client.post(
        f"{API}/student/attempts/{attempt}/events",
        json={"events": events},
        headers=hdrs(csrf),
    )


def ws_headers(client):
    cookies = []
    for name in ("__Host-staff_session", "__Host-student_session"):
        value = client.cookies.get(name)
        if value:
            cookies.append(f"{name}={value}")
    return {"cookie": "; ".join(cookies)} if cookies else {}


def expect_close(client, path, code):
    from starlette.websockets import WebSocketDisconnect

    with client.websocket_connect(path, headers=ws_headers(client)) as socket:
        with pytest.raises(WebSocketDisconnect) as closed:
            socket.receive_json()
        assert closed.value.code == code


def one(conn, sql, params=None):
    return conn.execute(text(sql), params or {}).scalar_one_or_none()


def test_migration_preserves_and_reverses(env):
    from alembic.config import Config

    config = Config(str(Path.cwd() / "alembic.ini"))
    engine = env.engine
    with engine.begin() as conn:
        conn.execute(text("CREATE TABLE probe_keep (n integer)"))
        conn.execute(text("INSERT INTO probe_keep VALUES (7)"))
    counts = ("attempts", "answers", "audit_events", "grade_revisions")
    hashes = "SELECT md5(string_agg(row_to_json(t)::text, '|' ORDER BY row_to_json(t)::text)) FROM {} AS t"
    with engine.connect() as conn:
        before = tuple(one(conn, f"SELECT count(*) FROM {t}") for t in counts)
        before_hash = tuple(one(conn, hashes.format(t)) for t in counts)
    with engine.begin() as conn:
        config.attributes["connection"] = conn
        command.downgrade(config, "0011_grading")
    with engine.connect() as conn:
        after_down = tuple(one(conn, f"SELECT count(*) FROM {t}") for t in counts)
        assert after_down == before
        assert tuple(one(conn, hashes.format(t)) for t in counts) == before_hash
        assert (
            one(
                conn,
                "SELECT count(*) FROM information_schema.columns WHERE table_name='attempts' AND column_name IN ('paused_at','paused_seconds','extra_attempts','last_sequence')",
            )
            == 0
        )
        assert (
            one(
                conn,
                "SELECT count(*) FROM information_schema.tables WHERE table_schema = current_schema() AND table_name IN ('attempt_events','incidents','attempt_messages','attempt_commands','assignment_sequences')",
            )
            == 0
        )
        assert one(conn, "SELECT n FROM probe_keep") == 7
    with engine.begin() as conn:
        config.attributes["connection"] = conn
        command.upgrade(config, "0012_support")
    with engine.connect() as conn:
        assert tuple(one(conn, f"SELECT count(*) FROM {t}") for t in counts) == before
        assert tuple(one(conn, hashes.format(t)) for t in counts) == before_hash
        assert (
            one(
                conn,
                "SELECT count(*) FROM attempts WHERE paused_seconds=0 AND extra_attempts=0 AND last_sequence=0 AND paused_at IS NULL",
            )
            == before[0]
        )
        assert (
            one(
                conn,
                "SELECT count(*) FROM pg_indexes WHERE schemaname = current_schema() AND indexname = 'uq_incidents_open'",
            )
            == 1
        )
        assert (
            one(
                conn,
                "SELECT count(*) FROM pg_constraint WHERE conname IN ('fk_attempt_events_attempt_in_tenant','ck_incidents_window','ck_attempt_commands_request_hash','ck_attempts_paused_seconds')",
            )
            == 4
        )
        # every new table carries the tenant/attempt composite FK where expected
        for name in (
            "attempt_events",
            "incidents",
            "attempt_messages",
            "attempt_commands",
        ):
            assert (
                one(
                    conn,
                    "SELECT count(*) FROM pg_constraint WHERE conname = :n",
                    {"n": f"fk_{name}_attempt_in_tenant"},
                )
                == 1
            )
        assert (
            one(
                conn,
                "SELECT count(*) FROM pg_constraint WHERE conname='fk_assignment_sequences_assignment_in_tenant'",
            )
            == 1
        )


def test_migration_constraints_and_sequence(env):
    ids = env.ids  # noqa: F841
    attempt = one_with_attempt(env)
    with env.engine.begin() as conn:
        conn.execute(
            text(
                "INSERT INTO attempt_events (id, tenant_id, attempt_id, event_uuid, type, occurred_at) VALUES (gen_random_uuid(), :t, :a, :e, 'visibility_hidden', now())"
            ),
            {"t": ids["north"], "a": attempt, "e": uuid4()},
        )
    # duplicate uuid
    uid = uuid4()
    with env.engine.begin() as conn:
        conn.execute(
            text(
                "INSERT INTO attempt_events (id, tenant_id, attempt_id, event_uuid, type, occurred_at) VALUES (gen_random_uuid(), :t, :a, :e, 'network_lost', now())"
            ),
            {"t": ids["north"], "a": attempt, "e": uid},
        )
    with pytest.raises(IntegrityError):
        with env.engine.begin() as conn:
            conn.execute(
                text(
                    "INSERT INTO attempt_events (id, tenant_id, attempt_id, event_uuid, type, occurred_at) VALUES (gen_random_uuid(), :t, :a, :e, 'network_lost', now())"
                ),
                {"t": ids["north"], "a": attempt, "e": uid},
            )
    for sql, params in (
        (
            "INSERT INTO incidents (id, tenant_id, attempt_id, kind, severity, first_occurred_at, last_occurred_at, occurrences) VALUES (gen_random_uuid(), :t, :a, 'focus_lost', 'critical', now(), now(), 1)",
            {"t": ids["north"], "a": attempt},
        ),
        (
            "INSERT INTO incidents (id, tenant_id, attempt_id, kind, severity, first_occurred_at, last_occurred_at, occurrences) VALUES (gen_random_uuid(), :t, :a, 'focus_lost', 'notice', now(), now(), 0)",
            {"t": ids["north"], "a": attempt},
        ),
        (
            "INSERT INTO incidents (id, tenant_id, attempt_id, kind, severity, first_occurred_at, last_occurred_at, occurrences) VALUES (gen_random_uuid(), :t, :a, 'focus_lost', 'notice', now(), now() - interval '1 minute', 1)",
            {"t": ids["north"], "a": attempt},
        ),
        (
            "INSERT INTO attempt_messages (id, tenant_id, attempt_id, author_user_id, body) VALUES (gen_random_uuid(), :t, :a, :u, '   ')",
            {"t": ids["north"], "a": attempt, "u": ids["teacher"]},
        ),
        (
            "INSERT INTO attempt_commands (id, tenant_id, attempt_id, kind, motive, actor_user_id, idempotency_key, request_hash) VALUES (gen_random_uuid(), :t, :a, 'pause', 'x', :u, 'short', repeat('a',64))",
            {"t": ids["north"], "a": attempt, "u": ids["teacher"]},
        ),
        (
            "INSERT INTO attempt_commands (id, tenant_id, attempt_id, kind, motive, actor_user_id, idempotency_key, request_hash) VALUES (gen_random_uuid(), :t, :a, 'pause', 'x', :u, 'valid-key-1', 'ZZ')",
            {"t": ids["north"], "a": attempt, "u": ids["teacher"]},
        ),
        (
            "INSERT INTO assignment_sequences (tenant_id, assignment_id, last_sequence) VALUES (:t, :g, -1)",
            {"t": ids["north"], "g": ids["group_teacher"]},
        ),
    ):
        with pytest.raises(IntegrityError):
            with env.engine.begin() as conn:
                conn.execute(text(sql), params)
    # two open incidents of one kind are impossible; resolved history is allowed
    with env.engine.begin() as conn:
        conn.execute(
            text(
                "INSERT INTO incidents (id, tenant_id, attempt_id, kind, severity, first_occurred_at, last_occurred_at) VALUES (gen_random_uuid(), :t, :a, 'camera_issue', 'notice', now(), now())"
            ),
            {"t": ids["north"], "a": attempt},
        )
        conn.execute(
            text(
                "UPDATE incidents SET state='resolved', resolved_by=:u, resolved_at=now(), resolution_note='done' WHERE attempt_id=:a"
            ),
            {"u": ids["teacher"], "a": attempt},
        )
        conn.execute(
            text(
                "INSERT INTO incidents (id, tenant_id, attempt_id, kind, severity, first_occurred_at, last_occurred_at) VALUES (gen_random_uuid(), :t, :a, 'camera_issue', 'notice', now(), now())"
            ),
            {"t": ids["north"], "a": attempt},
        )
    # sequence allocation increments under concurrent connections
    with env.engine.connect() as c1, env.engine.connect() as c2:
        c1.execute(
            text(
                "INSERT INTO assignment_sequences (tenant_id, assignment_id, last_sequence) VALUES (:t, :g, 0)"
            ),
            {"t": ids["north"], "g": ids["assignment"]},
        )
        c1.commit()
        s1 = c1.execute(
            text(
                "UPDATE assignment_sequences SET last_sequence=last_sequence+1 WHERE tenant_id=:t AND assignment_id=:g RETURNING last_sequence"
            ),
            {"t": ids["north"], "g": ids["assignment"]},
        ).scalar_one()
        c1.commit()
        s2 = c2.execute(
            text(
                "UPDATE assignment_sequences SET last_sequence=last_sequence+1 WHERE tenant_id=:t AND assignment_id=:g RETURNING last_sequence"
            ),
            {"t": ids["north"], "g": ids["assignment"]},
        ).scalar_one()
        c2.commit()
        assert (s1, s2) == (1, 2)


def one_with_attempt(env):
    with env.engine.begin() as conn:
        return conn.execute(
            text(
                "INSERT INTO attempts (id, tenant_id, assignment_id, enrollment_id, student_id, attempt_no, status, started_at, deadline_at, last_seen_at) VALUES (gen_random_uuid(), :t, :g, :e, :s, 1, 'active', now(), now() + interval '1 hour', now()) RETURNING id"
            ),
            {
                "t": env.ids["north"],
                "g": env.ids["assignment"],
                "e": env.ids["enroll_one"],
                "s": env.ids["student_one"],
            },
        ).scalar_one()


def test_attempt_view_field_set_and_events(env):
    ids = env.ids  # noqa: F841
    student_client, csrf, attempt = student(env)
    attempt_id = attempt["attempt_id"]
    expected = {
        "attempt_id",
        "status",
        "started_at",
        "deadline_at",
        "submitted_at",
        "assignment_code",
        "items",
        "answers",
    }
    got = student_client.get(f"{API}/student/attempts/{attempt_id}")
    assert got.status_code == 200
    assert set(got.json()) == expected
    assert set(got.json()["items"][0]) == {
        "item_id",
        "position",
        "type",
        "stem",
        "body",
        "points",
        "max_points",
    }
    before = student_client.get(f"{API}/student/attempts/{attempt_id}").json()  # noqa: F841

    e1 = event("visibility_hidden", datetime.now(timezone.utc) - timedelta(seconds=30))
    first = post_events(student_client, csrf, attempt_id, [e1])
    assert first.status_code == 200, first.text
    assert first.json()["accepted"] == 1 and first.json()["duplicates"] == 0
    replay = post_events(student_client, csrf, attempt_id, [e1])
    assert replay.json() == {
        "accepted": 0,
        "duplicates": 1,
        "incidents": first.json()["incidents"],
    }
    with env.engine.connect() as conn:
        assert (
            one(
                conn,
                "SELECT count(*) FROM attempt_events WHERE attempt_id=:a",
                {"a": attempt_id},
            )
            == 1
        )
        assert (
            one(
                conn,
                "SELECT count(*) FROM incidents WHERE attempt_id=:a AND kind='focus_lost'",
                {"a": attempt_id},
            )
            == 1
        )
        assert (
            one(
                conn,
                "SELECT occurrences FROM incidents WHERE attempt_id=:a AND kind='focus_lost'",
                {"a": attempt_id},
            )
            == 1
        )
        assert (
            one(
                conn,
                "SELECT count(*) FROM audit_events WHERE target_id=:a",
                {"a": attempt_id},
            )
            == 0
        )

    second = post_events(
        student_client,
        csrf,
        attempt_id,
        [
            event("fullscreen_exit"),
            event("camera_unavailable"),
            event("permission_denied"),
            event("preflight_failed"),
        ],
    )
    assert second.status_code == 200, second.text
    assert second.json()["accepted"] == 4
    kinds = {row["kind"]: row for row in second.json()["incidents"]}
    assert set(kinds) == {"focus_lost", "camera_issue", "preflight_issue"}
    assert kinds["focus_lost"]["occurrences"] == 2
    assert kinds["camera_issue"]["occurrences"] == 2
    with env.engine.connect() as conn:
        assert (
            one(
                conn,
                "SELECT count(*) FROM incidents WHERE attempt_id=:a AND state='open'",
                {"a": attempt_id},
            )
            == 3
        )
        assert (
            one(conn, "SELECT status FROM attempts WHERE id=:a", {"a": attempt_id})
            == "active"
        )
        assert (
            one(
                conn,
                "SELECT count(*) FROM audit_events WHERE target_id=:a",
                {"a": attempt_id},
            )
            == 0
        )
        assert (
            one(conn, "SELECT paused_at FROM attempts WHERE id=:a", {"a": attempt_id})
            is None
        )
    after = student_client.get(f"{API}/student/attempts/{attempt_id}").json()
    assert after["status"] == "active" and set(after) == expected

    with engine_time(env):
        pass
    # 0 and 51 events are rejected, and an invalid second event never persists a first
    assert post_events(student_client, csrf, attempt_id, []).status_code == 422
    assert (
        post_events(
            student_client, csrf, attempt_id, [event("visibility_visible")] * 51
        ).status_code
        == 422
    )
    with env.engine.connect() as conn:
        before_count = one(
            conn,
            "SELECT count(*) FROM attempt_events WHERE attempt_id=:a",
            {"a": attempt_id},
        )
    mixed = post_events(
        student_client,
        csrf,
        attempt_id,
        [
            event("network_lost"),
            {
                "event_id": str(uuid4()),
                "type": "not_a_kind",
                "occurred_at": datetime.now(timezone.utc).isoformat(),
            },
        ],
    )
    assert mixed.status_code == 422, mixed.text
    with env.engine.connect() as conn:
        assert (
            one(
                conn,
                "SELECT count(*) FROM attempt_events WHERE attempt_id=:a",
                {"a": attempt_id},
            )
            == before_count
        )
    naive = {
        "event_id": str(uuid4()),
        "type": "visibility_hidden",
        "occurred_at": datetime.now(timezone.utc).replace(tzinfo=None).isoformat(),
    }
    assert post_events(student_client, csrf, attempt_id, [naive]).status_code == 422
    big = post_events(
        student_client,
        csrf,
        attempt_id,
        [event("visibility_hidden", payload={"blob": "x" * 2200})],
    )
    assert big.status_code == 422, big.text
    # origin and CSRF
    assert (
        student_client.post(
            f"{API}/student/attempts/{attempt_id}/events",
            json={"events": [event("visibility_visible")]},
            headers={"X-CSRF-Token": csrf},
        ).status_code
        == 403
    )
    assert (
        student_client.post(
            f"{API}/student/attempts/{attempt_id}/events",
            json={"events": [event("visibility_visible")]},
            headers={"Origin": "https://evil.example.test", "X-CSRF-Token": csrf},
        ).status_code
        == 403
    )
    # cross-student 404
    other, other_csrf, _ = student(env, NIE_TWO)
    assert (
        post_events(
            other, other_csrf, attempt_id, [event("visibility_visible")]
        ).status_code
        == 404
    )
    # submit then 409 and answers preserved
    answer = student_client.put(
        f"{API}/student/attempts/{attempt_id}/answers/{attempt['items'][0]['item_id']}",
        json={"response": {"value": True}},
        headers=hdrs(csrf),
    )
    assert answer.status_code == 200, answer.text
    submitted = student_client.post(
        f"{API}/student/attempts/{attempt_id}/submit",
        headers={**hdrs(csrf), "Idempotency-Key": "probe-submit-key-0001"},
        json={},
    )
    assert submitted.status_code == 200, submitted.text
    closed = post_events(
        student_client, csrf, attempt_id, [event("visibility_visible")]
    )
    assert closed.status_code == 409 and closed.json()["code"] == "attempt_closed"
    final = student_client.get(f"{API}/student/attempts/{attempt_id}").json()
    assert final["status"] == "submitted"
    assert len(final["answers"]) == 1


class engine_time:
    def __init__(self, env):
        self.engine = env.engine

    def __enter__(self):
        return self

    def __exit__(self, *args):
        return False


def make_paused(env, client, csrf, attempt, teacher, teacher_csrf):
    response = cmd(
        teacher,
        teacher_csrf,
        env.ids["north"],
        attempt,
        "probe-pause-key-0001",
        "pause",
    )
    assert response.status_code == 200, response.text
    return response


def test_support_state_pause_submit_ack(env):
    ids = env.ids  # noqa: F841
    student_client, csrf, attempt = student(env)
    attempt_id = attempt["attempt_id"]
    teacher, teacher_csrf = staff(env, "teacher")
    item0 = attempt["items"][0]["item_id"]
    saved = student_client.put(
        f"{API}/student/attempts/{attempt_id}/answers/{item0}",
        json={"response": {"value": True}},
        headers=hdrs(csrf),
    )
    assert saved.status_code == 200
    for n in range(3):
        sent = cmd(
            teacher,
            teacher_csrf,
            ids["north"],
            attempt_id,
            f"probe-msg-key-000{n}",
            "message",
            payload={"body": f"Message {n}"},
        )
        assert sent.status_code == 200, sent.text
    support = student_client.get(f"{API}/student/attempts/{attempt_id}/support")
    assert support.status_code == 200
    body = support.json()
    assert set(body) == {
        "attempt_id",
        "status",
        "paused",
        "paused_at",
        "extra_attempts",
        "deadline_at",
        "messages",
    }
    assert [m["body"] for m in body["messages"]] == [
        "Message 0",
        "Message 1",
        "Message 2",
    ]
    assert set(body["messages"][0]) == {"id", "body", "created_at", "acknowledged_at"}
    assert (
        "answer_key" not in support.text
        and "nie" not in support.text
        and "pin" not in support.text
    )

    # ack ownership: other student cannot ack, owner can and again idempotently
    other, other_csrf, _ = student(env, NIE_TWO)
    message_id = body["messages"][0]["id"]
    assert (
        other.post(
            f"{API}/student/attempts/{attempt_id}/messages/{message_id}/ack",
            headers=hdrs(other_csrf),
        ).status_code
        == 404
    )
    ack1 = student_client.post(
        f"{API}/student/attempts/{attempt_id}/messages/{message_id}/ack",
        headers=hdrs(csrf),
    )
    assert ack1.status_code == 200 and ack1.json()["message_id"] == message_id
    ack2 = student_client.post(
        f"{API}/student/attempts/{attempt_id}/messages/{message_id}/ack",
        headers=hdrs(csrf),
    )
    assert ack2.json()["acknowledged_at"] == ack1.json()["acknowledged_at"]

    # pause: autosave 409, existing answer intact, submit allowed, deadline shifted
    before_deadline = body["deadline_at"]
    paused = make_paused(env, student_client, csrf, attempt_id, teacher, teacher_csrf)
    assert paused.json()["result"]["paused_at"]
    blocked = student_client.put(
        f"{API}/student/attempts/{attempt_id}/answers/{attempt['items'][1]['item_id']}",
        json={"response": {"value": "x"}},
        headers=hdrs(csrf),
    )
    assert blocked.status_code == 409 and blocked.json()["code"] == "attempt_paused"
    during = student_client.get(f"{API}/student/attempts/{attempt_id}/support").json()
    assert during["paused"] is True and during["deadline_at"] == before_deadline
    assert (
        len(
            student_client.get(f"{API}/student/attempts/{attempt_id}").json()["answers"]
        )
        == 1
    )
    time.sleep(1.2)
    mid = student_client.get(f"{API}/student/attempts/{attempt_id}/support").json()
    assert mid["deadline_at"] == before_deadline
    submitted = student_client.post(
        f"{API}/student/attempts/{attempt_id}/submit",
        headers={**hdrs(csrf), "Idempotency-Key": "probe-submit-while-paused-0001"},
        json={},
    )
    assert submitted.status_code == 200, submitted.text
    final = student_client.get(f"{API}/student/attempts/{attempt_id}").json()
    assert final["status"] == "submitted" and len(final["answers"]) == 1


def test_commands_deadline_extend_new_attempt_permissions(env):
    ids = env.ids  # noqa: F841
    client, csrf, attempt = student(env)
    attempt_id = attempt["attempt_id"]
    teacher, teacher_csrf = staff(env, "teacher")
    support = client.get(f"{API}/student/attempts/{attempt_id}/support").json()
    d0 = support["deadline_at"]
    assert (
        make_paused(env, client, csrf, attempt_id, teacher, teacher_csrf).status_code
        == 200
    )
    time.sleep(1.3)
    resumed = cmd(
        teacher,
        teacher_csrf,
        ids["north"],
        attempt_id,
        "probe-resume-key-0001",
        "resume",
    )
    assert resumed.status_code == 200, resumed.text
    d1 = resumed.json()["result"]["deadline_at"]
    assert d1 > d0
    assert resumed.json()["result"]["paused_seconds"] >= 1
    # resume again is an invalid state and writes nothing
    with env.engine.connect() as conn:
        before = one(conn, "SELECT count(*) FROM attempt_commands")
    assert (
        cmd(
            teacher,
            teacher_csrf,
            ids["north"],
            attempt_id,
            "probe-resume-key-0002",
            "resume",
        ).status_code
        == 409
    )
    with env.engine.connect() as conn:
        assert one(conn, "SELECT count(*) FROM attempt_commands") == before
    # extend bounds
    for seconds, status in ((59, 422), (0, 422), (3601, 422), (True, 422)):
        assert (
            cmd(
                teacher,
                teacher_csrf,
                ids["north"],
                attempt_id,
                f"probe-extend-key-{seconds}",
                "extend",
                payload={"seconds": seconds},
            ).status_code
            == status
        )
    extended = cmd(
        teacher,
        teacher_csrf,
        ids["north"],
        attempt_id,
        "probe-extend-key-3600",
        "extend",
        payload={"seconds": 3600},
    )
    assert extended.status_code == 200
    # idempotent replay is the same result; same key different body is 409
    replay = cmd(
        teacher,
        teacher_csrf,
        ids["north"],
        attempt_id,
        "probe-extend-key-3600",
        "extend",
        payload={"seconds": 3600},
    )
    assert (
        replay.status_code == 200
        and replay.json()["result"] == extended.json()["result"]
    )
    conflict = cmd(
        teacher,
        teacher_csrf,
        ids["north"],
        attempt_id,
        "probe-extend-key-3600",
        "extend",
        payload={"seconds": 60},
    )
    assert conflict.status_code == 409 and conflict.json()["code"] == "command_conflict"
    # motive required; unknown kind; key required
    assert (
        cmd(
            teacher,
            teacher_csrf,
            ids["north"],
            attempt_id,
            "probe-motive-key-0001",
            "pause",
            motive="   ",
        ).status_code
        == 422
    )
    assert (
        cmd(
            teacher,
            teacher_csrf,
            ids["north"],
            attempt_id,
            "probe-kind-key-0001",
            "teleport",
        ).status_code
        == 422
    )
    assert (
        teacher.post(
            f"{API}/tenants/{ids['north']}/attempts/{attempt_id}/commands",
            headers=hdrs(teacher_csrf),
            json={"kind": "pause", "motive": "x", "payload": {}},
        ).status_code
        == 422
    )
    # every applied command audited
    with env.engine.connect() as conn:
        actions = [
            r[0]
            for r in conn.execute(
                text(
                    "SELECT action FROM audit_events WHERE target_id=:a ORDER BY created_at, id"
                ),
                {"a": attempt_id},
            )
        ]
    assert (
        "attempt.pause" in actions
        and "attempt.resume" in actions
        and "attempt.extend" in actions
    )
    assert len(actions) == len(set(actions)) == 3

    # new_attempt: max_attempts=1, one extra attempt allowed
    assert (
        cmd(
            teacher,
            teacher_csrf,
            ids["north"],
            attempt_id,
            "probe-new-key-0001",
            "new_attempt",
        ).status_code
        == 200
    )
    replay_new = cmd(
        teacher,
        teacher_csrf,
        ids["north"],
        attempt_id,
        "probe-new-key-0001",
        "new_attempt",
    )
    assert replay_new.json()["result"] == {"extra_attempts": 1}
    assert (
        cmd(
            teacher,
            teacher_csrf,
            ids["north"],
            attempt_id,
            "probe-new-key-0002",
            "new_attempt",
        ).status_code
        == 200
    )
    with env.engine.connect() as conn:
        assert (
            one(
                conn,
                "SELECT extra_attempts FROM attempts WHERE id=:a",
                {"a": attempt_id},
            )
            == 2
        )
    submitted = client.post(
        f"{API}/student/attempts/{attempt_id}/submit",
        headers={**hdrs(csrf), "Idempotency-Key": "probe-submit-first-0001"},
        json={},
    )
    assert submitted.status_code == 200, submitted.text
    second = client.post(f"{API}/student/attempts", headers=hdrs(csrf))
    assert second.status_code == 200, second.text
    assert second.json()["attempt_id"] != attempt_id
    second_id = second.json()["attempt_id"]
    assert (
        client.post(
            f"{API}/student/attempts/{second_id}/submit",
            headers={**hdrs(csrf), "Idempotency-Key": "probe-submit-second-0001"},
            json={},
        ).status_code
        == 200
    )
    # used=2, extras=2 -> one more is allowed and then the limit closes
    third = client.post(f"{API}/student/attempts", headers=hdrs(csrf))
    assert third.status_code == 200 and third.json()["attempt_id"] not in {
        attempt_id,
        second_id,
    }
    target = third.json()["attempt_id"]
    matrix = {
        "teacher": 200,
        "teacher2": 404,
        "admin": 200,
        "supervisor": 200,
        "director": 403,
        "committee": 403,
        "south_admin": 404,
    }
    for n, (key, expected) in enumerate(matrix.items()):
        member, token = staff(env, key)
        tenant = ids["south"] if key.startswith("south") else ids["north"]
        # use a benign message to avoid state coupling
        response = cmd(
            member,
            token,
            tenant,
            target,
            f"probe-perm-key-{n:04d}",
            "message",
            payload={"body": "permission probe"},
        )
        assert response.status_code == expected, (
            key,
            response.status_code,
            response.text,
        )
    # cross-tenant attempt id under own tenant path is 404
    south, south_csrf = staff(env, "south_admin")
    assert (
        cmd(
            south,
            south_csrf,
            ids["south"],
            target,
            "probe-cross-key-0001",
            "message",
            payload={"body": "x"},
        ).status_code
        == 404
    )
    with env.engine.connect() as conn:
        missing = one(
            conn,
            """
            SELECT count(*) FROM attempt_commands AS c
            WHERE c.attempt_id = :a AND NOT EXISTS (
                SELECT 1 FROM audit_events AS a
                WHERE a.target_id = c.attempt_id
                  AND a.action = 'attempt.' || c.kind
                  AND a.metadata->>'command_id' = c.id::text
            )
        """,
            {"a": target},
        )
        applied = one(
            conn,
            "SELECT count(*) FROM attempt_commands WHERE attempt_id=:a",
            {"a": target},
        )
    assert applied > 0 and missing == 0, (applied, missing)


def test_replace_item_probes(env):
    ids = env.ids  # noqa: F841
    client, csrf, attempt = student(env)
    attempt_id = attempt["attempt_id"]
    teacher, teacher_csrf = staff(env, "teacher")
    item0, item1 = attempt["items"][0], attempt["items"][1]  # noqa: F841
    alt_item0, alt_item1 = attempt["items"][1], attempt["items"][0]  # noqa: F841

    def replace(item, version, key):
        return cmd(
            teacher,
            teacher_csrf,
            ids["north"],
            attempt_id,
            key,
            "replace_item",
            payload={"item_id": str(item), "question_version_id": str(version)},
        )

    # different type
    assert (
        replace(
            item0["item_id"], ids["q_single_v"], "probe-replace-key-0001"
        ).status_code
        == 422
    )
    # unknown item / wrong attempt item / other-tenant version
    assert (
        replace(str(uuid4()), ids["q_tf_spare_v"], "probe-replace-key-0002").status_code
        == 404
    )
    assert (
        replace(item0["item_id"], str(uuid4()), "probe-replace-key-0003").status_code
        == 404
    )
    # same type replacement before answering
    ok = replace(item0["item_id"], ids["q_tf_spare_v"], "probe-replace-key-0004")
    assert ok.status_code == 200, ok.text
    view = client.get(f"{API}/student/attempts/{attempt_id}").json()
    current = next(i for i in view["items"] if i["item_id"] == item0["item_id"])
    assert current["position"] == item0["position"]
    assert current["stem"] == "Synthetic q_tf_spare"
    assert current["max_points"] == "2.50"
    # answering then replacing fails
    assert (
        client.put(
            f"{API}/student/attempts/{attempt_id}/answers/{item0['item_id']}",
            json={"response": {"value": False}},
            headers=hdrs(csrf),
        ).status_code
        == 200
    )
    assert (
        replace(
            item0["item_id"], ids["q_tf_spare_v"], "probe-replace-key-0005"
        ).status_code
        == 409
    )
    with env.engine.connect() as conn:
        assert (
            one(
                conn,
                "SELECT count(*) FROM attempt_commands WHERE attempt_id=:a AND kind='replace_item' AND status='applied'",
                {"a": attempt_id},
            )
            == 1
        )
        assert (
            one(
                conn,
                "SELECT count(*) FROM audit_events WHERE target_id=:a AND action='attempt.replace_item'",
                {"a": attempt_id},
            )
            == 1
        )


def test_incident_resolution_and_permissions(env):
    ids = env.ids  # noqa: F841
    client, csrf, attempt = student(env)
    attempt_id = attempt["attempt_id"]
    post_events(client, csrf, attempt_id, [event("visibility_hidden")])
    teacher, teacher_csrf = staff(env, "teacher")
    timeline = teacher.get(
        f"{API}/tenants/{ids['north']}/attempts/{attempt_id}/timeline"
    )
    assert timeline.status_code == 200, timeline.text
    incident = timeline.json()["incidents"][0]["id"]

    def resolve(c, t, i, key="x"):
        return c.post(
            f"{API}/tenants/{ids['north']}/incidents/{i}/resolve",
            json={"note": key},
            headers=hdrs(t),
        )

    assert resolve(teacher, teacher_csrf, incident, "  ").status_code == 422
    with env.engine.connect() as conn:
        assert (
            one(
                conn,
                "SELECT count(*) FROM audit_events WHERE action='incident.resolve'",
            )
            == 0
        )
    first = resolve(teacher, teacher_csrf, incident, "Reviewed synthetic signal")
    assert first.status_code == 200, first.text
    assert (
        first.json()["state"] == "resolved"
        and first.json()["resolution_note"] == "Reviewed synthetic signal"
    )
    assert first.json()["resolved_by"] == str(ids["teacher"])
    assert resolve(teacher, teacher_csrf, incident, "again").status_code == 409
    with env.engine.connect() as conn:
        assert (
            one(
                conn,
                "SELECT count(*) FROM audit_events WHERE action='incident.resolve'",
            )
            == 1
        )
    # permissions
    for key, expected in (
        ("teacher2", 404),
        ("director", 403),
        ("committee", 403),
        ("south_admin", 404),
    ):
        member, token = staff(env, key)
        tenant = ids["south"] if key == "south_admin" else ids["north"]
        response = member.post(
            f"{API}/tenants/{tenant}/incidents/{incident}/resolve",
            json={"note": "x"},
            headers=hdrs(token),
        )
        assert response.status_code == expected, (
            key,
            response.status_code,
            response.text,
        )


def test_live_snapshot_timeline_redaction_and_thresholds(env):
    ids = env.ids  # noqa: F841
    client, csrf, attempt = student(env)
    attempt_id = attempt["attempt_id"]
    other, other_csrf, other_attempt = student(env, NIE_TWO)
    teacher, teacher_csrf = staff(env, "teacher")
    item0 = attempt["items"][0]["item_id"]
    assert (
        client.put(
            f"{API}/student/attempts/{attempt_id}/answers/{item0}",
            json={"response": {"value": True}},
            headers=hdrs(csrf),
        ).status_code
        == 200
    )
    post_events(client, csrf, attempt_id, [event("camera_unavailable")])
    cmd(
        teacher,
        teacher_csrf,
        ids["north"],
        attempt_id,
        "probe-live-msg-0001",
        "message",
        payload={"body": "Probe message"},
    )
    with env.engine.begin() as conn:
        conn.execute(
            text(
                "UPDATE attempts SET last_seen_at = now() - interval '95 seconds' WHERE id=:a"
            ),
            {"a": attempt_id},
        )
    live = teacher.get(
        f"{API}/tenants/{ids['north']}/assignments/{ids['assignment']}/live"
    )
    assert live.status_code == 200, live.text
    body = live.json()
    assert set(body) == {"assignment", "generated_at", "attempts"}
    row = next(r for r in body["attempts"] if r["attempt_id"] == attempt_id)
    assert set(row) == {
        "attempt_id",
        "status",
        "student",
        "connection",
        "last_seen_at",
        "paused",
        "paused_at",
        "deadline_at",
        "answered",
        "total",
        "open_incidents",
        "unread_messages",
    }
    assert row["connection"] == "stale"
    assert set(row["student"]) == {"external_id", "first_name", "last_name"}
    assert row["answered"] == 1 and row["total"] == 2
    assert row["unread_messages"] == 1
    assert row["open_incidents"][0]["kind"] == "camera_issue"
    text_live = live.text.lower()
    for forbidden in ("nie", "pin", "answer_key", "correct", "score"):
        assert forbidden not in text_live
    with env.engine.begin() as conn:
        conn.execute(
            text(
                "UPDATE attempts SET last_seen_at = now() - interval '301 seconds' WHERE id=:a"
            ),
            {"a": attempt_id},
        )
    assert (
        next(
            r
            for r in teacher.get(
                f"{API}/tenants/{ids['north']}/assignments/{ids['assignment']}/live"
            ).json()["attempts"]
            if r["attempt_id"] == attempt_id
        )["connection"]
        == "offline"
    )
    with env.engine.begin() as conn:
        conn.execute(
            text(
                "UPDATE attempts SET last_seen_at = now() - interval '10 seconds' WHERE id=:a"
            ),
            {"a": attempt_id},
        )
    assert (
        next(
            r
            for r in teacher.get(
                f"{API}/tenants/{ids['north']}/assignments/{ids['assignment']}/live"
            ).json()["attempts"]
            if r["attempt_id"] == attempt_id
        )["connection"]
        == "connected"
    )

    timeline = teacher.get(
        f"{API}/tenants/{ids['north']}/attempts/{attempt_id}/timeline"
    )
    assert timeline.status_code == 200, timeline.text
    t = timeline.json()
    assert set(t) == {"attempt", "events", "incidents", "messages", "commands"}
    unanswered = t["attempt"]["unanswered_items"]
    assert [i["item_id"] for i in unanswered] == [attempt["items"][1]["item_id"]]
    assert set(unanswered[0]) == {
        "item_id",
        "position",
        "type",
        "stem",
        "question_version_id",
        "replacement_candidates",
    }
    current_version = unanswered[0]["question_version_id"]
    assert isinstance(current_version, str) and len(current_version) == 36
    candidates = unanswered[0]["replacement_candidates"]
    assert isinstance(candidates, list) and len(candidates) <= 20
    for candidate in candidates:
        assert set(candidate) == {
            "question_version_id",
            "question_id",
            "version",
            "stem",
            "type",
            "points",
        }
        assert candidate["type"] == unanswered[0]["type"]
        assert candidate["question_version_id"] != current_version
    assert "answer_key" not in timeline.text and "correct" not in timeline.text.lower()
    assert t["commands"][0]["motive"] == "Synthetic motive"
    assert t["commands"][0]["actor_user_id"] == str(ids["teacher"])
    assert t["messages"][0]["body"] == "Probe message"
    assert len(t["events"]) == 1 and set(t["events"][0]) == {
        "type",
        "occurred_at",
        "received_at",
        "payload",
    }
    text_timeline = timeline.text.lower()
    for forbidden in ("nie", "pin", "answer_key", "correct", "score"):
        assert forbidden not in text_timeline
    # read permissions
    for key, expected in (
        ("teacher", 200),
        ("teacher2", 404),
        ("admin", 200),
        ("director", 200),
        ("supervisor", 200),
        ("committee", 403),
        ("south_admin", 404),
    ):
        member, token = staff(env, key)
        tenant = ids["south"] if key == "south_admin" else ids["north"]
        response = member.get(
            f"{API}/tenants/{tenant}/assignments/{ids['assignment']}/live"
        )
        assert response.status_code == expected, (
            key,
            response.status_code,
            response.text,
        )
        tl = member.get(f"{API}/tenants/{tenant}/attempts/{attempt_id}/timeline")
        assert tl.status_code == expected, (key, tl.status_code, tl.text)


def test_websocket_codes_frames_revocation(env):
    from starlette.websockets import WebSocketDisconnect

    ids = env.ids  # noqa: F841
    client, csrf, attempt = student(env)
    attempt_id = attempt["attempt_id"]
    teacher, teacher_csrf = staff(env, "teacher")
    admin, admin_csrf = staff(env, "admin")
    teacher2, _ = staff(env, "teacher2")
    path = f"/ws/v1/assignments/{ids['assignment']}"

    anon = TestClient(env.app, base_url=ORIGIN)
    expect_close(anon, path, 4401)

    expect_close(teacher, f"/ws/v1/assignments/{uuid4()}", 4404)
    expect_close(teacher2, path, 4403)

    with teacher.websocket_connect(path, headers=ws_headers(teacher)) as socket:
        snapshot = socket.receive_json()
        assert snapshot["type"] == "snapshot"
        assert set(snapshot) == {
            "event_id",
            "type",
            "sequence",
            "occurred_at",
            "payload",
        }
        sequence = snapshot["sequence"]
        assert "nie" not in str(snapshot).lower()
        post_events(client, csrf, attempt_id, [event("visibility_hidden")])
        opened = socket.receive_json()
        assert opened["type"] == "incident_open" and opened["sequence"] == sequence + 1
        assert opened["payload"]["attempt"]["student"] == {
            "external_id": NIE_ONE,
            "first_name": "Ana",
            "last_name": "Lopez",
        }
        sent = cmd(
            teacher,
            teacher_csrf,
            ids["north"],
            attempt_id,
            "probe-ws-msg-0001",
            "message",
            payload={"body": "Live probe"},
        )
        assert sent.status_code == 200
        message = socket.receive_json()
        assert (
            message["type"] == "message"
            and message["sequence"] == opened["sequence"] + 1
        )
        assert message["payload"]["message"]["body"] == "Live probe"
        # one frame per mutation: a third mutation advances by exactly one
        saved = client.put(
            f"{API}/student/attempts/{attempt_id}/answers/{attempt['items'][0]['item_id']}",
            json={"response": {"value": True}},
            headers=hdrs(csrf),
        )
        assert saved.status_code == 200
        updated = socket.receive_json()
        assert (
            updated["type"] == "attempt_updated"
            and updated["sequence"] == message["sequence"] + 1
        )

        # logout revokes before the next emission
        assert (
            teacher.post(f"{API}/auth/logout", headers=hdrs(teacher_csrf)).status_code
            == 204
        )
        assert (
            cmd(
                admin,
                admin_csrf,
                ids["north"],
                attempt_id,
                "probe-ws-admin-0001",
                "message",
                payload={"body": "after logout"},
            ).status_code
            == 200
        )
        with pytest.raises(WebSocketDisconnect) as closed:
            socket.receive_json()
        assert closed.value.code == 4408

    # membership removal closes the next emission
    supervisor, supervisor_csrf = staff(env, "supervisor")
    with supervisor.websocket_connect(path, headers=ws_headers(supervisor)) as socket:
        assert socket.receive_json()["type"] == "snapshot"
        with env.engine.begin() as conn:
            conn.execute(
                text("DELETE FROM memberships WHERE user_id=:u AND tenant_id=:t"),
                {"u": ids["supervisor"], "t": ids["north"]},
            )
        assert (
            cmd(
                admin,
                admin_csrf,
                ids["north"],
                attempt_id,
                "probe-ws-admin-0002",
                "message",
                payload={"body": "after removal"},
            ).status_code
            == 200
        )
        with pytest.raises(WebSocketDisconnect) as closed:
            socket.receive_json()
        assert closed.value.code == 4408

    # reconnect resync: new snapshot sequence is newer and carries current state
    fresh, fresh_csrf = staff(env, "teacher")
    with fresh.websocket_connect(path, headers=ws_headers(fresh)) as socket:
        resync = socket.receive_json()
        assert resync["type"] == "snapshot"
        assert resync["sequence"] > updated["sequence"]
        row = next(
            r for r in resync["payload"]["attempts"] if r["attempt_id"] == attempt_id
        )
        assert row["answered"] == 1


def test_migration_every_named_constraint(env):
    ids = env.ids  # noqa: F841
    attempt = one_with_attempt(env)
    with env.engine.connect() as conn:
        checks = {
            r[0]
            for r in conn.execute(
                text("SELECT conname FROM pg_constraint WHERE contype='c'")
            )
        }
        uniques = {
            r[0]
            for r in conn.execute(
                text("SELECT conname FROM pg_constraint WHERE contype='u'")
            )
        }
        fks = {
            r[0]
            for r in conn.execute(
                text("SELECT conname FROM pg_constraint WHERE contype='f'")
            )
        }
        pks = {
            r[0]
            for r in conn.execute(
                text("SELECT conname FROM pg_constraint WHERE contype='p'")
            )
        }
        indexes = {
            r[0]
            for r in conn.execute(
                text(
                    "SELECT indexname FROM pg_indexes WHERE schemaname=current_schema()"
                )
            )
        }
    expected_checks = {
        "ck_attempts_paused_seconds",
        "ck_attempts_extra_attempts",
        "ck_attempts_last_sequence",
        "ck_attempt_events_type",
        "ck_attempt_events_payload",
        "ck_incidents_kind",
        "ck_incidents_severity",
        "ck_incidents_state",
        "ck_incidents_occurrences",
        "ck_incidents_window",
        "ck_incidents_resolution_note",
        "ck_incidents_resolved_at",
        "ck_incidents_resolved_by",
        "ck_incidents_resolution_note_state",
        "ck_attempt_messages_body",
        "ck_attempt_commands_kind",
        "ck_attempt_commands_motive",
        "ck_attempt_commands_payload",
        "ck_attempt_commands_result",
        "ck_attempt_commands_status",
        "ck_attempt_commands_key_length",
        "ck_attempt_commands_request_hash",
        "ck_assignment_sequences_last_sequence",
    }
    assert expected_checks <= checks, expected_checks - checks
    assert {
        "uq_attempt_events_tenant_attempt_event",
        "uq_attempt_commands_tenant_key",
    } <= uniques
    assert "pk_assignment_sequences" in pks
    assert {
        "fk_attempt_events_tenant",
        "fk_attempt_events_attempt_in_tenant",
        "fk_incidents_tenant",
        "fk_incidents_attempt_in_tenant",
        "fk_incidents_resolved_by",
        "fk_attempt_messages_tenant",
        "fk_attempt_messages_attempt_in_tenant",
        "fk_attempt_messages_author",
        "fk_attempt_commands_tenant",
        "fk_attempt_commands_attempt_in_tenant",
        "fk_attempt_commands_actor",
        "fk_assignment_sequences_tenant",
        "fk_assignment_sequences_assignment_in_tenant",
    } <= fks
    assert {
        "uq_incidents_open",
        "ix_attempt_events_tenant_attempt_received",
        "ix_incidents_tenant_attempt_state",
        "ix_attempt_messages_tenant_attempt_created",
        "ix_attempt_commands_tenant_attempt_created",
    } <= indexes
    good_event = {"t": ids["north"], "a": attempt, "e": uuid4(), "u": ids["teacher"]}
    bad_rows = [
        (
            "INSERT INTO attempt_events (id, tenant_id, attempt_id, event_uuid, type, occurred_at) VALUES (gen_random_uuid(), :t, :a, :e, ' ', now())",
            good_event,
        ),
        (
            "INSERT INTO attempt_events (id, tenant_id, attempt_id, event_uuid, type, occurred_at, payload) VALUES (gen_random_uuid(), :t, :a, :e, 'network_lost', now(), '[]'::jsonb)",
            good_event,
        ),
        (
            "INSERT INTO incidents (id, tenant_id, attempt_id, kind, severity, first_occurred_at, last_occurred_at) VALUES (gen_random_uuid(), :t, :a, ' ', 'notice', now(), now())",
            good_event,
        ),
        (
            "INSERT INTO incidents (id, tenant_id, attempt_id, kind, severity, first_occurred_at, last_occurred_at) VALUES (gen_random_uuid(), :t, :a, 'focus_lost', 'critical', now(), now())",
            good_event,
        ),
        (
            "INSERT INTO incidents (id, tenant_id, attempt_id, kind, severity, first_occurred_at, last_occurred_at) VALUES (gen_random_uuid(), :t, :a, 'focus_lost', 'notice', now(), now())",
            good_event,
        ),  # duplicate open must fail
        (
            "INSERT INTO incidents (id, tenant_id, attempt_id, kind, severity, first_occurred_at, last_occurred_at, state) VALUES (gen_random_uuid(), :t, :a, 'camera_issue', 'notice', now(), now(), 'closed')",
            good_event,
        ),
        (
            "INSERT INTO incidents (id, tenant_id, attempt_id, kind, severity, first_occurred_at, last_occurred_at, state) VALUES (gen_random_uuid(), :t, :a, 'camera_issue', 'notice', now(), now(), 'resolved')",
            good_event,
        ),
        (
            "INSERT INTO incidents (id, tenant_id, attempt_id, kind, severity, first_occurred_at, last_occurred_at, state, resolved_by, resolved_at, resolution_note) VALUES (gen_random_uuid(), :t, :a, 'camera_issue', 'notice', now(), now(), 'open', :u, now(), 'x')",
            good_event,
        ),
        (
            "INSERT INTO incidents (id, tenant_id, attempt_id, kind, severity, first_occurred_at, last_occurred_at, state, resolved_by, resolved_at, resolution_note) VALUES (gen_random_uuid(), :t, :a, 'camera_issue', 'notice', now(), now(), 'resolved', :u, now(), ' ') ",
            good_event,
        ),
        (
            "INSERT INTO attempt_messages (id, tenant_id, attempt_id, author_user_id, body) VALUES (gen_random_uuid(), :t, :a, :u, '')",
            good_event,
        ),
        (
            "INSERT INTO attempt_commands (id, tenant_id, attempt_id, kind, motive, actor_user_id, idempotency_key, request_hash, status) VALUES (gen_random_uuid(), :t, :a, ' ', 'x', :u, 'badkind-key-01', repeat('a',64), 'applied')",
            good_event,
        ),
        (
            "INSERT INTO attempt_commands (id, tenant_id, attempt_id, kind, motive, actor_user_id, idempotency_key, request_hash) VALUES (gen_random_uuid(), :t, :a, 'pause', ' ', :u, 'badmotive-key-1', repeat('a',64))",
            good_event,
        ),
        (
            "INSERT INTO attempt_commands (id, tenant_id, attempt_id, kind, motive, actor_user_id, idempotency_key, request_hash, payload) VALUES (gen_random_uuid(), :t, :a, 'pause', 'x', :u, 'badpayload-key-1', repeat('a',64), '[]'::jsonb)",
            good_event,
        ),
        (
            "INSERT INTO attempt_commands (id, tenant_id, attempt_id, kind, motive, actor_user_id, idempotency_key, request_hash, result) VALUES (gen_random_uuid(), :t, :a, 'pause', 'x', :u, 'badresult-key-01', repeat('a',64), '[]'::jsonb)",
            good_event,
        ),
        (
            "INSERT INTO attempt_commands (id, tenant_id, attempt_id, kind, motive, actor_user_id, idempotency_key, request_hash, status) VALUES (gen_random_uuid(), :t, :a, 'pause', 'x', :u, 'badstatus-key-01', repeat('a',64), 'rejected')",
            good_event,
        ),
        (
            "INSERT INTO attempt_commands (id, tenant_id, attempt_id, kind, motive, actor_user_id, idempotency_key, request_hash) VALUES (gen_random_uuid(), :t, :a, 'pause', 'x', :u, 'short', repeat('a',64))",
            good_event,
        ),
        (
            "INSERT INTO attempt_commands (id, tenant_id, attempt_id, kind, motive, actor_user_id, idempotency_key, request_hash) VALUES (gen_random_uuid(), :t, :a, 'pause', 'x', :u, 'badhash-key-01', 'zz')",
            good_event,
        ),
        (
            "INSERT INTO assignment_sequences (tenant_id, assignment_id, last_sequence) VALUES (:t, :a, -1)",
            good_event,
        ),
        ("UPDATE attempts SET paused_seconds=-1 WHERE id=:a", {"a": attempt}),
        ("UPDATE attempts SET extra_attempts=-1 WHERE id=:a", {"a": attempt}),
        ("UPDATE attempts SET last_sequence=-1 WHERE id=:a", {"a": attempt}),
        (
            "INSERT INTO attempt_events (id, tenant_id, attempt_id, event_uuid, type, occurred_at) VALUES (gen_random_uuid(), :t, :s, :e, 'network_lost', now())",
            {"t": ids["south"], "s": attempt, "e": uuid4()},
        ),
        (
            "INSERT INTO incidents (id, tenant_id, attempt_id, kind, severity, first_occurred_at, last_occurred_at, resolved_by) VALUES (gen_random_uuid(), :t, :a, 'preflight_issue', 'notice', now(), now(), :s)",
            {"t": ids["north"], "a": attempt, "s": ids["south_teacher"]},
        ),
    ]
    with env.engine.begin() as conn:
        conn.execute(
            text(
                "INSERT INTO incidents (id, tenant_id, attempt_id, kind, severity, first_occurred_at, last_occurred_at) VALUES (gen_random_uuid(), :t, :a, 'focus_lost', 'notice', now(), now())"
            ),
            {"t": ids["north"], "a": attempt},
        )
    for sql, params in bad_rows:
        with pytest.raises(IntegrityError), env.engine.begin() as conn:
            conn.execute(text(sql), params)
    # the valid open incident from the list above was rolled back; add and check the partial index allows resolved history
    with env.engine.begin() as conn:
        conn.execute(
            text(
                "INSERT INTO incidents (id, tenant_id, attempt_id, kind, severity, first_occurred_at, last_occurred_at) VALUES (gen_random_uuid(), :t, :a, 'connection_lost', 'alert', now(), now())"
            ),
            {"t": ids["north"], "a": attempt},
        )
        conn.execute(
            text(
                "UPDATE incidents SET state='resolved', resolved_by=:u, resolved_at=now(), resolution_note='ok' WHERE attempt_id=:a"
            ),
            {"u": ids["teacher"], "a": attempt},
        )
        conn.execute(
            text(
                "INSERT INTO incidents (id, tenant_id, attempt_id, kind, severity, first_occurred_at, last_occurred_at) VALUES (gen_random_uuid(), :t, :a, 'connection_lost', 'alert', now(), now())"
            ),
            {"t": ids["north"], "a": attempt},
        )
        assert (
            one(
                conn,
                "SELECT count(*) FROM incidents WHERE attempt_id=:a",
                {"a": attempt},
            )
            == 3
        )


def test_incident_timestamp_observation(env):
    client, csrf, attempt = student(env)
    attempt_id = attempt["attempt_id"]
    t2 = datetime.now(timezone.utc)
    t1 = t2 - timedelta(minutes=5)
    post_events(
        client,
        csrf,
        attempt_id,
        [event("visible_later", event_id=None)]
        if False
        else [event("visibility_hidden", t2)],
    )
    post_events(client, csrf, attempt_id, [event("visibility_hidden", t1)])
    with env.engine.connect() as conn:
        row = conn.execute(
            text(
                "SELECT occurrences, first_occurred_at, last_occurred_at FROM incidents WHERE attempt_id=:a AND kind='focus_lost'"
            ),
            {"a": attempt_id},
        ).one()
    print(
        "OBSERVED",
        row.occurrences,
        row.first_occurred_at.isoformat(),
        "expected_first",
        t1.isoformat(),
        row.last_occurred_at.isoformat(),
    )


def test_ws_batch_frame_count_observation(env):
    ids = env.ids  # noqa: F841
    client, csrf, attempt = student(env)
    teacher, _ = staff(env, "teacher")
    with teacher.websocket_connect(
        f"/ws/v1/assignments/{ids['assignment']}", headers=ws_headers(teacher)
    ) as socket:
        snapshot = socket.receive_json()
        response = post_events(
            client,
            csrf,
            attempt["attempt_id"],
            [event("visibility_hidden"), event("camera_unavailable")],
        )
        assert response.status_code == 200
        frames = [socket.receive_json(), socket.receive_json()]
        print(
            "OBSERVED_BATCH_FRAMES",
            snapshot["sequence"],
            [(f["type"], f["sequence"]) for f in frames],
        )


def test_submit_while_paused_state_observation(env):
    ids = env.ids  # noqa: F841
    client, csrf, attempt = student(env)
    attempt_id = attempt["attempt_id"]
    teacher, teacher_csrf = staff(env, "teacher")
    assert (
        make_paused(env, client, csrf, attempt_id, teacher, teacher_csrf).status_code
        == 200
    )
    submitted = client.post(
        f"{API}/student/attempts/{attempt_id}/submit",
        headers={**hdrs(csrf), "Idempotency-Key": "probe-submit-paused-obs-0001"},
        json={},
    )
    assert submitted.status_code == 200
    state = client.get(f"{API}/student/attempts/{attempt_id}/support").json()
    resume = cmd(
        teacher,
        teacher_csrf,
        ids["north"],
        attempt_id,
        "probe-resume-after-submit-0001",
        "resume",
    )
    print(
        "OBSERVED_SUBMIT_PAUSED",
        state["status"],
        state["paused"],
        resume.status_code,
        resume.json().get("result"),
    )
