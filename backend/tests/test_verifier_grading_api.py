"""Independent verifier probes for F2 T4 grading API, panel, CSV, audit, T15, T09."""

from concurrent.futures import ThreadPoolExecutor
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
from sqlalchemy.exc import DBAPIError

API = "/api/v1"
ORIGIN = "https://verify.example.test"
PASSWORD = "verifier synthetic credential"
STUDENTS = ["00123", "00124", "00125", "00126", "00127", "00128", "00129", "00130"]


@pytest.fixture
def scenario():
    url = environ.get("TEST_DATABASE_URL")
    if not url:
        pytest.skip("TEST_DATABASE_URL not set")
    from app.auth.domain import hash_password
    from app.main import create_app

    schema = f"vprobe_api_{uuid4().hex}"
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
                    "group",
                    "group2",
                    "group_south",
                )
            }
            ids.update({f"stu{i}": uuid4() for i in range(1, 9)})
            emails = {
                "teacher": "t@example.test",
                "teacher2": "t2@example.test",
                "admin": "a@example.test",
                "director": "d@example.test",
                "supervisor": "s@example.test",
                "south": "south@example.test",
            }
            conn.execute(
                text(
                    "INSERT INTO tenants (id, slug, name) VALUES "
                    "(:north, 'north', 'North'), (:south, 'south', 'South')"
                ),
                ids,
            )
            for key, email in emails.items():
                uid = ids["south_admin"] if key == "south" else ids[key]
                conn.execute(
                    text(
                        "INSERT INTO users (id, email_normalized, password_hash) "
                        "VALUES (:id, :email, :pw)"
                    ),
                    {"id": uid, "email": email, "pw": hash_password(PASSWORD)},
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
                        "VALUES (gen_random_uuid(), :t, :u, :r)"
                    ),
                    {"t": ids[tenant], "u": ids[key], "r": role},
                )
            conn.execute(
                text(
                    "INSERT INTO subjects (id, tenant_id, code, name) VALUES "
                    "(:math, :north, 'MATH', 'Math'), (:math_south, :south, 'MATH', 'Math')"
                ),
                ids,
            )
            conn.execute(
                text(
                    "INSERT INTO groups (id, tenant_id, subject_id, owner_user_id, "
                    "school_year, grade, section) VALUES "
                    "(:group, :north, :math, :teacher, 2026, '7', 'A'), "
                    "(:group2, :north, :math, :teacher2, 2026, '8', 'B'), "
                    "(:group_south, :south, :math_south, :south_admin, 2026, '7', 'A')"
                ),
                ids,
            )
            for i, nie in enumerate(STUDENTS, start=1):
                conn.execute(
                    text(
                        "INSERT INTO students (id, tenant_id, external_id, first_name, last_name) "
                        "VALUES (:id, :t, :nie, :first, :last)"
                    ),
                    {
                        "id": ids[f"stu{i}"],
                        "t": ids["north"],
                        "nie": nie,
                        "first": f"S{i}",
                        "last": f"Apellido{i}",
                    },
                )
                conn.execute(
                    text(
                        "INSERT INTO enrollments (id, tenant_id, group_id, student_id) "
                        "VALUES (gen_random_uuid(), :t, :g, :s)"
                    ),
                    {"t": ids["north"], "g": ids["group"], "s": ids[f"stu{i}"]},
                )
        app = create_app(auth_engine=engine, auth_origin=ORIGIN)
        yield app, ids, emails
    finally:
        engine.dispose()
        with admin_engine.begin() as conn:
            conn.exec_driver_sql(f"DROP SCHEMA {schema} CASCADE")
        admin_engine.dispose()


def login(client, email, tenant):
    r = client.post(
        f"{API}/auth/login",
        json={"email": email, "password": PASSWORD, "tenant_id": str(tenant)},
        headers={"Origin": ORIGIN},
    )
    assert r.status_code == 200, r.text
    return r.json()["csrf_token"]


def wh(csrf, **extra):
    return {"Origin": ORIGIN, "X-CSRF-Token": csrf, **extra}


