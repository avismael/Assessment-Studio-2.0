"""Verifier probes for F6 gradebook (S5/S6/S7, T09, T15).

Independent fixture: one published 40/60 policy gives 8x0.4 + 7x0.6 = 7.40;
pending and absent never become zero unless the policy says so; recovery keeps
both rows; the CSV separates the three states and defuses formulas.
"""

import csv
import io
from contextlib import ExitStack
from pathlib import Path
from uuid import uuid4

import pytest
from alembic import command
from alembic.config import Config
from fastapi.testclient import TestClient
from sqlalchemy import text
from test_verifier_f6_analytics import (
    API,
    ORIGIN,
    build_schema,
    headers,
    login,
    seed_identity,
)


@pytest.fixture(scope="module")
def world():
    admin_engine, engine, schema = build_schema("verify_f6_grade")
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


def policy_body(period, weights, absent=False, precedence="original"):
    return {
        "period_label": period,
        "weights": [{"category": c, "weight": w} for c, w in weights],
        "absent_as_zero": absent,
        "recovery_precedence": precedence,
    }


def create_policy(client, tenant, csrf, body):
    response = client.post(
        f"{API}/tenants/{tenant}/gradebook/policies", json=body, headers=headers(csrf)
    )
    return response


def publish(client, tenant, csrf, policy_id):
    return client.post(
        f"{API}/tenants/{tenant}/gradebook/policies/{policy_id}/publish",
        headers=headers(csrf),
    )


def entry_body(
    policy_id,
    student_id,
    period,
    category,
    label,
    *,
    points=None,
    maximum="10.00",
    status="confirmed",
    source="manual",
    supersedes=None,
):
    body = {
        "policy_id": str(policy_id),
        "student_id": str(student_id),
        "period_label": period,
        "category": category,
        "source": source,
        "label": label,
        "max_points": maximum,
        "status": status,
    }
    if points is not None:
        body["points"] = points
    if supersedes is not None:
        body["supersedes_id"] = str(supersedes)
    return body


def post_entry(client, tenant, csrf, body):
    return client.post(
        f"{API}/tenants/{tenant}/gradebook/entries", json=body, headers=headers(csrf)
    )


def make_entry(client, tenant, csrf, body):
    response = post_entry(client, tenant, csrf, body)
    assert response.status_code == 201, response.text
    return response.json()


def reset_limits(engine):
    with engine.begin() as conn:
        conn.execute(text("DELETE FROM staff_login_limits"))


def totals_for(body, student_id):
    return next(t for t in body["totals"] if t["student_id"] == str(student_id))


