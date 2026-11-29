"""Verifier probes for F6 analytics (S2/S4, ANA-01, T11).

Independent of the writer's tests: builds a hand-checked dataset and compares
the API numbers with formulas computed here from the raw response matrix.
"""

import json
import math
from contextlib import ExitStack
from datetime import datetime, timedelta, timezone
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
N = 24


def build_schema(prefix: str):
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


def seed_identity(conn, student_count: int = N):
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
        text(
            "INSERT INTO tenants (id, slug, name) VALUES (:north, 'north', 'North'), (:south, 'south', 'South')"
        ),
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
                "INSERT INTO users (id, email_normalized, password_hash) VALUES (:id, :email, :password)"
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
                "INSERT INTO memberships (id, tenant_id, user_id, role) VALUES (gen_random_uuid(), :tenant, :user, :role)"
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
            INSERT INTO groups (id, tenant_id, subject_id, owner_user_id, school_year, grade, section) VALUES
                (:group_teacher, :north, :math, :teacher, 2026, '7', 'A'),
                (:group_teacher2, :north, :science, :teacher2, 2026, '8', 'B'),
                (:group_south, :south, :math_south, :south_admin, 2026, '7', 'A')
        """),
        ids,
    )
    for index in range(1, student_count + 1):
        ids[f"student_{index}"] = uuid4()
    ids["student_south"] = uuid4()
    conn.execute(
        text(
            "INSERT INTO students (id, tenant_id, external_id, first_name, last_name) VALUES (:id, :tenant, :external_id, :first, :last)"
        ),
        [
            {
                "id": ids[f"student_{index}"],
                "tenant": ids["north"],
                "external_id": f"{index:05d}",
                "first": f"S{index}",
                "last": f"L{index}",
            }
            for index in range(1, student_count + 1)
        ]
        + [
            {
                "id": ids["student_south"],
                "tenant": ids["south"],
                "external_id": "09999",
                "first": "Sofia",
                "last": "Sur",
            }
        ],
    )
    conn.execute(
        text(
            "INSERT INTO enrollments (id, tenant_id, group_id, student_id) VALUES (gen_random_uuid(), :tenant, :group, :student)"
        ),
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


@pytest.fixture(scope="module")
def world():
    admin_engine, engine, schema = build_schema("verify_f6_math")
    from app.main import create_app

    try:
        config = Config(str(Path(__file__).resolve().parents[1] / "alembic.ini"))
        with engine.begin() as conn:
            config.attributes["connection"] = conn
            command.upgrade(config, "head")
            ids, emails = seed_identity(conn)
        app = create_app(auth_engine=engine, auth_origin=ORIGIN)
        yield app, ids, emails, engine
    finally:
        engine.dispose()
        with admin_engine.begin() as conn:
            conn.exec_driver_sql(f"DROP SCHEMA {schema} CASCADE")
        admin_engine.dispose()


def login(client, email, tenant_id) -> str:
    response = client.post(
        f"{API}/auth/login",
        json={"email": email, "password": PASSWORD, "tenant_id": str(tenant_id)},
        headers={"Origin": ORIGIN},
    )
    assert response.status_code == 200, response.text
    return response.json()["csrf_token"]


def headers(csrf):
    return {"Origin": ORIGIN, "X-CSRF-Token": csrf}


def make_question(
    client,
    csrf,
    ids,
    *,
    kind="single_choice",
    options=("a", "b"),
    key="a",
    max_points=5,
):
    response = client.post(
        f"{API}/tenants/{ids['north']}/questions",
        json={
            "subject_id": str(ids["math"]),
            "type": kind,
            "stem": f"Verifier {uuid4().hex[:6]}",
            "points": f"{max_points}.00",
            "bloom": "apply",
            "difficulty": 3,
            "tags": ["verifier"],
            "body": {"options": [{"id": o, "text": o.upper()} for o in options]},
            "answer_key": {"correct": key},
        },
        headers=headers(csrf),
    )
    assert response.status_code == 201, response.text
    return response.json()["version_id"]


def make_exam(client, csrf, ids, questions, group=None, max_attempts=4):
    tenant = ids["north"]
    now = datetime.now(timezone.utc)
    created = client.post(
        f"{API}/tenants/{tenant}/assessments",
        json={
            "subject_id": str(ids["math"]),
            "name": f"Verifier exam {uuid4().hex[:5]}",
        },
        headers=headers(csrf),
    )
    assert created.status_code == 201, created.text
    assessment_id = created.json()["id"]
    version = client.post(
        f"{API}/tenants/{tenant}/assessments/{assessment_id}/versions",
        json={
            "items": [
                {"question_version_id": qv, "position": pos, "max_points": maximum}
                for pos, (qv, maximum) in enumerate(questions)
            ]
        },
        headers=headers(csrf),
    )
    assert version.status_code == 201, version.text
    published = client.post(
        f"{API}/tenants/{tenant}/assessments/{assessment_id}/versions/1/publish",
        headers=headers(csrf),
    )
    assert published.status_code == 200, published.text
    with client.app.state.auth_engine.connect() as conn:
        exam_version = conn.execute(
            text(
                "SELECT id FROM exam_versions WHERE tenant_id = :t AND assessment_id = :a AND version = 1"
            ),
            {"t": tenant, "a": assessment_id},
        ).scalar_one()
        items = conn.execute(
            text(
                "SELECT id, question_version_id, position, max_points FROM version_items WHERE tenant_id = :t AND exam_version_id = :v ORDER BY position"
            ),
            {"t": tenant, "v": exam_version},
        ).all()
    assignment = client.post(
        f"{API}/tenants/{tenant}/assignments",
        json={
            "group_id": str(group or ids["group_teacher"]),
            "exam_version_id": str(exam_version),
            "starts_at": (now - timedelta(minutes=5)).isoformat(),
            "ends_at": (now + timedelta(hours=2)).isoformat(),
            "duration_seconds": 3600,
            "max_attempts": max_attempts,
            "policy": {"order": "fixed", "feedback": "score"},
        },
        headers=headers(csrf),
    )
    assert assignment.status_code == 201, assignment.text
    return {
        "assignment_id": assignment.json()["id"],
        "exam_version_id": exam_version,
        "items": [{"question_version_id": r[1], "max_points": r[2]} for r in items],
    }


def seed_marked_attempt(
    engine, tenant, assignment_id, student_id, marked, status="graded"
):
    """marked: list of dicts {question_version_id, max_points, points, response}."""
    from decimal import Decimal

    with engine.begin() as conn:
        enrollment_id = conn.execute(
            text(
                "SELECT id FROM enrollments WHERE tenant_id = :t AND student_id = :s LIMIT 1"
            ),
            {"t": tenant, "s": student_id},
        ).scalar_one()
        attempt_no = conn.execute(
            text(
                "SELECT COALESCE(max(attempt_no), 0) + 1 FROM attempts WHERE tenant_id = :t AND assignment_id = :a AND student_id = :s"
            ),
            {"t": tenant, "a": assignment_id, "s": student_id},
        ).scalar_one()
        earned = sum(
            Decimal(str(m["points"])) for m in marked if m.get("points") is not None
        )
        maximum = sum(Decimal(str(m["max_points"])) for m in marked)
        score = None
        if status == "graded":
            score = (Decimal(10) * earned / maximum).quantize(Decimal("0.1"))
        attempt_id = conn.execute(
            text("""
                INSERT INTO attempts (id, tenant_id, assignment_id, enrollment_id, student_id,
                    attempt_no, status, started_at, deadline_at, submitted_at, last_seen_at,
                    earned_points, max_points, score, graded_at)
                VALUES (gen_random_uuid(), :t, :a, :e, :s, :no, :status,
                    now() - interval '30 minutes', now() + interval '30 minutes',
                    CASE WHEN :graded THEN now() END, now(), :earned, :max, :score,
                    CASE WHEN :graded THEN now() END)
                RETURNING id
            """),
            {
                "t": tenant,
                "a": assignment_id,
                "e": enrollment_id,
                "s": student_id,
                "no": attempt_no,
                "status": status,
                "graded": status == "graded",
                "earned": earned if status == "graded" else None,
                "max": maximum if status == "graded" else None,
                "score": score,
            },
        ).scalar_one()
        for position, mark in enumerate(marked):
            item_id = conn.execute(
                text("""
                    INSERT INTO attempt_items (id, tenant_id, attempt_id, question_version_id, position, max_points)
                    VALUES (gen_random_uuid(), :t, :a, :qv, :pos, :max) RETURNING id
                """),
                {
                    "t": tenant,
                    "a": attempt_id,
                    "qv": mark["question_version_id"],
                    "pos": position,
                    "max": Decimal(str(mark["max_points"])),
                },
            ).scalar_one()
            if mark.get("response") is None:
                continue
            answer_id = conn.execute(
                text("""
                    INSERT INTO answers (id, tenant_id, attempt_item_id, response, revision, server_received_at, updated_at)
                    VALUES (gen_random_uuid(), :t, :i, CAST(:r AS jsonb), 1, now(), now()) RETURNING id
                """),
                {"t": tenant, "i": item_id, "r": json.dumps(mark["response"])},
            ).scalar_one()
            if mark.get("points") is not None:
                conn.execute(
                    text("""
                        INSERT INTO grade_revisions (id, tenant_id, answer_id, points, source, status)
                        VALUES (gen_random_uuid(), :t, :a, :p, 'objective', 'confirmed')
                    """),
                    {"t": tenant, "a": answer_id, "p": Decimal(str(mark["points"]))},
                )
    return str(attempt_id)


def analytics(client, tenant, assignment_id, params="policy=last"):
    response = client.get(
        f"{API}/tenants/{tenant}/assignments/{assignment_id}/analytics?{params}"
    )
    assert response.status_code == 200, response.text
    return response.json()


def binary_expectations(rows):
    k = len(rows[0])
    n = len(rows)
    p = [sum(r[j] for r in rows) / n for j in range(k)]
    item_var = [p[j] * (1 - p[j]) for j in range(k)]
    totals = [sum(r) for r in rows]
    mean_total = sum(totals) / n
    total_var = sum((t - mean_total) ** 2 for t in totals) / n
    alpha = (k / (k - 1)) * (1 - sum(item_var) / total_var)
    discrimination = []
    for j in range(k):
        xs = [float(r[j]) for r in rows]
        ys = [float(sum(r[i] for i in range(k) if i != j)) for r in rows]
        mx = sum(xs) / n
        my = sum(ys) / n
        cov = sum((x - mx) * (y - my) for x, y in zip(xs, ys))
        sx = math.sqrt(sum((x - mx) ** 2 for x in xs))
        sy = math.sqrt(sum((y - my) ** 2 for y in ys))
        discrimination.append(cov / (sx * sy))
    return p, alpha, discrimination


def test_hand_computed_rates_discrimination_alpha_and_distractors(world):
    app, ids, emails, engine = world
    tenant = ids["north"]
    # Patterns: (1,1,1)x6 (1,1,0)x6 (1,0,0)x6 (0,0,0)x6 -> p3=.25 is hard.
    rows = [(1, 1, 1)] * 6 + [(1, 1, 0)] * 6 + [(1, 0, 0)] * 6 + [(0, 0, 0)] * 6
    p, alpha, discrimination = binary_expectations(rows)
    assert [round(x, 4) for x in p] == [0.75, 0.5, 0.25]
    assert round(alpha, 4) == 0.75
    assert [round(x, 3) for x in discrimination] == [0.522, 0.707, 0.522]

    with ExitStack() as stack:
        teacher = stack.enter_context(TestClient(app, base_url=ORIGIN))
        csrf = login(teacher, emails["teacher"], tenant)
        question_ids = [make_question(teacher, csrf, ids) for _ in range(3)]
        exam = make_exam(teacher, csrf, ids, [(q, "2.00") for q in question_ids])
        items = exam["items"]
        for index, pattern in enumerate(rows, start=1):
            marked = [
                {
                    "question_version_id": item["question_version_id"],
                    "max_points": "2.00",
                    "points": "2.00" if pattern[pos] else "0.00",
                    "response": {"option_id": "a" if pattern[pos] else "b"},
                }
                for pos, item in enumerate(items)
            ]
            seed_marked_attempt(
                engine, tenant, exam["assignment_id"], ids[f"student_{index}"], marked
            )
        body = analytics(teacher, tenant, exam["assignment_id"])
        assert set(body) == {
            "assignment",
            "policy",
            "n",
            "items",
            "reliability",
            "generated_at",
        }
        assert body["n"] == {"eligible": N, "answered": N, "missing": 0}
        assert body["policy"] == "last"
        item_views = body["items"]
        assert [i["position"] for i in item_views] == [0, 1, 2]
        for pos, view in enumerate(item_views):
            assert view["correct_rate"] == pytest.approx(p[pos], abs=0.01)
            assert view["partial_rate"] == pytest.approx(p[pos], abs=0.01)
            assert view["difficulty"] == pytest.approx(p[pos], abs=0.01)
            assert view["discrimination"] == pytest.approx(
                discrimination[pos], abs=0.01
            )
            assert view["reason"] is None
            assert view["answered"] == N
            assert view["max_points"] == "2.00"
        assert "hard" in item_views[2]["flags"]
        assert "hard" not in item_views[0]["flags"]
        counts = {d["option_id"]: d for d in item_views[0]["distractors"]}
        assert counts["a"]["count"] == 18 and counts["a"]["share"] == pytest.approx(
            0.75
        )
        assert counts["b"]["count"] == 6 and counts["b"]["share"] == pytest.approx(0.25)
        reliability = body["reliability"]
        assert (
            reliability["k"] == 3
            and reliability["n"] == N
            and reliability["reason"] is None
        )
        assert reliability["alpha"] == pytest.approx(alpha, abs=0.01)


def test_zero_variance_and_small_n_hide_numbers(world):
    app, ids, emails, engine = world
    tenant = ids["north"]
    with ExitStack() as stack:
        teacher = stack.enter_context(TestClient(app, base_url=ORIGIN))
        csrf = login(teacher, emails["teacher"], tenant)
        questions = [make_question(teacher, csrf, ids) for _ in range(2)]
        flat = make_exam(teacher, csrf, ids, [(q, "2.00") for q in questions])
        for index in range(1, N + 1):
            seed_marked_attempt(
                engine,
                tenant,
                flat["assignment_id"],
                ids[f"student_{index}"],
                [
                    {
                        "question_version_id": item["question_version_id"],
                        "max_points": "2.00",
                        "points": "2.00",
                        "response": {"option_id": "a"},
                    }
                    for item in flat["items"]
                ],
            )
        body = analytics(teacher, tenant, flat["assignment_id"])
        assert body["n"]["eligible"] == N
        for view in body["items"]:
            assert view["discrimination"] is None
            assert view["reason"] == "no_variance"
            assert view["difficulty"] == 1.0
        assert body["reliability"] == {
            "alpha": None,
            "k": 2,
            "n": N,
            "reason": "no_variance",
        }

        small_questions = [make_question(teacher, csrf, ids) for _ in range(2)]
        small = make_exam(teacher, csrf, ids, [(q, "2.00") for q in small_questions])
        for index in range(1, 10):
            pattern = (1, 1) if index <= 5 else (0, 0)
            seed_marked_attempt(
                engine,
                tenant,
                small["assignment_id"],
                ids[f"student_{index}"],
                [
                    {
                        "question_version_id": item["question_version_id"],
                        "max_points": "2.00",
                        "points": "2.00" if pattern[pos] else "0.00",
                        "response": {"option_id": "a" if pattern[pos] else "b"},
                    }
                    for pos, item in enumerate(small["items"])
                ],
            )
        guarded = analytics(teacher, tenant, small["assignment_id"])
        assert guarded["n"]["eligible"] == 9
        for view in guarded["items"]:
            assert view["discrimination"] is None
            assert view["reason"] == "insufficient_n"
        assert guarded["reliability"] == {
            "alpha": None,
            "k": 2,
            "n": 9,
            "reason": "insufficient_n",
        }


def test_multiple_choice_distractor_shares_exceed_one(world):
    app, ids, emails, engine = world
    tenant = ids["north"]
    with ExitStack() as stack:
        teacher = stack.enter_context(TestClient(app, base_url=ORIGIN))
        csrf = login(teacher, emails["teacher"], tenant)
        qv = make_question(
            teacher,
            csrf,
            ids,
            kind="multiple_choice",
            options=("a", "b", "c"),
            key=["a", "c"],
        )
        exam = make_exam(teacher, csrf, ids, [(qv, "4.00")])
        item = exam["items"][0]
        for index in range(1, 11):
            picks = ["a", "b"] if index <= 5 else ["a", "c"]
            points = "2.00" if index <= 5 else "4.00"
            seed_marked_attempt(
                engine,
                tenant,
                exam["assignment_id"],
                ids[f"student_{index}"],
                [
                    {
                        "question_version_id": item["question_version_id"],
                        "max_points": "4.00",
                        "points": points,
                        "response": {"option_ids": picks},
                    }
                ],
            )
        body = analytics(teacher, tenant, exam["assignment_id"])
        view = body["items"][0]
        assert view["answered"] == 10
        assert view["correct_rate"] == pytest.approx(0.5)  # only full 4.00 counts
        assert view["partial_rate"] == pytest.approx(0.75)  # 30 of 40 points
        assert view["difficulty"] == pytest.approx(0.75)
        shares = {d["option_id"]: d for d in view["distractors"]}
        assert shares["a"]["count"] == 10
        assert shares["b"]["count"] == 5 and shares["c"]["count"] == 5
        assert sum(d["share"] for d in shares.values()) == pytest.approx(2.0, abs=0.01)


def test_official_policy_last_best_selected_and_version_exclusion(world):
    app, ids, emails, engine = world
    tenant = ids["north"]
    with ExitStack() as stack:
        teacher = stack.enter_context(TestClient(app, base_url=ORIGIN))
        csrf = login(teacher, emails["teacher"], tenant)
        group = teacher.post(
            f"{API}/tenants/{tenant}/groups",
            json={
                "subject_id": str(ids["math"]),
                "school_year": 2026,
                "grade": "7",
                "section": "P",
            },
            headers=headers(csrf),
        )
        assert group.status_code == 201, group.text
        group_id = group.json()["id"]
        with engine.begin() as conn:
            for index in range(1, 6):
                conn.execute(
                    text(
                        "INSERT INTO enrollments (id, tenant_id, group_id, student_id) VALUES (gen_random_uuid(), :t, :g, :s)"
                    ),
                    {"t": tenant, "g": group_id, "s": ids[f"student_{index}"]},
                )
        qv = make_question(teacher, csrf, ids)
        exam = make_exam(teacher, csrf, ids, [(qv, "2.00")], group=group_id)
        item = exam["items"][0]
        other_q = make_question(teacher, csrf, ids)
        other_exam = make_exam(teacher, csrf, ids, [(other_q, "2.00")], group=group_id)

        def seed(student, points, no, marker_item=item, status="graded"):
            return seed_marked_attempt(
                engine,
                tenant,
                exam["assignment_id"],
                ids[student],
                [
                    {
                        "question_version_id": marker_item["question_version_id"],
                        "max_points": "2.00",
                        "points": points,
                        "response": {"option_id": "a" if points == "2.00" else "b"},
                    }
                ],
                status=status,
            )

        seed("student_1", "0.00", 1)
        seed("student_1", "2.00", 2)
        seed("student_2", "2.00", 1)
        seed("student_2", "0.00", 2)
        seed("student_3", "1.00", 1)
        seed("student_3", "2.00", 2)
        seed("student_4", "2.00", 1)
        seed("student_4", "1.00", 2)
        pending_id = seed("student_5", "2.00", 1, status="submitted")
        foreign_id = seed("student_1", "2.00", 3, marker_item=other_exam["items"][0])

        last = analytics(teacher, tenant, exam["assignment_id"], "policy=last")
        assert last["n"] == {"eligible": 4, "answered": 4, "missing": 1}
        assert last["items"][0]["correct_rate"] == pytest.approx(0.5)
        assert last["items"][0]["answered"] == 4

        best = analytics(teacher, tenant, exam["assignment_id"], "policy=best")
        assert best["items"][0]["correct_rate"] == pytest.approx(1.0)
        assert best["n"] == {"eligible": 4, "answered": 4, "missing": 1}

        response = teacher.get(
            f"{API}/tenants/{tenant}/assignments/{exam['assignment_id']}/analytics?policy=selected&attempt_id={pending_id}"
        )
        assert (
            response.status_code == 422 and response.json()["code"] == "invalid_attempt"
        )
        response = teacher.get(
            f"{API}/tenants/{tenant}/assignments/{exam['assignment_id']}/analytics?policy=selected&attempt_id={foreign_id}"
        )
        assert (
            response.status_code == 422 and response.json()["code"] == "invalid_attempt"
        )
        response = teacher.get(
            f"{API}/tenants/{tenant}/assignments/{exam['assignment_id']}/analytics?policy=selected&attempt_id={uuid4()}"
        )
        assert (
            response.status_code == 404
            and response.json()["code"] == "attempt_not_found"
        )
        response = teacher.get(
            f"{API}/tenants/{tenant}/assignments/{exam['assignment_id']}/analytics?policy=selected"
        )
        assert (
            response.status_code == 422 and response.json()["code"] == "invalid_policy"
        )
        response = teacher.get(
            f"{API}/tenants/{tenant}/assignments/{exam['assignment_id']}/analytics?policy=last&attempt_id={pending_id}"
        )
        assert (
            response.status_code == 422 and response.json()["code"] == "invalid_policy"
        )
        response = teacher.get(
            f"{API}/tenants/{tenant}/assignments/{exam['assignment_id']}/analytics?policy=median"
        )
        assert response.status_code == 422

        # selected on student_2's first (full) attempt
        with engine.connect() as conn:
            chosen = conn.execute(
                text(
                    "SELECT id FROM attempts WHERE tenant_id = :t AND assignment_id = :a AND student_id = :s AND attempt_no = 1"
                ),
                {"t": tenant, "a": exam["assignment_id"], "s": ids["student_2"]},
            ).scalar_one()
        selected = analytics(
            teacher,
            tenant,
            exam["assignment_id"],
            f"policy=selected&attempt_id={chosen}",
        )
        assert selected["n"] == {"eligible": 1, "answered": 1, "missing": 0}
        assert selected["items"][0]["correct_rate"] == 1.0