def make_question(client, csrf, ids, qtype, stem, body, key, points="2.00"):
    r = client.post(
        f"{API}/tenants/{ids['north']}/questions",
        json={
            "subject_id": str(ids["math"]),
            "type": qtype,
            "stem": stem,
            "points": points,
            "bloom": "apply",
            "difficulty": 3,
            "tags": ["probe"],
            "body": body,
            "answer_key": key,
        },
        headers=wh(csrf),
    )
    assert r.status_code == 201, r.text
    return r.json()["version_id"]


def make_assignment(client, csrf, ids, items, *, group="group", attempts=2):
    tenant = ids["north"]
    now = datetime.now(timezone.utc)
    a = client.post(
        f"{API}/tenants/{tenant}/assessments",
        json={"subject_id": str(ids["math"]), "name": "Probe exam"},
        headers=wh(csrf),
    )
    assert a.status_code == 201, a.text
    aid = a.json()["id"]
    v = client.post(
        f"{API}/tenants/{tenant}/assessments/{aid}/versions",
        json={
            "items": [
                {"question_version_id": qv, "position": pos, "max_points": mp}
                for pos, (qv, mp) in enumerate(items)
            ]
        },
        headers=wh(csrf),
    )
    assert v.status_code == 201, v.text
    p = client.post(
        f"{API}/tenants/{tenant}/assessments/{aid}/versions/1/publish", headers=wh(csrf)
    )
    assert p.status_code == 200, p.text
    with client.app.state.auth_engine.connect() as conn:
        ev = conn.execute(
            text(
                "SELECT id FROM exam_versions WHERE tenant_id=:t AND assessment_id=:a"
            ),
            {"t": tenant, "a": aid},
        ).scalar_one()
    r = client.post(
        f"{API}/tenants/{tenant}/assignments",
        json={
            "group_id": str(ids[group]),
            "exam_version_id": str(ev),
            "starts_at": (now - timedelta(minutes=5)).isoformat(),
            "ends_at": (now + timedelta(hours=2)).isoformat(),
            "duration_seconds": 3600,
            "max_attempts": attempts,
            "policy": {"order": "fixed", "feedback": "score"},
        },
        headers=wh(csrf),
    )
    assert r.status_code == 201, r.text
    return r.json()


def pins(client, csrf, ids, assignment_id):
    r = client.post(
        f"{API}/tenants/{ids['north']}/assignments/{assignment_id}/pins",
        headers=wh(csrf),
    )
    assert r.status_code == 200, r.text
    return {row["external_id"]: row for row in r.json()}


def begin(client, assignment, nie, pinmap):
    r = client.post(
        f"{API}/student/access",
        json={
            "tenant_slug": "north",
            "assignment_code": assignment["code"],
            "nie": nie,
            "pin": pinmap[nie]["pin"],
        },
    )
    assert r.status_code == 200, r.text
    csrf = r.json()["csrf_token"]
    s = client.post(f"{API}/student/attempts", headers=wh(csrf))
    assert s.status_code == 200, s.text
    return csrf, s.json()


def answer(client, csrf, attempt_id, item_id, response):
    r = client.put(
        f"{API}/student/attempts/{attempt_id}/answers/{item_id}",
        json={"response": response},
        headers=wh(csrf),
    )
    assert r.status_code == 200, r.text


def submit(client, csrf, attempt_id):
    r = client.post(
        f"{API}/student/attempts/{attempt_id}/submit",
        headers=wh(csrf, **{"Idempotency-Key": f"k-{attempt_id}"}),
    )
    assert r.status_code == 200, r.text
    return r.json()


def grade(client, csrf, ids, attempt_id):
    return client.post(
        f"{API}/tenants/{ids['north']}/attempts/{attempt_id}/grade", headers=wh(csrf)
    )


def review(client, ids, attempt_id):
    return client.get(f"{API}/tenants/{ids['north']}/attempts/{attempt_id}/review")


def manual(client, csrf, ids, answer_id, **payload):
    body = {"status": "confirmed", "points": "1.00", "rationale": "Ajuste sintético"}
    body.update(payload)
    return client.post(
        f"{API}/tenants/{ids['north']}/answers/{answer_id}/grade",
        json=body,
        headers=wh(csrf),
    )