def test_policy_versions_weights_immutability_and_audit(world):
    app, ids, emails, engine = world
    tenant = ids["north"]
    reset_limits(engine)
    with ExitStack() as stack:
        admin = stack.enter_context(TestClient(app, base_url=ORIGIN))
        teacher = stack.enter_context(TestClient(app, base_url=ORIGIN))
        acsrf = login(admin, emails["admin"], tenant)
        tcsrf = login(teacher, emails["teacher"], tenant)

        bad = create_policy(
            admin,
            tenant,
            acsrf,
            policy_body("2026-1", [("evaluaciones", 40), ("tareas", 50)]),
        )
        assert bad.status_code == 422, bad.text
        assert bad.json()["code"] == "invalid_policy"
        assert "weights must sum to 100" in bad.json()["message"]

        duplicate = create_policy(
            admin, tenant, acsrf, policy_body("2026-1", [("a", 50), ("a", 50)])
        )
        assert duplicate.status_code == 422
        zero = create_policy(
            admin, tenant, acsrf, policy_body("2026-1", [("a", 0), ("b", 100)])
        )
        assert zero.status_code == 422
        over = create_policy(
            admin, tenant, acsrf, policy_body("2026-1", [("a", 100.01), ("b", 0.01)])
        )
        assert over.status_code == 422
        three_decimals = create_policy(
            admin, tenant, acsrf, policy_body("2026-1", [("a", 33.333), ("b", 66.667)])
        )
        assert three_decimals.status_code == 422
        teacher_policy = create_policy(
            teacher,
            tenant,
            tcsrf,
            policy_body("2026-1", [("evaluaciones", 40), ("tareas", 60)]),
        )
        assert teacher_policy.status_code == 403

        created = create_policy(
            admin,
            tenant,
            acsrf,
            policy_body("2026-1", [("evaluaciones", 40), ("tareas", 60)]),
        )
        assert created.status_code == 201, created.text
        draft = created.json()
        assert draft["status"] == "draft" and draft["version"] == 1
        assert draft["weights"] == [
            {"category": "evaluaciones", "weight": 40.0},
            {"category": "tareas", "weight": 60.0},
        ]
        patched = admin.patch(
            f"{API}/tenants/{tenant}/gradebook/policies/{draft['id']}",
            json=policy_body("2026-1", [("evaluaciones", 30), ("tareas", 70)]),
            headers=headers(acsrf),
        )
        assert patched.status_code == 200, patched.text
        assert patched.json()["version"] == 1
        assert patched.json()["weights"][0]["weight"] == 30.0

        # Another draft in the same period cannot become a second published policy.
        rival = create_policy(
            admin,
            tenant,
            acsrf,
            policy_body("2026-1", [("evaluaciones", 40), ("tareas", 60)]),
        )
        assert rival.status_code == 201
        assert rival.json()["version"] == 2
        first_publish = publish(admin, tenant, acsrf, draft["id"])
        assert first_publish.status_code == 200, first_publish.text
        assert first_publish.json()["status"] == "published"
        assert first_publish.json()["published_at"] is not None
        second_publish = publish(admin, tenant, acsrf, rival.json()["id"])
        assert second_publish.status_code == 409
        assert second_publish.json()["code"] == "policy_published"
        frozen = admin.patch(
            f"{API}/tenants/{tenant}/gradebook/policies/{draft['id']}",
            json=policy_body("2026-1", [("evaluaciones", 50), ("tareas", 50)]),
            headers=headers(acsrf),
        )
        assert frozen.status_code == 409 and frozen.json()["code"] == "policy_published"
        republish = publish(admin, tenant, acsrf, draft["id"])
        assert republish.status_code == 409
        missing = admin.patch(
            f"{API}/tenants/{tenant}/gradebook/policies/{uuid4()}",
            json=policy_body("2026-1", [("a", 100)]),
            headers=headers(acsrf),
        )
        assert missing.status_code == 404

        listed = teacher.get(f"{API}/tenants/{tenant}/gradebook/policies?period=2026-1")
        assert listed.status_code == 200
        assert [p["version"] for p in listed.json()] == [1, 2]
        assert [p["status"] for p in listed.json()] == ["published", "draft"]

        with engine.connect() as conn:
            audits = conn.execute(
                text(
                    "SELECT actor_user_id, action, target_id FROM audit_events WHERE tenant_id = :t AND action LIKE 'gradebook.policy.%' ORDER BY created_at"
                ),
                {"t": tenant},
            ).all()
            actions = [row[1] for row in audits]
            assert actions.count("gradebook.policy.create") == 2
            assert actions.count("gradebook.policy.update") == 1
            assert actions.count("gradebook.policy.publish") == 1
            assert all(row[0] == ids["admin"] for row in audits)


