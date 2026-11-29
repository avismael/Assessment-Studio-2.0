"""Verifier probe for F6 review drafts (S3, ANA-02)."""

from contextlib import ExitStack
from pathlib import Path
from uuid import UUID, uuid4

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
    make_exam,
    make_question,
    seed_identity,
)


@pytest.fixture(scope="module")
def world():
    admin_engine, engine, schema = build_schema("verify_f6_review")
    from app.main import create_app

    try:
        config = Config(str(Path(__file__).resolve().parents[1] / "alembic.ini"))
        with engine.begin() as conn:
            config.attributes["connection"] = conn
            command.upgrade(config, "head")
            ids, emails = seed_identity(conn, student_count=3)
        app = create_app(auth_engine=engine, auth_origin=ORIGIN)
        yield app, ids, emails, engine
    finally:
        engine.dispose()
        with admin_engine.begin() as conn:
            conn.exec_driver_sql(f"DROP SCHEMA {schema} CASCADE")
        admin_engine.dispose()


def test_review_draft_creates_unpublished_versions_without_keys(world):
    app, ids, emails, engine = world
    tenant = ids["north"]
    with engine.begin() as conn:
        conn.execute(text("DELETE FROM staff_login_limits"))
    with ExitStack() as stack:
        teacher = stack.enter_context(TestClient(app, base_url=ORIGIN))
        teacher2 = stack.enter_context(TestClient(app, base_url=ORIGIN))
        admin = stack.enter_context(TestClient(app, base_url=ORIGIN))
        south = stack.enter_context(TestClient(app, base_url=ORIGIN))
        csrf = login(teacher, emails["teacher"], tenant)
        csrf2 = login(teacher2, emails["teacher2"], tenant)
        acsrf = login(admin, emails["admin"], tenant)
        scsrf = login(south, emails["south_admin"], ids["south"])

        qvs = [make_question(teacher, csrf, ids) for _ in range(3)]
        exam = make_exam(teacher, csrf, ids, [(q, "2.00") for q in qvs])
        assignment_id = exam["assignment_id"]
        with engine.connect() as conn:
            items = conn.execute(
                text("""
                    SELECT id, question_version_id, position, max_points
                    FROM version_items WHERE tenant_id = :t AND exam_version_id = :v
                    ORDER BY position
                """),
                {"t": tenant, "v": exam["exam_version_id"]},
            ).all()
        chosen = [items[0], items[2]]

        def post(client, token, ids_payload, assignment=assignment_id):
            return client.post(
                f"{API}/tenants/{tenant}/assignments/{assignment}/review-draft",
                json={"item_ids": [str(i) for i in ids_payload]},
                headers=headers(token),
            )

        duplicate = post(teacher, csrf, [items[0].id, items[0].id])
        assert (
            duplicate.status_code == 422 and duplicate.json()["code"] == "invalid_items"
        )
        foreign = post(teacher, csrf, [uuid4()])
        assert foreign.status_code == 422 and foreign.json()["code"] == "invalid_items"
        empty = post(teacher, csrf, [])
        assert empty.status_code == 422
        not_owner = post(teacher2, csrf2, [items[0].id])
        assert (
            not_owner.status_code == 404
            and not_owner.json()["code"] == "assignment_not_found"
        )
        not_teacher = post(admin, acsrf, [items[0].id])
        assert (
            not_teacher.status_code == 403
            and not_teacher.json()["code"] == "permission_denied"
        )
        cross = post(south, scsrf, [items[0].id])
        assert cross.status_code == 404 and cross.json()["code"] == "tenant_not_found"
        no_csrf = teacher.post(
            f"{API}/tenants/{tenant}/assignments/{assignment_id}/review-draft",
            json={"item_ids": [str(items[0].id)]},
            headers={"Origin": ORIGIN},
        )
        assert no_csrf.status_code == 403

        with engine.connect() as conn:
            assessments_before = conn.execute(
                text("SELECT count(*) FROM assessments WHERE tenant_id = :t"),
                {"t": tenant},
            ).scalar_one()

        created = post(teacher, csrf, [chosen[0].id, chosen[1].id])
        assert created.status_code == 201, created.text
        payload = created.json()
        assert set(payload) == {
            "draft_id",
            "review_draft_id",
            "item_count",
            "item_ids",
        }
        assert payload["item_count"] == 2
        assert len(payload["item_ids"]) == 2
        assert payload["draft_id"] != payload["review_draft_id"]
        assert "answer_key" not in created.text
        assert '"correct"' not in created.text

        with engine.connect() as conn:
            assessments_after = conn.execute(
                text("SELECT count(*) FROM assessments WHERE tenant_id = :t"),
                {"t": tenant},
            ).scalar_one()
            assert assessments_after == assessments_before + 1
            draft = conn.execute(
                text(
                    "SELECT id, subject_id, owner_user_id, name FROM assessments WHERE tenant_id = :t AND id = :a"
                ),
                {"t": tenant, "a": payload["draft_id"]},
            ).one()
            assert draft.subject_id == ids["math"]
            assert draft.owner_user_id == ids["teacher"]
            assert draft.name.startswith("Repaso: ")
            versions = conn.execute(
                text(
                    "SELECT id, version, published_at FROM exam_versions WHERE tenant_id = :t AND assessment_id = :a"
                ),
                {"t": tenant, "a": payload["draft_id"]},
            ).all()
            assert len(versions) == 1
            assert versions[0].published_at is None
            copied = conn.execute(
                text("""
                    SELECT question_version_id, position, max_points
                    FROM version_items WHERE tenant_id = :t AND exam_version_id = :v
                    ORDER BY position
                """),
                {"t": tenant, "v": versions[0].id},
            ).all()
            assert [
                (row.question_version_id, row.position, row.max_points)
                for row in copied
            ] == [
                (chosen[0].question_version_id, 0, chosen[0].max_points),
                (chosen[1].question_version_id, 1, chosen[1].max_points),
            ]
            assignment_count = conn.execute(
                text(
                    "SELECT count(*) FROM assignments WHERE tenant_id = :t AND exam_version_id = :v"
                ),
                {"t": tenant, "v": versions[0].id},
            ).scalar_one()
            assert assignment_count == 0
            draft_row = conn.execute(
                text(
                    "SELECT assignment_id, assessment_id, item_count, created_by FROM review_drafts WHERE tenant_id = :t AND id = :r"
                ),
                {"t": tenant, "r": payload["review_draft_id"]},
            ).one()
            assert draft_row.assignment_id == UUID(assignment_id)
            assert draft_row.assessment_id == UUID(payload["draft_id"])
            assert draft_row.item_count == 2
            assert draft_row.created_by == ids["teacher"]
            audit = conn.execute(
                text(
                    "SELECT count(*) FROM audit_events WHERE tenant_id = :t AND action = 'review_draft.create' AND target_id = :r"
                ),
                {"t": tenant, "r": payload["review_draft_id"]},
            ).scalar_one()
            assert audit == 1

        again = post(teacher, csrf, [chosen[0].id, chosen[1].id])
        assert again.status_code == 201, again.text
        assert again.json() == payload
        with engine.connect() as conn:
            assert (
                conn.execute(
                    text("SELECT count(*) FROM assessments WHERE tenant_id = :t"),
                    {"t": tenant},
                ).scalar_one()
                == assessments_after
            )
            assert (
                conn.execute(
                    text(
                        "SELECT count(*) FROM review_drafts WHERE tenant_id = :t AND assignment_id = :a"
                    ),
                    {"t": tenant, "a": assignment_id},
                ).scalar_one()
                == 1
            )