def counts(app):
    with app.state.auth_engine.connect() as conn:
        return (
            conn.execute(text("SELECT count(*) FROM grade_revisions")).scalar_one(),
            conn.execute(text("SELECT count(*) FROM audit_events")).scalar_one(),
        )


SPECS = [
    ("true_false", "V-F", {}, {"correct": True}, "2.00"),
    (
        "single_choice",
        "Simple",
        {"options": [{"id": "a", "text": "A"}, {"id": "b", "text": "B"}]},
        {"correct": "a"},
        "2.00",
    ),
    (
        "multiple_choice",
        "Múltiple",
        {
            "options": [
                {"id": "a", "text": "A"},
                {"id": "b", "text": "B"},
                {"id": "c", "text": "C"},
            ]
        },
        {"correct": ["a", "c"]},
        "2.00",
    ),
    (
        "short_answer",
        "Corta",
        {},
        {"accepted": ["Corazón", "heart"], "case_sensitive": False},
        "2.00",
    ),
    ("numeric", "Numérica", {}, {"value": "5", "tolerance": "0.5"}, "2.00"),
    (
        "fill_blank",
        "Color {{b1}} {{b2}} {{b3}}",
        {"blanks": [{"id": "b1"}, {"id": "b2"}, {"id": "b3"}]},
        {
            "blanks": {"b1": ["rojo"], "b2": ["azul"], "b3": ["verde"]},
            "case_sensitive": False,
        },
        "1.00",
    ),
    (
        "matching",
        "Relacionar",
        {
            "left": [{"id": f"l{i}", "text": "L"} for i in range(1, 5)],
            "right": [{"id": f"r{i}", "text": "R"} for i in range(1, 5)],
        },
        {"pairs": {f"l{i}": f"r{i}" for i in range(1, 5)}},
        "2.00",
    ),
    (
        "ordering",
        "Ordenar",
        {"items": [{"id": x, "text": x.upper()} for x in "abcd"]},
        {"order": ["a", "b", "c", "d"]},
        "3.00",
    ),
]
GOOD = [
    {"value": True},
    {"option_id": "a"},
    {"option_ids": ["c", "a"]},
    {"text": "  CORAZO\u0301N "},
    {"value": "5,5"},
    {"blanks": {"b1": "ROJO", "b2": "azul", "b3": "verde"}},
    {"pairs": {f"l{i}": f"r{i}" for i in range(1, 5)}},
    {"order": ["a", "b", "c", "d"]},
]
BAD = [
    {"value": False},
    {"option_id": "b"},
    {"option_ids": ["a"]},
    {"text": "corazon"},
    {"value": 6.0},
    {"blanks": {"b1": "x"}},
    {"pairs": {"l1": "r2"}},
    {"order": ["d", "c", "b", "a"]},
]
PARTIAL = [
    {"value": False},
    {"option_id": "b"},
    {"option_ids": ["a"]},
    {"text": "corazon"},
    {"value": "6"},
    {"blanks": {"b1": "rojo", "b2": "azul", "b3": "x"}},
    {"pairs": {"l1": "r1", "l2": "r2", "l3": "x", "l4": "y"}},
    {"order": ["a", "b", "x", "y"]},
]


def build(client, csrf, ids, *, group="group"):
    versions = [
        make_question(client, csrf, ids, t, s, b, k, mp) for t, s, b, k, mp in SPECS
    ]
    return make_assignment(
        client,
        csrf,
        ids,
        [(v, mp) for v, (_, _, _, _, mp) in zip(versions, SPECS)],
        group=group,
    )