def test_weighted_fixture_pending_absent_zero_and_export(world):
    app, ids, emails, engine = world
    tenant = ids["north"]
    reset_limits(engine)
    with ExitStack() as stack:
        admin = stack.enter_context(TestClient(app, base_url=ORIGIN))
        teacher = stack.enter_context(TestClient(app, base_url=ORIGIN))
        acsrf = login(admin, emails["admin"], tenant)
        tcsrf = login(teacher, emails["teacher"], tenant)

        main = create_policy(
            admin,
            tenant,
            acsrf,
            policy_body("2026-2", [("evaluaciones", 40), ("tareas", 60)]),
        )
        assert main.status_code == 201, main.text
        pid = main.json()["id"]
        assert publish(admin, tenant, acsrf, pid).status_code == 200

        s1, s2, s3, s4 = (ids[f"student_{i}"] for i in range(1, 5))
        make_entry(
            teacher,
            tenant,
            tcsrf,
            entry_body(pid, s1, "2026-2", "evaluaciones", "Examen 1", points="8.00"),
        )
        make_entry(
            teacher,
            tenant,
            tcsrf,
            entry_body(pid, s1, "2026-2", "tareas", "Tarea 1", points="7.00"),
        )
        make_entry(
            teacher,
            tenant,
            tcsrf,
            entry_body(pid, s2, "2026-2", "evaluaciones", "Examen 1", status="pending"),
        )
        make_entry(
            teacher,
            tenant,
            tcsrf,
            entry_body(pid, s2, "2026-2", "tareas", "Tarea 1", points="7.00"),
        )
        make_entry(
            teacher,
            tenant,
            tcsrf,
            entry_body(pid, s3, "2026-2", "evaluaciones", "Examen 1", points="0.00"),
        )
        make_entry(
            teacher,
            tenant,
            tcsrf,
            entry_body(pid, s3, "2026-2", "tareas", "Tarea 1", status="absent"),
        )
        make_entry(
            teacher,
            tenant,
            tcsrf,
            entry_body(pid, s4, "2026-2", "evaluaciones", "Examen 1", points="0.00"),
        )
        make_entry(
            teacher,
            tenant,
            tcsrf,
            entry_body(pid, s4, "2026-2", "tareas", "Tarea 1", points="0.00"),
        )

        body = teacher.get(f"{API}/tenants/{tenant}/gradebook?period=2026-2")
        assert body.status_code == 200, body.text
        book = body.json()
        assert book["policy"]["id"] == pid
        assert totals_for(book, s1) == {
            "student_id": str(s1),
            "external_id": "00001",
            "first_name": "S1",
            "last_name": "L1",
            "weighted": "7.40",
            "final": "7.40",
            "pending": [],
            "absent": [],
            "confirmed": 2,
        }
        pending = totals_for(book, s2)
        assert pending["weighted"] is None and pending["final"] is None
        assert pending["pending"] == ["Examen 1"] and pending["absent"] == []
        absent = totals_for(book, s3)
        assert absent["weighted"] is None and absent["final"] is None
        assert absent["absent"] == ["Tarea 1"] and absent["pending"] == []
        zero = totals_for(book, s4)
        assert zero["weighted"] == "0.00" and zero["final"] == "0.00"
        assert zero["pending"] == [] and zero["absent"] == [] and zero["confirmed"] == 2

        statuses = {(e["student_id"], e["category"]): e for e in book["entries"]}
        assert statuses[(str(s2), "evaluaciones")]["status"] == "pending"
        assert statuses[(str(s2), "evaluaciones")]["points"] is None
        assert statuses[(str(s3), "tareas")]["status"] == "absent"
        assert statuses[(str(s3), "tareas")]["points"] is None
        assert statuses[(str(s4), "evaluaciones")]["points"] == "0.00"

        export = teacher.get(f"{API}/tenants/{tenant}/gradebook/export?period=2026-2")
        assert export.status_code == 200, export.text
        assert export.headers["content-type"].startswith("text/csv")
        assert (
            'filename="gradebook-2026-2.csv"' in export.headers["content-disposition"]
        )
        rows = list(csv.DictReader(io.StringIO(export.text)))
        assert rows[0].keys() == {
            "external_id",
            "first",
            "last",
            "period",
            "category",
            "label",
            "points",
            "max",
            "status",
            "weighted",
        }
        by_key = {(r["first"], r["category"]): r for r in rows}
        assert by_key[("S1", "evaluaciones")]["status"] == "confirmed"
        assert by_key[("S1", "evaluaciones")]["weighted"] == "7.40"
        assert by_key[("S2", "evaluaciones")]["status"] == "pending"
        assert by_key[("S2", "evaluaciones")]["points"] == ""
        assert by_key[("S3", "tareas")]["status"] == "absent"
        assert by_key[("S3", "tareas")]["points"] == ""
        assert by_key[("S4", "evaluaciones")]["points"] == "0.00"
        assert by_key[("S4", "tareas")]["points"] == "0.00"

        # absent_as_zero is a published policy rule, not a default.
        lenient = create_policy(
            admin,
            tenant,
            acsrf,
            policy_body("2026-3", [("evaluaciones", 40), ("tareas", 60)], absent=True),
        )
        assert lenient.status_code == 201
        lpid = lenient.json()["id"]
        assert publish(admin, tenant, acsrf, lpid).status_code == 200
        make_entry(
            teacher,
            tenant,
            tcsrf,
            entry_body(lpid, s3, "2026-3", "evaluaciones", "Examen 1", points="0.00"),
        )
        make_entry(
            teacher,
            tenant,
            tcsrf,
            entry_body(lpid, s3, "2026-3", "tareas", "Tarea 1", status="absent"),
        )
        lenient_book = teacher.get(
            f"{API}/tenants/{tenant}/gradebook?period=2026-3"
        ).json()
        lenient_totals = totals_for(lenient_book, s3)
        assert lenient_totals["weighted"] == "0.00"
        assert lenient_totals["final"] == "0.00"
        assert lenient_totals["absent"] == ["Tarea 1"]