def test_review_draft_does_not_ignore_a_new_selection(world):
    """A second, different selection must create a new draft or be rejected.

    The endpoint is idempotent for the same request; it must not answer 201 with
    the earlier draft while ignoring the item ids the teacher just sent.
    """
    app, ids, emails, engine = world
    tenant = ids["north"]
    with engine.begin() as conn:
        conn.execute(text("DELETE FROM staff_login_limits"))
    with ExitStack() as stack:
        teacher = stack.enter_context(TestClient(app, base_url=ORIGIN))
        csrf = login(teacher, emails["teacher"], tenant)
        qvs = [make_question(teacher, csrf, ids) for _ in range(3)]
        exam = make_exam(teacher, csrf, ids, [(q, "2.00") for q in qvs])
        with engine.connect() as conn:
            items = conn.execute(
                text("""
                    SELECT id, question_version_id FROM version_items
                    WHERE tenant_id = :t AND exam_version_id = :v ORDER BY position
                """),
                {"t": tenant, "v": exam["exam_version_id"]},
            ).all()
        first = teacher.post(
            f"{API}/tenants/{tenant}/assignments/{exam['assignment_id']}/review-draft",
            json={"item_ids": [str(items[0].id)]},
            headers=headers(csrf),
        )
        assert first.status_code == 201, first.text
        second = teacher.post(
            f"{API}/tenants/{tenant}/assignments/{exam['assignment_id']}/review-draft",
            json={"item_ids": [str(items[2].id)]},
            headers=headers(csrf),
        )
        assert second.status_code in (201, 409), second.text
        if second.status_code == 409:
            return
        assert second.json()["draft_id"] != first.json()["draft_id"], second.json()
        with engine.connect() as conn:
            copied = (
                conn.execute(
                    text("""
                    SELECT vi.question_version_id FROM version_items AS vi
                    JOIN exam_versions AS v
                      ON v.tenant_id = vi.tenant_id AND v.id = vi.exam_version_id
                    WHERE v.tenant_id = :t AND v.assessment_id = :a
                    ORDER BY vi.position
                """),
                    {"t": tenant, "a": second.json()["draft_id"]},
                )
                .scalars()
                .all()
            )
        assert copied == [items[2].question_version_id], copied