def test_full_matrix_correct_incorrect_partial_unanswered(scenario):
    app, ids, emails = scenario
    with ExitStack() as stack:
        teacher = stack.enter_context(TestClient(app, base_url=ORIGIN))
        csrf = login(teacher, emails["teacher"], ids["north"])
        assignment = build(teacher, csrf, ids)
        pinmap = pins(teacher, csrf, ids, assignment["id"])
        results = {}
        for nie, responses in (
            ("00123", GOOD),
            ("00124", BAD),
            ("00125", PARTIAL),
            ("00126", None),
        ):
            student = stack.enter_context(TestClient(app, base_url=ORIGIN))
            scsrf, started = begin(student, assignment, nie, pinmap)
            if responses:
                for item, response in zip(started["items"], responses):
                    answer(
                        student, scsrf, started["attempt_id"], item["item_id"], response
                    )
            submit(student, scsrf, started["attempt_id"])
            r = grade(teacher, csrf, ids, started["attempt_id"])
            assert r.status_code == 200, r.text
            results[nie] = r.json()
        assert results["00123"] == {
            "attempt_id": results["00123"]["attempt_id"],
            "status": "graded",
            "earned_points": "16.00",
            "max_points": "16.00",
            "score": "10.0",
            "graded_at": results["00123"]["graded_at"],
        }
        assert results["00124"]["earned_points"] == "0.00"
        assert results["00124"]["score"] == "0.0"
        assert results["00125"]["earned_points"] == "3.17"  # 0.67+1.00+1.50
        assert results["00125"]["score"] == "2.0"
        assert results["00126"]["earned_points"] == "0.00"
        assert results["00126"]["status"] == "graded"
        # every per-type revision, and no key leaks in review
        ana_attempt = results["00123"]["attempt_id"]
        rv = review(teacher, ids, ana_attempt)
        assert rv.status_code == 200
        body = rv.json()
        assert [i["latest"]["points"] for i in body["items"]] == [
            "2.00",
            "2.00",
            "2.00",
            "2.00",
            "2.00",
            "1.00",
            "2.00",
            "3.00",
        ]
        assert "answer_key" not in rv.text
        assert "Corazón" not in rv.text
        # repeat grading is a 409 with no new rows
        before = counts(app)
        again = grade(teacher, csrf, ids, ana_attempt)
        assert again.status_code == 409 and again.json()["code"] == "already_graded"
        assert counts(app) == before


def test_pending_absent_zero_distinct_and_manual_revision_history(scenario):
    app, ids, emails = scenario
    with ExitStack() as stack:
        teacher = stack.enter_context(TestClient(app, base_url=ORIGIN))
        student = stack.enter_context(TestClient(app, base_url=ORIGIN))
        csrf = login(teacher, emails["teacher"], ids["north"])
        assignment = build(teacher, csrf, ids)
        pinmap = pins(teacher, csrf, ids, assignment["id"])
        scsrf, started = begin(student, assignment, "00127", pinmap)
        answer(
            student,
            scsrf,
            started["attempt_id"],
            started["items"][1]["item_id"],
            {"option_id": "a"},
        )
        submit(student, scsrf, started["attempt_id"])
        attempt_id = started["attempt_id"]
        panel_url = (
            f"{API}/tenants/{ids['north']}/assignments/{assignment['id']}/attempts"
        )
        csv_url = f"{API}/tenants/{ids['north']}/groups/{ids['group']}/grades"

        panel = {r["external_id"]: r for r in teacher.get(panel_url).json()}
        assert panel["00127"]["status"] == "submitted"
        assert panel["00128"]["status"] == "absent"

        assert grade(teacher, csrf, ids, attempt_id).status_code == 200
        answer_id = review(teacher, ids, attempt_id).json()["items"][1]["answer_id"]
        pending = manual(
            teacher,
            csrf,
            ids,
            answer_id,
            status="pending",
            points=None,
            rationale="Revisar a mano",
        )
        assert pending.status_code == 200, pending.text
        assert pending.json()["attempt"]["status"] == "under_review"
        assert pending.json()["attempt"]["score"] is None

        panel = {r["external_id"]: r for r in teacher.get(panel_url).json()}
        assert panel["00127"]["status"] == "under_review"
        assert panel["00127"]["earned_points"] is None
        assert panel["00127"]["score"] is None
        assert panel["00128"]["status"] == "absent"
        csv_text = teacher.get(csv_url).text
        rows = {line.split(",")[0]: line for line in csv_text.splitlines()[1:]}
        assert rows["00127"] == "00127,S5,Apellido5,pending,,,"
        assert rows["00128"] == "00128,S6,Apellido6,absent,,,"

        # invalid manual commands are 422 and write nothing
        before = counts(app)
        for payload in (
            {"status": "pending", "points": "1.00"},
            {"status": "confirmed", "points": "2.01"},
            {"status": "confirmed", "points": "-0.01"},
            {"status": "confirmed", "points": "1.00", "rationale": "   "},
            {"status": "bogus", "points": "1.00"},
            {"status": "confirmed", "points": "1.00", "extra": 1},
        ):
            bad = manual(teacher, csrf, ids, answer_id, **payload)
            assert bad.status_code == 422, (payload, bad.text)
        assert counts(app) == before

        confirmed = manual(
            teacher,
            csrf,
            ids,
            answer_id,
            status="confirmed",
            points="0.50",
            rationale="Corrección final",
        )
        assert confirmed.status_code == 200, confirmed.text
        body = confirmed.json()
        assert body["attempt"]["status"] == "graded"
        assert body["attempt"]["earned_points"] == "0.50"
        assert body["attempt"]["score"] == "0.3"
        # old revision intact with actor and rationale
        with app.state.auth_engine.connect() as conn:
            revs = conn.execute(
                text(
                    "SELECT status, points, reviewer_id, rationale FROM grade_revisions "
                    "WHERE answer_id=:a ORDER BY created_at, id"
                ),
                {"a": answer_id},
            ).all()
        assert [(r.status, r.points, r.reviewer_id, r.rationale) for r in revs] == [
            ("confirmed", Decimal("2.00"), None, None),
            ("pending", None, ids["teacher"], "Revisar a mano"),
            ("confirmed", Decimal("0.50"), ids["teacher"], "Corrección final"),
        ]
        panel = {r["external_id"]: r for r in teacher.get(panel_url).json()}
        assert panel["00127"]["status"] == "graded"
        assert panel["00127"]["score"] == "0.3"
        assert "00127,S5,Apellido5,graded,0.50,16.00,0.3" in teacher.get(csv_url).text