def test_entry_validation_and_scope(world):
    app, ids, emails, engine = world
    tenant = ids["north"]
    reset_limits(engine)
    with ExitStack() as stack:
        admin = stack.enter_context(TestClient(app, base_url=ORIGIN))
        teacher = stack.enter_context(TestClient(app, base_url=ORIGIN))
        teacher2 = stack.enter_context(TestClient(app, base_url=ORIGIN))
        acsrf = login(admin, emails["admin"], tenant)
        tcsrf = login(teacher, emails["teacher"], tenant)
        t2csrf = login(teacher2, emails["teacher2"], tenant)
        pol = create_policy(
            admin,
            tenant,
            acsrf,
            policy_body("2026-7", [("evaluaciones", 40), ("tareas", 60)]),
        )
        pid = pol.json()["id"]
        assert publish(admin, tenant, acsrf, pid).status_code == 200
        s1 = ids["student_1"]

        def expect(status, message, body):
            response = post_entry(teacher, tenant, tcsrf, body)
            assert response.status_code == status, (response.status_code, response.text)
            if message:
                assert message in response.json()["message"], response.text
            return response

        base = entry_body(
            pid, s1, "2026-7", "evaluaciones", "Valid entry", points="5.00"
        )
        expect(201, None, base)
        expect(
            422,
            "confirmed entries require points",
            {**base, "points": None, "label": "x1"},
        )
        expect(
            422,
            "only confirmed entries carry points",
            {**base, "status": "pending", "label": "x2"},
        )
        expect(
            422,
            "only confirmed entries carry points",
            {**base, "status": "absent", "label": "x3"},
        )
        expect(422, "invalid points", {**base, "max_points": "0", "label": "x4"})
        expect(
            422,
            "invalid points",
            {**base, "points": "6.00", "max_points": "5.00", "label": "x5"},
        )
        expect(422, "invalid points", {**base, "points": "-1.00", "label": "x6"})
        expect(422, "invalid points", {**base, "points": "1.234", "label": "x7"})
        expect(422, "invalid points", {**base, "points": "1e2", "label": "x8"})
        expect(
            422, "invalid category", {**base, "category": "Not A Slug", "label": "x9"}
        )
        expect(
            422,
            "The category is not part of the policy",
            {**base, "category": "otra", "label": "x10"},
        )
        expect(
            422,
            "The entry period does not match the policy",
            {**base, "period_label": "2026-8", "label": "x11"},
        )
        expect(
            422,
            "recovery entries require an original entry",
            {**base, "source": "recovery", "label": "x12"},
        )
        expect(
            422,
            "only recovery entries supersede an original",
            {**base, "supersedes_id": str(uuid4()), "label": "x13"},
        )
        expect(422, "invalid status", {**base, "status": "excused", "label": "x14"})
        expect(422, "invalid source", {**base, "source": "import", "label": "x15"})
        expect(422, "invalid label", {**base, "label": "   "})
        expect(
            422,
            "The student is not part of this institution",
            {**base, "student_id": str(uuid4())},
        )
        expect(
            422,
            "The grading policy is not part of this tenant",
            {**base, "policy_id": str(uuid4())},
        )

        other = make_entry(
            teacher,
            tenant,
            tcsrf,
            entry_body(pid, s1, "2026-7", "tareas", "Original", points="4.00"),
        )
        wrong_student = post_entry(
            teacher,
            tenant,
            tcsrf,
            entry_body(
                pid,
                ids["student_2"],
                "2026-7",
                "tareas",
                "Recovery",
                points="9.00",
                source="recovery",
                supersedes=other["id"],
            ),
        )
        assert wrong_student.status_code == 422
        assert "same student" in wrong_student.json()["message"]

        # teacher2 does not own the group/assignment: 404 without leaking.
        foreign = post_entry(
            teacher2,
            tenant,
            t2csrf,
            entry_body(
                pid, ids["student_1"], "2026-7", "tareas", "Foreign", points="1.00"
            ),
        )
        assert (
            foreign.status_code == 404 and foreign.json()["code"] == "student_not_found"
        )
        request = teacher2.post(
            f"{API}/tenants/{tenant}/gradebook/entries",
            json={**base, "assignment_id": str(uuid4()), "label": "x16"},
            headers=headers(t2csrf),
        )
        assert (
            request.status_code == 404
            and request.json()["code"] == "assignment_not_found"
        )

        # director can read but never writes entries.
        director_client = stack.enter_context(TestClient(app, base_url=ORIGIN))
        dcsrf = login(director_client, emails["director"], tenant)
        assert (
            director_client.get(
                f"{API}/tenants/{tenant}/gradebook?period=2026-7"
            ).status_code
            == 200
        )
        denied = post_entry(director_client, tenant, dcsrf, {**base, "label": "x17"})
        assert (
            denied.status_code == 403 and denied.json()["code"] == "permission_denied"
        )

        # Cross-tenant ids never resolve.
        south = stack.enter_context(TestClient(app, base_url=ORIGIN))
        login(south, emails["south_admin"], ids["south"])
        assert (
            south.get(f"{API}/tenants/{tenant}/gradebook?period=2026-7").status_code
            == 404
        )
        assert (
            south.get(
                f"{API}/tenants/{ids['north']}/gradebook/export?period=2026-7"
            ).status_code
            == 404
        )
        assert (
            south.get(
                f"{API}/tenants/{tenant}/assignments/{uuid4()}/analytics"
            ).status_code
            == 404
        )

        # Formula protection and tenant/period filtering on export.
        evil = make_entry(
            teacher,
            tenant,
            tcsrf,
            entry_body(
                pid, s1, "2026-7", "tareas", '=HYPERLINK("http://x")', points="1.00"
            ),
        )
        assert evil["label"].startswith("=")
        csv_text = teacher.get(
            f"{API}/tenants/{tenant}/gradebook/export?period=2026-7"
        ).text
        assert "'=" in csv_text
        assert "\n=HYPERLINK" not in csv_text
        other_period = teacher.get(
            f"{API}/tenants/{tenant}/gradebook/export?period=2026-2"
        ).text
        assert "HYPERLINK" not in other_period


