import re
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
DRAFT_FIELDS = {"draft_id", "review_draft_id", "item_count", "item_ids"}


@pytest.fixture
def scenario():
    url = environ.get("TEST_DATABASE_URL")
    if not url:
        pytest.skip("Set TEST_DATABASE_URL to a disposable PostgreSQL database")
    from app.auth.domain import hash_password
    from app.main import create_app

    schema = f"review_draft_{uuid4().hex}"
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
                    "south_admin",
                    "math",
                    "science",
                    "math_south",
                    "group_teacher",
                    "group_teacher2",
                    "group_south",
                    "student",
                )
            }
            emails = {
                "teacher": "teacher@example.test",
                "teacher2": "teacher2@example.test",
                "admin": "admin@example.test",
                "south_admin": "south@example.test",
            }
            conn.execute(
                text("""
                    INSERT INTO tenants (id, slug, name) VALUES
                        (:north, 'north', 'Synthetic North'),
                        (:south, 'south', 'Synthetic South')
                """),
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
                    INSERT INTO groups
                        (id, tenant_id, subject_id, owner_user_id, school_year,
                         grade, section) VALUES
                        (:group_teacher, :north, :math, :teacher, 2026, '7', 'A'),
                        (:group_teacher2, :north, :science, :teacher2, 2026, '8',
                         'B'),
                        (:group_south, :south, :math_south, :south_admin, 2026, '7',
                         'A')
                """),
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


def write_headers(csrf: str) -> dict[str, str]:
    return {"Origin": ORIGIN, "X-CSRF-Token": csrf}


def make_exam(client, csrf, ids, questions: int = 2) -> dict:
    tenant = ids["north"]
    now = datetime.now(timezone.utc)
    versions = []
    for index in range(questions):
        created = client.post(
            f"{API}/tenants/{tenant}/questions",
            json={
                "subject_id": str(ids["math"]),
                "type": "single_choice",
                "stem": f"Synthetic hard item {index}",
                "points": "5.00",
                "bloom": "apply",
                "difficulty": 5,
                "tags": ["synthetic"],
                "body": {
                    "options": [
                        {"id": "a", "text": "Opción A"},
                        {"id": "b", "text": "Opción B"},
                    ]
                },
                "answer_key": {"correct": "a"},
            },
            headers=write_headers(csrf),
        )
        assert created.status_code == 201, created.text
        versions.append(created.json()["version_id"])
    assessment = client.post(
        f"{API}/tenants/{tenant}/assessments",
        json={"subject_id": str(ids["math"]), "name": "Evaluación fuente"},
        headers=write_headers(csrf),
    )
    assert assessment.status_code == 201, assessment.text
    assessment_id = assessment.json()["id"]
    version = client.post(
        f"{API}/tenants/{tenant}/assessments/{assessment_id}/versions",
        json={
            "items": [
                {
                    "question_version_id": question,
                    "position": position,
                    "max_points": "4.00",
                }
                for position, question in enumerate(versions)
            ]
        },
        headers=write_headers(csrf),
    )
    assert version.status_code == 201, version.text
    published = client.post(
        f"{API}/tenants/{tenant}/assessments/{assessment_id}/versions/1/publish",
        headers=write_headers(csrf),
    )
    assert published.status_code == 200, published.text
    with client.app.state.auth_engine.connect() as conn:
        exam_version = conn.execute(
            text(
                "SELECT id FROM exam_versions WHERE tenant_id = :tenant "
                "AND assessment_id = :assessment"
            ),
            {"tenant": tenant, "assessment": assessment_id},
        ).scalar_one()
        items = conn.execute(
            text(
                "SELECT id, question_version_id, position, max_points "
                "FROM version_items WHERE tenant_id = :tenant "
                "AND exam_version_id = :version ORDER BY position"
            ),
            {"tenant": tenant, "version": exam_version},
        ).all()
    assignment = client.post(
        f"{API}/tenants/{tenant}/assignments",
        json={
            "group_id": str(ids["group_teacher"]),
            "exam_version_id": str(exam_version),
            "starts_at": (now - timedelta(minutes=5)).isoformat(),
            "ends_at": (now + timedelta(hours=2)).isoformat(),
            "duration_seconds": 3600,
            "max_attempts": 1,
            "policy": {"order": "fixed", "feedback": "score"},
        },
        headers=write_headers(csrf),
    )
    assert assignment.status_code == 201, assignment.text
    return {
        "assessment_id": assessment_id,
        "exam_version_id": exam_version,
        "assignment_id": assignment.json()["id"],
        "items": [
            {
                "id": row[0],
                "question_version_id": row[1],
                "position": row[2],
                "max_points": row[3],
            }
            for row in items
        ],
    }


def review_draft(client, csrf, tenant, assignment_id, item_ids):
    return client.post(
        f"{API}/tenants/{tenant}/assignments/{assignment_id}/review-draft",
        json={"item_ids": [str(item) for item in item_ids]},
        headers=write_headers(csrf),
    )


def test_review_draft_selection_is_idempotent_and_distinct(scenario) -> None:
    app, ids, emails, engine = scenario
    tenant = ids["north"]
    with ExitStack() as stack:
        teacher = stack.enter_context(TestClient(app, base_url=ORIGIN))
        admin = stack.enter_context(TestClient(app, base_url=ORIGIN))
        teacher2 = stack.enter_context(TestClient(app, base_url=ORIGIN))
        south = stack.enter_context(TestClient(app, base_url=ORIGIN))
        csrf = login(teacher, emails["teacher"], tenant)
        admin_csrf = login(admin, emails["admin"], tenant)
        csrf2 = login(teacher2, emails["teacher2"], tenant)
        south_csrf = login(south, emails["south_admin"], ids["south"])
        exam = make_exam(teacher, csrf, ids)
        first, second = exam["items"][0]["id"], exam["items"][1]["id"]
        selected = [first, second]
        path = (
            f"{API}/tenants/{tenant}/assignments/{exam['assignment_id']}/review-draft"
        )

        for payload in (
            {"item_ids": []},
            {"item_ids": [str(uuid4())]},
            {"item_ids": [str(first), str(first)]},
            {},
        ):
            response = teacher.post(path, json=payload, headers=write_headers(csrf))
            assert response.status_code == 422, (payload, response.text)
        assert (
            teacher.post(
                f"{API}/tenants/{tenant}/assignments/{uuid4()}/review-draft",
                json={"item_ids": [str(first)]},
                headers=write_headers(csrf),
            ).status_code
            == 404
        )

        # The request order is normalized to the exam position order.
        created = review_draft(
            teacher, csrf, tenant, exam["assignment_id"], [second, first]
        )
        assert created.status_code == 201, created.text
        first_draft = created.json()
        assert set(first_draft) == DRAFT_FIELDS
        assert first_draft["item_count"] == 2
        assert first_draft["item_ids"] == [str(first), str(second)]
        assert "answer_key" not in created.text
        assert "correct" not in created.text
        assert "hard item" not in created.text

        with engine.connect() as conn:
            draft_rows = conn.execute(
                text(
                    "SELECT assignment_id, assessment_id, variant_id, created_by, "
                    "item_count, selection_hash FROM review_drafts "
                    "WHERE tenant_id = :tenant"
                ),
                {"tenant": tenant},
            ).all()
            assessment = conn.execute(
                text(
                    "SELECT subject_id, owner_user_id, name FROM assessments "
                    "WHERE tenant_id = :tenant AND id = :id"
                ),
                {"tenant": tenant, "id": first_draft["draft_id"]},
            ).one()
            source = conn.execute(
                text(
                    "SELECT subject_id FROM assessments "
                    "WHERE tenant_id = :tenant AND id = :id"
                ),
                {"tenant": tenant, "id": exam["assessment_id"]},
            ).one()
            version = conn.execute(
                text(
                    "SELECT id, version, status, published_at FROM exam_versions "
                    "WHERE tenant_id = :tenant AND assessment_id = :id"
                ),
                {"tenant": tenant, "id": first_draft["draft_id"]},
            ).one()
            copied = conn.execute(
                text(
                    "SELECT question_version_id, position, max_points "
                    "FROM version_items WHERE tenant_id = :tenant "
                    "AND exam_version_id = :version ORDER BY position"
                ),
                {"tenant": tenant, "version": version.id},
            ).all()
            assessment_count = conn.execute(
                text("SELECT count(*) FROM assessments WHERE tenant_id = :tenant"),
                {"tenant": tenant},
            ).scalar_one()
        assert len(draft_rows) == 1
        assert str(draft_rows[0].assignment_id) == exam["assignment_id"]
        assert str(draft_rows[0].assessment_id) == first_draft["draft_id"]
        assert draft_rows[0].variant_id is None
        assert draft_rows[0].created_by == ids["teacher"]
        assert draft_rows[0].item_count == 2
        assert re.fullmatch(r"[0-9a-f]{64}", draft_rows[0].selection_hash)
        assert assessment.owner_user_id == ids["teacher"]
        assert assessment.subject_id == source.subject_id
        assert "Repaso" in assessment.name
        assert version.version == 1
        assert version.status == "draft"
        assert version.published_at is None
        assert [
            (row.question_version_id, row.position, row.max_points) for row in copied
        ] == [
            (
                exam["items"][0]["question_version_id"],
                0,
                exam["items"][0]["max_points"],
            ),
            (
                exam["items"][1]["question_version_id"],
                1,
                exam["items"][1]["max_points"],
            ),
        ]
        assert assessment_count == 2

        # The same normalized selection is idempotent in either order.
        for order in (selected, [second, first]):
            repeated = review_draft(teacher, csrf, tenant, exam["assignment_id"], order)
            assert repeated.status_code == 201, repeated.text
            assert repeated.json() == first_draft

        # Validation runs before idempotency: a bad selection is not hidden
        # behind the existing draft.
        assert (
            review_draft(
                teacher, csrf, tenant, exam["assignment_id"], [uuid4()]
            ).status_code
            == 422
        )

        only_first = review_draft(teacher, csrf, tenant, exam["assignment_id"], [first])
        assert only_first.status_code == 201, only_first.text
        only_first_body = only_first.json()
        assert only_first_body["item_ids"] == [str(first)]
        assert only_first_body["item_count"] == 1
        assert only_first_body["draft_id"] != first_draft["draft_id"]
        assert only_first_body["review_draft_id"] != first_draft["review_draft_id"]

        only_second = review_draft(
            teacher, csrf, tenant, exam["assignment_id"], [second]
        )
        assert only_second.status_code == 201, only_second.text
        only_second_body = only_second.json()
        assert only_second_body["item_ids"] == [str(second)]
        assert only_second_body["item_count"] == 1
        assert only_second_body["draft_id"] not in (
            first_draft["draft_id"],
            only_first_body["draft_id"],
        )
        assert (
            review_draft(teacher, csrf, tenant, exam["assignment_id"], [first]).json()
            == only_first_body
        )

        with engine.connect() as conn:
            drafts = conn.execute(
                text(
                    "SELECT assessment_id, item_count, selection_hash "
                    "FROM review_drafts WHERE tenant_id = :tenant"
                ),
                {"tenant": tenant},
            ).all()
            assert len(drafts) == 3
            assert len({row.selection_hash for row in drafts}) == 3
            assert sorted(row.item_count for row in drafts) == [1, 1, 2]
            assert {str(row.assessment_id) for row in drafts} == {
                first_draft["draft_id"],
                only_first_body["draft_id"],
                only_second_body["draft_id"],
            }
            stored = {}
            for label, draft_id, expected in (
                ("first", first_draft["draft_id"], [first, second]),
                ("only_first", only_first_body["draft_id"], [first]),
                ("only_second", only_second_body["draft_id"], [second]),
            ):
                rows = (
                    conn.execute(
                        text("""
                        SELECT src.id
                        FROM version_items AS item
                        JOIN exam_versions AS v
                          ON v.tenant_id = item.tenant_id
                         AND v.id = item.exam_version_id
                        JOIN version_items AS src
                          ON src.tenant_id = item.tenant_id
                         AND src.exam_version_id = :source
                         AND src.question_version_id = item.question_version_id
                        WHERE item.tenant_id = :tenant
                          AND v.assessment_id = :assessment
                        ORDER BY item.position
                    """),
                        {
                            "tenant": tenant,
                            "source": exam["exam_version_id"],
                            "assessment": draft_id,
                        },
                    )
                    .scalars()
                    .all()
                )
                stored[label] = [str(row) for row in rows]
                assert stored[label] == [str(item) for item in expected]
            statuses = conn.execute(
                text("""
                    SELECT v.status, v.published_at
                    FROM exam_versions AS v
                    JOIN assessments AS a
                      ON a.tenant_id = v.tenant_id AND a.id = v.assessment_id
                    WHERE v.tenant_id = :tenant AND a.name LIKE 'Repaso:%'
                """),
                {"tenant": tenant},
            ).all()
            assert len(statuses) == 3
            for row in statuses:
                assert row.status == "draft"
                assert row.published_at is None
            assert (
                conn.execute(
                    text("SELECT count(*) FROM assessments WHERE tenant_id = :tenant"),
                    {"tenant": tenant},
                ).scalar_one()
                == 4
            )

        assert (
            review_draft(
                admin, admin_csrf, tenant, exam["assignment_id"], selected
            ).status_code
            == 403
        )
        assert (
            review_draft(
                teacher2, csrf2, tenant, exam["assignment_id"], selected
            ).status_code
            == 404
        )
        assert (
            review_draft(
                south, south_csrf, ids["south"], exam["assignment_id"], selected
            ).status_code
            == 403
        )
        assert (
            review_draft(
                teacher2, csrf2, ids["south"], exam["assignment_id"], selected
            ).status_code
            == 404
        )
        assert (
            teacher.post(path, json={"item_ids": [str(first)]}, headers={}).status_code
            == 403
        )
        assert (
            teacher.post(
                path,
                json={"item_ids": [str(first)]},
                headers={"X-CSRF-Token": csrf},
            ).status_code
            == 403
        )