def test_append_only_triggers_and_audit_scope(scenario):
    app, ids, emails = scenario
    with ExitStack() as stack:
        teacher = stack.enter_context(TestClient(app, base_url=ORIGIN))
        admin = stack.enter_context(TestClient(app, base_url=ORIGIN))
        director = stack.enter_context(TestClient(app, base_url=ORIGIN))
        supervisor = stack.enter_context(TestClient(app, base_url=ORIGIN))
        south = stack.enter_context(TestClient(app, base_url=ORIGIN))
        csrf = login(teacher, emails["teacher"], ids["north"])
        assignment = build(teacher, csrf, ids)
        pinmap = pins(teacher, csrf, ids, assignment["id"])
        student = stack.enter_context(TestClient(app, base_url=ORIGIN))
        scsrf, started = begin(student, assignment, "00123", pinmap)
        for item, response in zip(started["items"], GOOD):
            answer(student, scsrf, started["attempt_id"], item["item_id"], response)
        submit(student, scsrf, started["attempt_id"])
        assert grade(teacher, csrf, ids, started["attempt_id"]).status_code == 200
        answer_id = review(teacher, ids, started["attempt_id"]).json()["items"][0][
            "answer_id"
        ]
        assert (
            manual(
                teacher,
                csrf,
                ids,
                answer_id,
                status="confirmed",
                points="1.00",
                rationale="Razón sintética",
            ).status_code
            == 200
        )

        with app.state.auth_engine.connect() as conn:
            events = conn.execute(
                text(
                    "SELECT action, target_type, result, actor_user_id, metadata::text "
                    "FROM audit_events ORDER BY created_at, id"
                )
            ).all()
            rev_id = conn.execute(
                text("SELECT id FROM grade_revisions WHERE reviewer_id IS NOT NULL")
            ).scalar_one()
        assert [e.action for e in events] == ["attempt.grade", "answer.grade"]
        assert events[1].actor_user_id == ids["teacher"]
        assert events[1].result == "success"
        lowered = " ".join(e.metadata for e in events).lower()
        for secret in ("answer", "correct", "nie", "00123", "coraz"):
            assert secret not in lowered, secret

        for sql in (
            f"UPDATE grade_revisions SET points = 0 WHERE id = '{rev_id}'",
            f"DELETE FROM grade_revisions WHERE id = '{rev_id}'",
            "DELETE FROM audit_events",
            "UPDATE audit_events SET result = 'x'",
        ):
            with app.state.auth_engine.begin() as conn:
                with pytest.raises(DBAPIError) as err:
                    conn.exec_driver_sql(sql)
            assert "append-only" in str(err.value) or "check_violation" in str(
                err.value
            )

        admin_csrf = login(admin, emails["admin"], ids["north"])
        director_csrf = login(director, emails["director"], ids["north"])
        login(supervisor, emails["supervisor"], ids["north"])
        login(south, emails["south"], ids["south"])
        audit_url = f"{API}/tenants/{ids['north']}/audit"
        assert admin.get(audit_url).status_code == 200
        assert director.get(audit_url).status_code == 200
        assert teacher.get(audit_url).status_code == 403
        assert supervisor.get(audit_url).status_code == 403
        assert south.get(f"{API}/tenants/{ids['north']}/audit").status_code == 404
        listed = admin.get(audit_url).json()
        assert len(listed) == 2
        for event in listed:
            assert set(event) == {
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
        # read-only roles cannot write grades
        target = review(admin, ids, started["attempt_id"])  # admin can read
        assert target.status_code == 200
        target_id = target.json()["items"][0]["answer_id"]
        assert manual(admin, admin_csrf, ids, target_id).status_code == 403
        assert manual(director, director_csrf, ids, target_id).status_code == 403
        assert (
            south.get(
                f"{API}/tenants/{ids['north']}/attempts/{started['attempt_id']}/review"
            ).status_code
            == 404
        )


def test_permissions_csrf_csv_injection_and_panel_states(scenario):
    app, ids, emails = scenario
    with ExitStack() as stack:
        teacher = stack.enter_context(TestClient(app, base_url=ORIGIN))
        teacher2 = stack.enter_context(TestClient(app, base_url=ORIGIN))
        admin = stack.enter_context(TestClient(app, base_url=ORIGIN))
        supervisor = stack.enter_context(TestClient(app, base_url=ORIGIN))
        csrf = login(teacher, emails["teacher"], ids["north"])
        csrf2 = login(teacher2, emails["teacher2"], ids["north"])
        admin_csrf = login(admin, emails["admin"], ids["north"])
        login(supervisor, emails["supervisor"], ids["north"])
        assignment = build(teacher, csrf, ids)
        pinmap = pins(teacher, csrf, ids, assignment["id"])
        # roster import with formula-leading names (program's own path)
        imported = teacher.post(
            f"{API}/tenants/{ids['north']}/groups/{ids['group']}/imports?mode=confirm",
            content=b"nie,first_name,last_name\n00901,=1+1,Formula\n00902,Ana,-Ruiz\n",
            headers={**wh(csrf), "Content-Type": "text/csv"},
        )
        assert imported.status_code == 200, imported.text
        student = stack.enter_context(TestClient(app, base_url=ORIGIN))
        scsrf, started = begin(student, assignment, "00123", pinmap)
        for item, response in zip(started["items"], GOOD):
            answer(student, scsrf, started["attempt_id"], item["item_id"], response)
        submit(student, scsrf, started["attempt_id"])
        attempt_id = started["attempt_id"]
        assert grade(teacher, csrf, ids, attempt_id).status_code == 200

        # non-owner teacher and unrelated roles
        assert grade(teacher2, csrf2, ids, attempt_id).status_code == 404
        assert review(teacher2, ids, attempt_id).status_code == 404
        assert grade(admin, admin_csrf, ids, attempt_id).status_code == 403
        assert (
            supervisor.get(
                f"{API}/tenants/{ids['north']}/assignments/{assignment['id']}/attempts"
            ).status_code
            == 403
        )
        assert (
            teacher2.get(
                f"{API}/tenants/{ids['north']}/assignments/{assignment['id']}/attempts"
            ).status_code
            == 404
        )
        assert (
            teacher2.get(
                f"{API}/tenants/{ids['north']}/groups/{ids['group']}/grades"
            ).status_code
            == 404
        )

        # CSRF / Origin enforcement
        url = f"{API}/tenants/{ids['north']}/attempts/{attempt_id}/grade"
        assert teacher.post(url, headers={"Origin": ORIGIN}).status_code == 403
        assert teacher.post(url, headers={"X-CSRF-Token": csrf}).status_code == 403
        assert teacher.post(
            url, headers={"Origin": "https://evil.test", "X-CSRF-Token": csrf}
        ).status_code in (403, 400)

        # CSV: stable order, distinct pending/absent/graded, formula guards
        csv_url = f"{API}/tenants/{ids['north']}/groups/{ids['group']}/grades"
        resp = admin.get(csv_url)
        assert resp.status_code == 200
        assert resp.headers["content-type"].startswith("text/csv")
        lines = resp.text.splitlines()
        assert lines[0] == "external_id,first,last,status,earned,max,score"
        by_id = {line.split(",")[0]: line for line in lines[1:]}
        assert "'=1+1" in by_id["00901"], by_id["00901"]
        assert "'-Ruiz" in by_id["00902"], by_id["00902"]
        assert "00123,S1,Apellido1,graded,16.00,16.00,10.0" in resp.text
        assert "00128,S6,Apellido6,absent,,," in resp.text
        keys = [line.split(",")[0] for line in lines[1:]]
        with app.state.auth_engine.connect() as conn:
            expected = (
                conn.execute(
                    text(
                        "SELECT s.external_id FROM enrollments e JOIN students s "
                        "ON s.tenant_id = e.tenant_id AND s.id = e.student_id "
                        "WHERE e.tenant_id = :t AND e.group_id = :g "
                        "ORDER BY s.last_name, s.first_name, s.external_id, s.id"
                    ),
                    {"t": ids["north"], "g": ids["group"]},
                )
                .scalars()
                .all()
            )
        assert keys == list(expected)
        # no keys in panel/CSV/review
        for body in (
            resp.text,
            admin.get(
                f"{API}/tenants/{ids['north']}/assignments/{assignment['id']}/attempts"
            ).text,
            review(teacher, ids, attempt_id).text,
        ):
            assert "answer_key" not in body
            assert "Corazón" not in body


def test_concurrent_grade_serializes(scenario):
    app, ids, emails = scenario
    with (
        TestClient(app, base_url=ORIGIN) as teacher,
        TestClient(app, base_url=ORIGIN) as student,
    ):
        csrf = login(teacher, emails["teacher"], ids["north"])
        assignment = build(teacher, csrf, ids)
        pinmap = pins(teacher, csrf, ids, assignment["id"])
        scsrf, started = begin(student, assignment, "00130", pinmap)
        for item, response in zip(started["items"], GOOD):
            answer(student, scsrf, started["attempt_id"], item["item_id"], response)
        submit(student, scsrf, started["attempt_id"])
        attempt_id = started["attempt_id"]

    def call():
        with TestClient(app, base_url=ORIGIN) as client:
            token = login(client, emails["teacher"], ids["north"])
            return grade(client, token, ids, attempt_id).status_code

    with ThreadPoolExecutor(max_workers=2) as pool:
        statuses = sorted(pool.map(lambda _: call(), range(2)))
    assert statuses == [200, 409], statuses
    with app.state.auth_engine.connect() as conn:
        revisions = conn.execute(
            text("SELECT count(*) FROM grade_revisions")
        ).scalar_one()
        events = conn.execute(text("SELECT count(*) FROM audit_events")).scalar_one()
        state = conn.execute(
            text("SELECT status, score FROM attempts WHERE id=:a"), {"a": attempt_id}
        ).one()
    assert revisions == 8
    assert events == 1
    assert tuple(state) == ("graded", Decimal("10.0"))


def test_active_attempt_grade_is_409_without_writes(scenario):
    app, ids, emails = scenario
    with (
        TestClient(app, base_url=ORIGIN) as teacher,
        TestClient(app, base_url=ORIGIN) as student,
    ):
        csrf = login(teacher, emails["teacher"], ids["north"])
        assignment = build(teacher, csrf, ids)
        pinmap = pins(teacher, csrf, ids, assignment["id"])
        scsrf, started = begin(student, assignment, "00129", pinmap)
        before = counts(app)
        r = grade(teacher, csrf, ids, started["attempt_id"])
        assert r.status_code == 409 and r.json()["code"] == "attempt_not_submitted"
        assert counts(app) == before
        with app.state.auth_engine.connect() as conn:
            assert (
                conn.execute(
                    text("SELECT status FROM attempts WHERE id=:a"),
                    {"a": started["attempt_id"]},
                ).scalar_one()
                == "active"
            )


def test_numeric_boundaries_case_sensitive_expired_and_active_manual(scenario):
    app, ids, emails = scenario
    with ExitStack() as stack:
        teacher = stack.enter_context(TestClient(app, base_url=ORIGIN))
        csrf = login(teacher, emails["teacher"], ids["north"])
        v1 = make_question(
            teacher,
            csrf,
            ids,
            "numeric",
            "Numérica",
            {},
            {"value": "5", "tolerance": "0.5"},
            "2.00",
        )
        v2 = make_question(
            teacher,
            csrf,
            ids,
            "short_answer",
            "Corta",
            {},
            {"accepted": ["Árbol"], "case_sensitive": True},
            "2.00",
        )
        assignment = make_assignment(teacher, csrf, ids, [(v1, "2.00"), (v2, "2.00")])
        pinmap = pins(teacher, csrf, ids, assignment["id"])

        ana = stack.enter_context(TestClient(app, base_url=ORIGIN))
        scsrf, started = begin(ana, assignment, "00123", pinmap)
        answer(
            ana,
            scsrf,
            started["attempt_id"],
            started["items"][0]["item_id"],
            {"value": "5.5"},
        )
        answer(
            ana,
            scsrf,
            started["attempt_id"],
            started["items"][1]["item_id"],
            {"text": "A\u0301rbol"},
        )
        submit(ana, scsrf, started["attempt_id"])
        graded = grade(teacher, csrf, ids, started["attempt_id"])
        assert graded.status_code == 200, graded.text
        assert graded.json()["earned_points"] == "4.00"
        assert graded.json()["score"] == "10.0"

        beto = stack.enter_context(TestClient(app, base_url=ORIGIN))
        bcsr, bstarted = begin(beto, assignment, "00124", pinmap)
        answer(
            beto,
            bcsr,
            bstarted["attempt_id"],
            bstarted["items"][0]["item_id"],
            {"value": "5.5000001"},
        )
        answer(
            beto,
            bcsr,
            bstarted["attempt_id"],
            bstarted["items"][1]["item_id"],
            {"text": "árbol"},
        )
        submit(beto, bcsr, bstarted["attempt_id"])
        body = grade(teacher, csrf, ids, bstarted["attempt_id"]).json()
        assert body["earned_points"] == "0.00"
        assert body["score"] == "0.0"

        # active attempt: manual grading rejected, then expiry allows grading
        carla = stack.enter_context(TestClient(app, base_url=ORIGIN))
        ccsrf, cstarted = begin(carla, assignment, "00125", pinmap)
        answer(
            carla,
            ccsrf,
            cstarted["attempt_id"],
            cstarted["items"][0]["item_id"],
            {"value": "1e3"},
        )
        with app.state.auth_engine.connect() as conn:
            canswer = conn.execute(
                text(
                    "SELECT id FROM answers WHERE attempt_item_id = "
                    "(SELECT id FROM attempt_items WHERE attempt_id=:a AND position=0)"
                ),
                {"a": cstarted["attempt_id"]},
            ).scalar_one()
        before = counts(app)
        active_manual = manual(
            teacher,
            csrf,
            ids,
            canswer,
            status="pending",
            points=None,
            rationale="Aún activo",
        )
        assert active_manual.status_code == 409
        assert active_manual.json()["code"] == "attempt_not_submitted"
        assert counts(app) == before
        with app.state.auth_engine.begin() as conn:
            conn.execute(
                text("UPDATE attempts SET status='expired' WHERE id=:a"),
                {"a": cstarted["attempt_id"]},
            )
        expired = grade(teacher, csrf, ids, cstarted["attempt_id"])
        assert expired.status_code == 200, expired.text
        assert expired.json()["status"] == "graded"
        assert expired.json()["earned_points"] == "0.00"