def test_recovery_precedence_keeps_both_rows_and_audits(world):
    app, ids, emails, engine = world
    tenant = ids["north"]
    reset_limits(engine)
    with ExitStack() as stack:
        admin = stack.enter_context(TestClient(app, base_url=ORIGIN))
        teacher = stack.enter_context(TestClient(app, base_url=ORIGIN))
        acsrf = login(admin, emails["admin"], tenant)
        tcsrf = login(teacher, emails["teacher"], tenant)
        student = ids["student_6"]

        def publish_period(period, precedence):
            created = create_policy(
                admin,
                tenant,
                acsrf,
                policy_body(
                    period,
                    [("evaluaciones", 40), ("tareas", 60)],
                    precedence=precedence,
                ),
            )
            assert created.status_code == 201, created.text
            pid = created.json()["id"]
            assert publish(admin, tenant, acsrf, pid).status_code == 200
            return pid

        def seed_rows(pid, period):
            original = make_entry(
                teacher,
                tenant,
                tcsrf,
                entry_body(
                    pid,
                    student,
                    period,
                    "evaluaciones",
                    "Examen original",
                    points="4.00",
                ),
            )
            recovery = make_entry(
                teacher,
                tenant,
                tcsrf,
                entry_body(
                    pid,
                    student,
                    period,
                    "evaluaciones",
                    "Recuperación",
                    points="9.00",
                    source="recovery",
                    supersedes=original["id"],
                ),
            )
            make_entry(
                teacher,
                tenant,
                tcsrf,
                entry_body(pid, student, period, "tareas", "Tarea", points="7.00"),
            )
            return original, recovery

        applied = publish_period("2026-9", "recovery")
        original, recovery = seed_rows(applied, "2026-9")
        applied_book = teacher.get(
            f"{API}/tenants/{tenant}/gradebook?period=2026-9"
        ).json()
        applied_totals = totals_for(applied_book, student)
        # 9/10*4 + 7/10*6 = 3.6 + 4.2
        assert applied_totals["weighted"] == "7.80"
        assert applied_totals["final"] == "7.80"
        evals = [e for e in applied_book["entries"] if e["category"] == "evaluaciones"]
        assert len(evals) == 2
        assert {e["id"] for e in evals} == {original["id"], recovery["id"]}
        assert (
            next(e for e in evals if e["id"] == recovery["id"])["supersedes_id"]
            == original["id"]
        )
        with engine.connect() as conn:
            assert (
                conn.execute(
                    text(
                        "SELECT count(*) FROM gradebook_entries WHERE tenant_id = :t AND student_id = :s AND period_label = '2026-9'"
                    ),
                    {"t": tenant, "s": student},
                ).scalar_one()
                == 3
            )

        kept = publish_period("2026-10", "original")
        seed_rows(kept, "2026-10")
        kept_book = teacher.get(
            f"{API}/tenants/{tenant}/gradebook?period=2026-10"
        ).json()
        kept_totals = totals_for(kept_book, student)
        # 4/10*4 + 7/10*6 = 1.6 + 4.2
        assert kept_totals["weighted"] == "5.80"
        assert kept_totals["final"] == "5.80"
        assert (
            len([e for e in kept_book["entries"] if e["category"] == "evaluaciones"])
            == 2
        )

        with engine.connect() as conn:
            metadata = (
                conn.execute(
                    text("""
                    SELECT metadata FROM audit_events
                    WHERE tenant_id = :t AND action = 'gradebook.entry.create'
                      AND metadata ->> 'superseded' = 'true'
                """),
                    {"t": tenant},
                )
                .scalars()
                .all()
            )
            assert len(metadata) >= 2
            assert all(row["category"] == "evaluaciones" for row in metadata)
