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

ASSESSMENT_FIELDS = {"id", "subject_id", "name", "created_at"}
SUMMARY_FIELDS = ASSESSMENT_FIELDS | {"latest_version", "latest_status"}
VERSION_FIELDS = {
    "id",
    "assessment_id",
    "assessment_name",
    "version",
    "status",
    "blueprint",
    "feedback_policy",
    "published_at",
    "created_at",
    "items",
}
ITEM_FIELDS = {
    "question_id",
    "version_id",
    "type",
    "stem",
    "points",
    "max_points",
    "position",
}
ASSIGNMENT_FIELDS = {
    "id",
    "group_id",
    "exam_version_id",
    "version",
    "code",
    "starts_at",
    "ends_at",
    "duration_seconds",
    "max_attempts",
    "policy",
    "created_at",
}


@pytest.fixture
def scenario():
    url = environ.get("TEST_DATABASE_URL")
    if not url:
        pytest.skip("Set TEST_DATABASE_URL to a disposable PostgreSQL database")

    from app.auth.domain import hash_password
    from app.main import create_app

    schema = f"assessments_api_{uuid4().hex}"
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
                    "admin",
                    "teacher",
                    "teacher2",
                    "director",
                    "supervisor",
                    "committee",
                    "curator",
                    "south_admin",
                    "math",
                    "science",
                    "math_south",
                    "group_teacher",
                    "group_teacher2",
                    "group_south",
                )
            }
            emails = {
                "admin": "admin@example.test",
                "teacher": "teacher@example.test",
                "teacher2": "teacher2@example.test",
                "director": "director@example.test",
                "supervisor": "supervisor@example.test",
                "committee": "committee@example.test",
                "curator": "curator@example.test",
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
                ("admin", "north", "admin"),
                ("teacher", "north", "teacher"),
                ("teacher2", "north", "teacher"),
                ("director", "north", "director"),
                ("supervisor", "north", "supervisor"),
                ("committee", "north", "committee"),
                ("curator", "north", "curator"),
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


def headers(csrf: str) -> dict[str, str]:
    return {"Origin": ORIGIN, "X-CSRF-Token": csrf}


def assessments(tenant_id) -> str:
    return f"{API}/tenants/{tenant_id}/assessments"


def assignments(tenant_id) -> str:
    return f"{API}/tenants/{tenant_id}/assignments"


def make_question(
    client: TestClient,
    csrf: str,
    tenant_id,
    subject_id,
    points: str = "2.50",
    stem: str = "Enunciado sintético",
) -> dict:
    response = client.post(
        f"{API}/tenants/{tenant_id}/questions",
        json={
            "subject_id": str(subject_id),
            "type": "true_false",
            "stem": stem,
            "points": points,
            "bloom": "apply",
            "difficulty": 3,
            "tags": ["synthetic"],
            "body": {},
            "answer_key": {"correct": True},
        },
        headers=headers(csrf),
    )
    assert response.status_code == 201, response.text
    return response.json()


def create_assessment(
    client: TestClient,
    csrf: str,
    tenant_id,
    subject_id,
    name: str = "Evaluación sintética",
) -> dict:
    response = client.post(
        assessments(tenant_id),
        json={"subject_id": str(subject_id), "name": name},
        headers=headers(csrf),
    )
    assert response.status_code == 201, response.text
    return response.json()


def create_version(
    client: TestClient,
    csrf: str,
    tenant_id,
    assessment_id,
    items: list[dict],
    **extra,
) -> dict:
    response = client.post(
        f"{assessments(tenant_id)}/{assessment_id}/versions",
        json={"items": items, **extra},
        headers=headers(csrf),
    )
    assert response.status_code == 201, response.text
    return response.json()


def publish(client: TestClient, csrf: str, tenant_id, assessment_id, number: int):
    return client.post(
        f"{assessments(tenant_id)}/{assessment_id}/versions/{number}/publish",
        headers=headers(csrf),
    )


def window(**changes) -> dict:
    start = datetime.now(timezone.utc) + timedelta(days=1)
    values = {
        "starts_at": start.isoformat(),
        "ends_at": (start + timedelta(hours=2)).isoformat(),
        "duration_seconds": 3600,
        "max_attempts": 2,
        "policy": {"order": "fixed", "feedback": "score"},
        **changes,
    }
    return values


def digest(engine) -> str:
    with engine.connect() as conn:
        rows = [
            conn.exec_driver_sql(
                f"SELECT to_jsonb(t)::text FROM {table} AS t ORDER BY 1"
            )
            .scalars()
            .all()
            for table in (
                "assessments",
                "exam_versions",
                "version_items",
                "assignments",
            )
        ]
    return sha256(repr(rows).encode()).hexdigest()


def stored_version(engine, assessment_id, number: int) -> tuple[str, list[str]]:
    with engine.connect() as conn:
        row = conn.execute(
            text(
                "SELECT to_jsonb(v)::text FROM exam_versions AS v "
                "WHERE assessment_id = :assessment AND version = :version"
            ),
            {"assessment": assessment_id, "version": number},
        ).scalar_one()
        items = (
            conn.execute(
                text(
                    "SELECT to_jsonb(i)::text FROM version_items AS i "
                    "JOIN exam_versions AS v ON v.id = i.exam_version_id "
                    "WHERE v.assessment_id = :assessment AND v.version = :version "
                    "ORDER BY i.position"
                ),
                {"assessment": assessment_id, "version": number},
            )
            .scalars()
            .all()
        )
    return row, items


def test_teacher_authors_previews_publishes_and_keeps_snapshots_immutable(
    scenario,
) -> None:
    app, ids, emails, engine = scenario
    with ExitStack() as stack:
        teacher = stack.enter_context(TestClient(app, base_url=ORIGIN))
        teacher2 = stack.enter_context(TestClient(app, base_url=ORIGIN))
        admin = stack.enter_context(TestClient(app, base_url=ORIGIN))
        director = stack.enter_context(TestClient(app, base_url=ORIGIN))
        csrf = login(teacher, emails["teacher"], ids["north"])
        csrf2 = login(teacher2, emails["teacher2"], ids["north"])
        admin_csrf = login(admin, emails["admin"], ids["north"])
        director_csrf = login(director, emails["director"], ids["north"])

        first = make_question(teacher, csrf, ids["north"], ids["math"], "2.50")
        second = make_question(
            teacher, csrf, ids["north"], ids["math"], "5.00", "Segundo enunciado"
        )

        created = create_assessment(
            teacher, csrf, ids["north"], ids["math"], "Diagnóstico de álgebra"
        )
        assert set(created) == ASSESSMENT_FIELDS
        assert created["subject_id"] == str(ids["math"])
        assert created["name"] == "Diagnóstico de álgebra"
        assessment_id = created["id"]
        path = assessments(ids["north"])

        listed = teacher.get(path)
        assert listed.status_code == 200
        assert len(listed.json()) == 1
        assert set(listed.json()[0]) == SUMMARY_FIELDS
        assert listed.json()[0]["latest_version"] is None
        assert listed.json()[0]["latest_status"] is None
        assert "answer_key" not in listed.text

        version_one = create_version(
            teacher,
            csrf,
            ids["north"],
            assessment_id,
            [
                {
                    "question_version_id": first["version_id"],
                    "position": 0,
                    "max_points": "2.50",
                },
                {
                    "question_version_id": second["version_id"],
                    "position": 1,
                    "max_points": "4.00",
                },
            ],
            blueprint={"instructions": "Leé cada consigna"},
            feedback_policy={"show_score": True},
        )
        assert set(version_one) == VERSION_FIELDS
        assert version_one["assessment_id"] == assessment_id
        assert version_one["assessment_name"] == "Diagnóstico de álgebra"
        assert version_one["version"] == 1
        assert version_one["status"] == "draft"
        assert version_one["published_at"] is None
        assert version_one["blueprint"] == {"instructions": "Leé cada consigna"}
        assert version_one["feedback_policy"] == {
            "show_score": True,
            "show_keys": False,
        }
        assert len(version_one["items"]) == 2
        for item in version_one["items"]:
            assert set(item) == ITEM_FIELDS
        assert [item["position"] for item in version_one["items"]] == [0, 1]
        assert version_one["items"][0]["question_id"] == first["id"]
        assert version_one["items"][0]["version_id"] == first["version_id"]
        assert version_one["items"][0]["type"] == "true_false"
        assert version_one["items"][0]["points"] == "2.50"
        assert version_one["items"][0]["max_points"] == "2.50"
        assert version_one["items"][1]["max_points"] == "4.00"
        assert "answer_key" not in str(version_one)

        preview = teacher.get(f"{path}/{assessment_id}/versions/1")
        assert preview.status_code == 200
        assert preview.json() == version_one
        assert "answer_key" not in preview.text

        assert teacher2.get(f"{path}/{assessment_id}/versions/1").status_code == 404
        non_owner_write = teacher2.post(
            f"{path}/{assessment_id}/versions",
            json={
                "items": [
                    {
                        "question_version_id": second["version_id"],
                        "position": 0,
                        "max_points": "1.00",
                    }
                ]
            },
            headers=headers(csrf2),
        )
        assert non_owner_write.status_code == 404
        assert non_owner_write.json()["code"] == "assessment_not_found"
        assert (
            publish(teacher2, csrf2, ids["north"], assessment_id, 1).status_code == 404
        )

        for actor, token in ((admin, admin_csrf), (director, director_csrf)):
            same_preview = actor.get(f"{path}/{assessment_id}/versions/1")
            assert same_preview.status_code == 200
            assert same_preview.json() == version_one
            assert "answer_key" not in same_preview.text

        published = publish(teacher, csrf, ids["north"], assessment_id, 1)
        assert published.status_code == 200, published.text
        assert published.json()["status"] == "published"
        assert published.json()["published_at"] is not None
        snapshot = published.json()
        snapshot_rows = stored_version(engine, assessment_id, 1)

        repeated = publish(teacher, csrf, ids["north"], assessment_id, 1)
        assert repeated.status_code == 409
        assert repeated.json()["code"] == "already_published"

        version_two = create_version(
            teacher,
            csrf,
            ids["north"],
            assessment_id,
            [
                {
                    "question_version_id": second["version_id"],
                    "position": 0,
                    "max_points": "5.00",
                }
            ],
        )
        assert version_two["version"] == 2
        assert version_two["status"] == "draft"
        assert version_two["blueprint"] == {}
        assert version_two["feedback_policy"] == {
            "show_score": True,
            "show_keys": False,
        }
        assert len(version_two["items"]) == 1

        assert teacher.get(f"{path}/{assessment_id}/versions/1").json() == snapshot
        assert stored_version(engine, assessment_id, 1) == snapshot_rows
        assert publish(teacher, csrf, ids["north"], assessment_id, 2).status_code == 200
        assert teacher.get(f"{path}/{assessment_id}/versions/1").json() == snapshot
        assert stored_version(engine, assessment_id, 1) == snapshot_rows

        summaries = teacher.get(path).json()
        assert summaries[0]["latest_version"] == 2
        assert summaries[0]["latest_status"] == "published"
        assert len(summaries) == 1

        assert teacher.get(f"{path}/{assessment_id}/versions/3").status_code == 404
        assert publish(teacher, csrf, ids["north"], assessment_id, 9).status_code == 404

        with engine.connect() as conn:
            assert (
                conn.execute(
                    text(
                        "SELECT count(*) FROM exam_versions WHERE assessment_id = :id"
                    ),
                    {"id": assessment_id},
                ).scalar_one()
                == 2
            )
            assert (
                conn.execute(
                    text(
                        "SELECT count(*) FROM version_items AS i "
                        "JOIN exam_versions AS v ON v.id = i.exam_version_id "
                        "WHERE v.assessment_id = :id"
                    ),
                    {"id": assessment_id},
                ).scalar_one()
                == 3
            )


def test_version_validation_rejects_and_never_writes_partial_rows(
    scenario,
) -> None:
    app, ids, emails, engine = scenario
    with TestClient(app, base_url=ORIGIN) as teacher:
        csrf = login(teacher, emails["teacher"], ids["north"])
        first = make_question(teacher, csrf, ids["north"], ids["math"], "2.50")
        second = make_question(teacher, csrf, ids["north"], ids["math"], "5.00")
        created = create_assessment(teacher, csrf, ids["north"], ids["math"])
        assessment_id = created["id"]
        target = f"{assessments(ids['north'])}/{assessment_id}/versions"
        before = digest(engine)

        with engine.begin() as conn:
            south_question = uuid4()
            conn.execute(
                text(
                    "INSERT INTO questions "
                    "(id, tenant_id, subject_id, owner_user_id) "
                    "VALUES (:id, :tenant, :subject, :owner)"
                ),
                {
                    "id": south_question,
                    "tenant": ids["south"],
                    "subject": ids["math_south"],
                    "owner": ids["south_admin"],
                },
            )
            conn.execute(
                text(
                    "INSERT INTO question_versions "
                    "(id, tenant_id, question_id, version, type, stem, body, "
                    "answer_key, points, bloom, difficulty, tags) VALUES "
                    "(gen_random_uuid(), :tenant, :question, 1, 'true_false', "
                    "'Sur', '{}', '{}', 1, 'apply', 1, '[]')"
                ),
                {"tenant": ids["south"], "question": south_question},
            )

        valid_item = {
            "question_version_id": first["version_id"],
            "position": 0,
            "max_points": "2.50",
        }
        invalid_items = (
            [],
            [valid_item, valid_item | {"question_version_id": second["version_id"]}],
            [
                valid_item,
                valid_item
                | {
                    "question_version_id": second["version_id"],
                    "position": 2,
                },
            ],
            [valid_item, valid_item | {"position": 1}],
            [
                valid_item
                | {
                    "question_version_id": second["version_id"],
                    "max_points": "5.01",
                }
            ],
            [valid_item | {"max_points": "0"}],
            [valid_item | {"max_points": "-1"}],
            [valid_item | {"max_points": "1e2"}],
            [valid_item | {"question_version_id": str(uuid4())}],
        )
        invalid_variants = [{"items": items} for items in invalid_items] + [
            {
                "items": [valid_item],
                "blueprint": {"instructions": "ok", "extra": True},
            },
            {"items": [valid_item], "blueprint": {"instructions": ""}},
            {"items": [valid_item], "blueprint": {"instructions": 3}},
            {"items": [valid_item], "feedback_policy": {}},
            {
                "items": [valid_item],
                "feedback_policy": {"show_score": "yes"},
            },
            {
                "items": [valid_item],
                "feedback_policy": {"show_score": True, "extra": True},
            },
        ]
        for variant in invalid_variants:
            response = teacher.post(target, json=variant, headers=headers(csrf))
            assert response.status_code == 422, (variant, response.text)
            assert response.json()["code"] in {
                "invalid_exam_version",
                "invalid_request",
            }
        assert digest(engine) == before
        assert (
            teacher.get(
                f"{assessments(ids['north'])}/{assessment_id}/versions/1"
            ).status_code
            == 404
        )

        assert (
            teacher.post(
                f"{assessments(ids['north'])}/{uuid4()}/versions",
                json={"items": [valid_item]},
                headers=headers(csrf),
            ).status_code
            == 404
        )
        assert digest(engine) == before

        with engine.connect() as conn:
            assert (
                conn.execute(text("SELECT count(*) FROM assessments")).scalar_one() == 1
            )
            assert (
                conn.execute(text("SELECT count(*) FROM exam_versions")).scalar_one()
                == 0
            )
            assert (
                conn.execute(text("SELECT count(*) FROM version_items")).scalar_one()
                == 0
            )


def test_roles_tenant_scope_and_csrf_are_enforced(scenario) -> None:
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
        first = make_question(teacher, csrf, ids["north"], ids["math"])
        created = create_assessment(teacher, csrf, ids["north"], ids["math"])
        assessment_id = created["id"]
        version = create_version(
            teacher,
            csrf,
            ids["north"],
            assessment_id,
            [
                {
                    "question_version_id": first["version_id"],
                    "position": 0,
                    "max_points": "2.50",
                }
            ],
        )
        path = assessments(ids["north"])

        for actor, token in ((admin, admin_csrf), (director, director_csrf)):
            denied = actor.post(
                path,
                json={"subject_id": str(ids["math"]), "name": "No permitido"},
                headers=headers(token),
            )
            assert denied.status_code == 403
            assert denied.json()["code"] == "permission_denied"
            staged = actor.post(
                f"{path}/{assessment_id}/versions",
                json={
                    "items": [
                        {
                            "question_version_id": first["version_id"],
                            "position": 0,
                            "max_points": "1.00",
                        }
                    ]
                },
                headers=headers(token),
            )
            assert staged.status_code == 403
            assert staged.json()["code"] == "permission_denied"
            assert (
                actor.post(
                    f"{path}/{assessment_id}/versions/1/publish",
                    headers=headers(token),
                ).status_code
                == 403
            )

        for role in ("supervisor", "committee", "curator"):
            outsider = stack.enter_context(TestClient(app, base_url=ORIGIN))
            role_csrf = login(outsider, emails[role], ids["north"])
            for response in (
                outsider.get(path),
                outsider.get(f"{path}/{assessment_id}/versions/1"),
                outsider.post(
                    path,
                    json={"subject_id": str(ids["math"]), "name": "No"},
                    headers=headers(role_csrf),
                ),
                outsider.get(assignments(ids["north"])),
            ):
                assert response.status_code == 403
                assert response.json()["code"] == "permission_denied"

        assert teacher2.get(f"{path}/{assessment_id}/versions/1").status_code == 404
        assert (
            teacher2.post(
                f"{path}/{assessment_id}/versions",
                json={
                    "items": [
                        {
                            "question_version_id": first["version_id"],
                            "position": 0,
                            "max_points": "1.00",
                        }
                    ]
                },
                headers=headers(csrf2),
            ).status_code
            == 404
        )

        foreign_subject = teacher.post(
            path,
            json={"subject_id": str(ids["math_south"]), "name": "Otra"},
            headers=headers(csrf),
        )
        assert foreign_subject.status_code == 404
        assert foreign_subject.json()["code"] == "subject_not_found"

        created_body = {"subject_id": str(ids["math"]), "name": "CSRF"}
        cases = (
            ({"X-CSRF-Token": csrf}, "invalid_origin"),
            (
                {"Origin": "https://other.example.test", "X-CSRF-Token": csrf},
                "invalid_origin",
            ),
            ({"Origin": None, "X-CSRF-Token": csrf}, "invalid_origin"),
            ({"Origin": ORIGIN}, "invalid_csrf"),
            ({"Origin": ORIGIN, "X-CSRF-Token": ""}, "invalid_csrf"),
            ({"Origin": ORIGIN, "X-CSRF-Token": "x" * 64}, "invalid_csrf"),
        )
        for header, code in cases:
            supplied = {
                key: value for key, value in header.items() if value is not None
            }
            response = teacher.post(path, json=created_body, headers=supplied)
            assert response.status_code == 403
            assert response.json()["code"] == code
        with engine.connect() as conn:
            assert (
                conn.execute(text("SELECT count(*) FROM assessments")).scalar_one() == 1
            )

        for route in (
            f"{path}/{assessment_id}/versions",
            f"{path}/{assessment_id}/versions/1/publish",
        ):
            for header, code in cases:
                supplied = {
                    key: value for key, value in header.items() if value is not None
                }
                response = teacher.post(
                    route,
                    json={
                        "items": [
                            {
                                "question_version_id": first["version_id"],
                                "position": 0,
                                "max_points": "1.00",
                            }
                        ]
                    },
                    headers=supplied,
                )
                assert response.status_code == 403
                assert response.json()["code"] == code

        assert publish(teacher, csrf, ids["north"], assessment_id, 1).status_code == 200

        foreign_routes = (
            (south, south_csrf, "get", path, None),
            (south, south_csrf, "get", f"{path}/{assessment_id}/versions/1", None),
            (south, south_csrf, "get", assignments(ids["north"]), None),
        )
        for actor, token, method, route, body in foreign_routes:
            response = actor.request(method, route, json=body, headers=headers(token))
            assert response.status_code == 404
            assert response.json()["code"] == "tenant_not_found"
        assert teacher.get(f"{path}/{uuid4()}/versions/1").status_code == 404
        assert version["version"] == 1


def test_assignment_codes_windows_policies_and_visibility(scenario) -> None:
    app, ids, emails, engine = scenario
    with ExitStack() as stack:
        teacher = stack.enter_context(TestClient(app, base_url=ORIGIN))
        teacher2 = stack.enter_context(TestClient(app, base_url=ORIGIN))
        admin = stack.enter_context(TestClient(app, base_url=ORIGIN))
        director = stack.enter_context(TestClient(app, base_url=ORIGIN))
        csrf = login(teacher, emails["teacher"], ids["north"])
        csrf2 = login(teacher2, emails["teacher2"], ids["north"])
        admin_csrf = login(admin, emails["admin"], ids["north"])
        director_csrf = login(director, emails["director"], ids["north"])
        first = make_question(teacher, csrf, ids["north"], ids["math"])
        second = make_question(teacher, csrf, ids["north"], ids["science"])
        assessment = create_assessment(teacher, csrf, ids["north"], ids["math"])
        create_version(
            teacher,
            csrf,
            ids["north"],
            assessment["id"],
            [
                {
                    "question_version_id": first["version_id"],
                    "position": 0,
                    "max_points": "2.50",
                }
            ],
        )
        assert (
            publish(teacher, csrf, ids["north"], assessment["id"], 1).status_code == 200
        )

        preview = teacher.get(
            f"{assessments(ids['north'])}/{assessment['id']}/versions/1"
        ).json()
        assert preview["status"] == "published"
        with engine.connect() as conn:
            exam_version_id = conn.execute(
                text(
                    "SELECT id FROM exam_versions "
                    "WHERE assessment_id = :assessment AND version = 1"
                ),
                {"assessment": assessment["id"]},
            ).scalar_one()

        created = teacher.post(
            assignments(ids["north"]),
            json={
                "group_id": str(ids["group_teacher"]),
                "exam_version_id": str(exam_version_id),
                **window(),
            },
            headers=headers(csrf),
        )
        assert created.status_code == 201, created.text
        assignment = created.json()
        assert set(assignment) == ASSIGNMENT_FIELDS
        assert assignment["group_id"] == str(ids["group_teacher"])
        assert assignment["exam_version_id"] == str(exam_version_id)
        assert assignment["version"] == 1
        assert assignment["duration_seconds"] == 3600
        assert assignment["max_attempts"] == 2
        assert assignment["policy"] == {"order": "fixed", "feedback": "score"}
        assert fullmatch(r"^[A-Z0-9]{8}$", assignment["code"])
        starts = datetime.fromisoformat(assignment["starts_at"])
        ends = datetime.fromisoformat(assignment["ends_at"])
        assert starts.tzinfo is not None
        assert starts < ends

        second_assignment = teacher.post(
            assignments(ids["north"]),
            json={
                "group_id": str(ids["group_teacher"]),
                "exam_version_id": str(exam_version_id),
                **window(
                    policy={"order": "random", "feedback": "none"},
                    max_attempts=5,
                ),
            },
            headers=headers(csrf),
        )
        assert second_assignment.status_code == 201, second_assignment.text
        assert second_assignment.json()["code"] != assignment["code"]
        assert second_assignment.json()["policy"] == {
            "order": "random",
            "feedback": "none",
        }

        own = teacher.get(assignments(ids["north"]))
        assert own.status_code == 200
        assert {row["id"] for row in own.json()} == {
            assignment["id"],
            second_assignment.json()["id"],
        }
        assert all(set(row) == ASSIGNMENT_FIELDS for row in own.json())
        assert teacher2.get(assignments(ids["north"])).json() == []
        assert (
            teacher2.get(f"{assignments(ids['north'])}/{assignment['id']}").status_code
            == 404
        )
        for actor, token in ((admin, admin_csrf), (director, director_csrf)):
            listing = actor.get(assignments(ids["north"]))
            assert listing.status_code == 200
            assert len(listing.json()) == 2
            detail = actor.get(f"{assignments(ids['north'])}/{assignment['id']}")
            assert detail.status_code == 200
            assert detail.json() == assignment
        assert teacher.get(f"{assignments(ids['north'])}/{uuid4()}").status_code == 404

        draft = create_version(
            teacher,
            csrf,
            ids["north"],
            assessment["id"],
            [
                {
                    "question_version_id": first["version_id"],
                    "position": 0,
                    "max_points": "1.00",
                }
            ],
        )
        with engine.connect() as conn:
            draft_id = conn.execute(
                text(
                    "SELECT id FROM exam_versions "
                    "WHERE assessment_id = :assessment AND version = 2"
                ),
                {"assessment": assessment["id"]},
            ).scalar_one()
        before = digest(engine)
        same_instant = datetime.now(timezone.utc) + timedelta(days=1)

        invalid = (
            (
                {
                    "group_id": str(ids["group_teacher"]),
                    "exam_version_id": str(draft_id),
                    **window(),
                },
                422,
                "invalid_assignment",
            ),
            (
                {
                    "group_id": str(ids["group_teacher"]),
                    "exam_version_id": str(exam_version_id),
                    "starts_at": same_instant.isoformat(),
                    "ends_at": same_instant.isoformat(),
                    "duration_seconds": 3600,
                    "max_attempts": 2,
                    "policy": {"order": "fixed", "feedback": "score"},
                },
                422,
                "invalid_assignment",
            ),
            (
                {
                    "group_id": str(ids["group_teacher"]),
                    "exam_version_id": str(exam_version_id),
                    **window(duration_seconds=59),
                },
                422,
                "invalid_assignment",
            ),
            (
                {
                    "group_id": str(ids["group_teacher"]),
                    "exam_version_id": str(exam_version_id),
                    **window(duration_seconds=86401),
                },
                422,
                "invalid_assignment",
            ),
            (
                {
                    "group_id": str(ids["group_teacher"]),
                    "exam_version_id": str(exam_version_id),
                    **window(duration_seconds=7201),
                },
                422,
                "invalid_assignment",
            ),
            (
                {
                    "group_id": str(ids["group_teacher"]),
                    "exam_version_id": str(exam_version_id),
                    **window(max_attempts=0),
                },
                422,
                "invalid_assignment",
            ),
            (
                {
                    "group_id": str(ids["group_teacher"]),
                    "exam_version_id": str(exam_version_id),
                    **window(max_attempts=11),
                },
                422,
                "invalid_assignment",
            ),
            (
                {
                    "group_id": str(ids["group_teacher"]),
                    "exam_version_id": str(exam_version_id),
                    **window(policy={"order": "sorted", "feedback": "score"}),
                },
                422,
                "invalid_assignment",
            ),
            (
                {
                    "group_id": str(ids["group_teacher"]),
                    "exam_version_id": str(exam_version_id),
                    **window(policy={"order": "fixed", "feedback": "all"}),
                },
                422,
                "invalid_assignment",
            ),
            (
                {
                    "group_id": str(ids["group_teacher"]),
                    "exam_version_id": str(exam_version_id),
                    **window(policy={"order": "fixed"}),
                },
                422,
                "invalid_assignment",
            ),
            (
                {
                    "group_id": str(ids["group_teacher2"]),
                    "exam_version_id": str(exam_version_id),
                    **window(),
                },
                404,
                "group_not_found",
            ),
            (
                {
                    "group_id": str(ids["group_teacher"]),
                    "exam_version_id": str(uuid4()),
                    **window(),
                },
                404,
                "exam_version_not_found",
            ),
        )
        for payload, status, code in invalid:
            response = teacher.post(
                assignments(ids["north"]),
                json=payload,
                headers=headers(csrf),
            )
            assert response.status_code == status, (payload, response.text)
            assert response.json()["code"] == code, payload
        assert digest(engine) == before
        assert draft["version"] == 2

        other_assessment = create_assessment(
            teacher2, csrf2, ids["north"], ids["science"], "Del segundo docente"
        )
        other_version = create_version(
            teacher2,
            csrf2,
            ids["north"],
            other_assessment["id"],
            [
                {
                    "question_version_id": second["version_id"],
                    "position": 0,
                    "max_points": "2.00",
                }
            ],
        )
        assert (
            publish(
                teacher2, csrf2, ids["north"], other_assessment["id"], 1
            ).status_code
            == 200
        )
        with engine.connect() as conn:
            other_version_id = conn.execute(
                text(
                    "SELECT id FROM exam_versions "
                    "WHERE assessment_id = :assessment AND version = 1"
                ),
                {"assessment": other_assessment["id"]},
            ).scalar_one()
        foreign = teacher.post(
            assignments(ids["north"]),
            json={
                "group_id": str(ids["group_teacher"]),
                "exam_version_id": str(other_version_id),
                **window(),
            },
            headers=headers(csrf),
        )
        assert foreign.status_code == 404
        assert foreign.json()["code"] == "exam_version_not_found"
        assert other_version["version"] == 1


def test_admin_and_director_summaries_never_expose_answers(scenario) -> None:
    app, ids, emails, engine = scenario
    with ExitStack() as stack:
        teacher = stack.enter_context(TestClient(app, base_url=ORIGIN))
        teacher2 = stack.enter_context(TestClient(app, base_url=ORIGIN))
        admin = stack.enter_context(TestClient(app, base_url=ORIGIN))
        director = stack.enter_context(TestClient(app, base_url=ORIGIN))
        csrf = login(teacher, emails["teacher"], ids["north"])
        csrf2 = login(teacher2, emails["teacher2"], ids["north"])
        login(admin, emails["admin"], ids["north"])
        login(director, emails["director"], ids["north"])
        first = make_question(teacher, csrf, ids["north"], ids["math"])
        second = make_question(teacher2, csrf2, ids["north"], ids["science"])
        own = create_assessment(teacher, csrf, ids["north"], ids["math"], "Propia")
        other = create_assessment(
            teacher2, csrf2, ids["north"], ids["science"], "Ajena"
        )
        create_version(
            teacher,
            csrf,
            ids["north"],
            own["id"],
            [
                {
                    "question_version_id": first["version_id"],
                    "position": 0,
                    "max_points": "2.50",
                }
            ],
        )
        create_version(
            teacher2,
            csrf2,
            ids["north"],
            other["id"],
            [
                {
                    "question_version_id": second["version_id"],
                    "position": 0,
                    "max_points": "2.50",
                }
            ],
        )
        path = assessments(ids["north"])
        assert [row["id"] for row in teacher.get(path).json()] == [own["id"]]
        assert teacher2.get(path).json()[0]["id"] == other["id"]
        for actor in (admin, director):
            listing = actor.get(path)
            assert listing.status_code == 200
            assert {row["id"] for row in listing.json()} == {
                own["id"],
                other["id"],
            }
            assert all(set(row) == SUMMARY_FIELDS for row in listing.json())
            assert all(row["latest_version"] == 1 for row in listing.json())
            assert all(row["latest_status"] == "draft" for row in listing.json())
            assert "answer_key" not in listing.text
            assert "correct" not in listing.text
            for assessment_id in (own["id"], other["id"]):
                preview = actor.get(f"{path}/{assessment_id}/versions/1")
                assert preview.status_code == 200
                assert "answer_key" not in preview.text
                assert "correct" not in preview.text
        assert [row["id"] for row in teacher.get(path).json()] == [own["id"]]


def test_teacher_reuses_colleague_question_without_key_leak(scenario) -> None:
    app, ids, emails, _ = scenario
    with (
        TestClient(app, base_url=ORIGIN) as teacher,
        TestClient(app, base_url=ORIGIN) as teacher2,
    ):
        csrf = login(teacher, emails["teacher"], ids["north"])
        csrf2 = login(teacher2, emails["teacher2"], ids["north"])
        shared = make_question(
            teacher, csrf, ids["north"], ids["math"], "2.50", "Shared stem"
        )
        own = create_assessment(
            teacher2, csrf2, ids["north"], ids["science"], "Shared question"
        )
        created = create_version(
            teacher2,
            csrf2,
            ids["north"],
            own["id"],
            [
                {
                    "question_version_id": shared["version_id"],
                    "position": 0,
                    "max_points": "2.50",
                }
            ],
        )
        assert created["items"][0]["stem"] == "Shared stem"
        assert "answer_key" not in str(created) and "correct" not in str(created)


def test_assignment_boundaries_and_cross_tenant_version(scenario) -> None:
    app, ids, emails, engine = scenario
    with TestClient(app, base_url=ORIGIN) as teacher:
        csrf = login(teacher, emails["teacher"], ids["north"])
        question = make_question(teacher, csrf, ids["north"], ids["math"])
        assessment = create_assessment(teacher, csrf, ids["north"], ids["math"])
        create_version(
            teacher,
            csrf,
            ids["north"],
            assessment["id"],
            [
                {
                    "question_version_id": question["version_id"],
                    "position": 0,
                    "max_points": "2.50",
                }
            ],
        )
        assert (
            publish(teacher, csrf, ids["north"], assessment["id"], 1).status_code == 200
        )
        with engine.connect() as conn:
            exam_version_id = conn.execute(
                text(
                    "SELECT id FROM exam_versions "
                    "WHERE assessment_id = :assessment AND version = 1"
                ),
                {"assessment": assessment["id"]},
            ).scalar_one()

        start = datetime.now(timezone.utc) + timedelta(days=1)
        for duration, attempts, span in (
            (60, 1, timedelta(hours=1)),
            (86400, 10, timedelta(days=1)),
        ):
            response = teacher.post(
                assignments(ids["north"]),
                json={
                    "group_id": str(ids["group_teacher"]),
                    "exam_version_id": str(exam_version_id),
                    "starts_at": start.isoformat(),
                    "ends_at": (start + span).isoformat(),
                    "duration_seconds": duration,
                    "max_attempts": attempts,
                    "policy": {"order": "random", "feedback": "none"},
                },
                headers=headers(csrf),
            )
            assert response.status_code == 201, response.text

        south_assessment, south_version = uuid4(), uuid4()
        with engine.begin() as conn:
            conn.execute(
                text(
                    "INSERT INTO assessments "
                    "(id, tenant_id, subject_id, owner_user_id, name) "
                    "VALUES (:id, :tenant, :subject, :owner, 'South')"
                ),
                {
                    "id": south_assessment,
                    "tenant": ids["south"],
                    "subject": ids["math_south"],
                    "owner": ids["south_admin"],
                },
            )
            conn.execute(
                text(
                    "INSERT INTO exam_versions "
                    "(id, tenant_id, assessment_id, version, status, blueprint, "
                    "feedback_policy, published_at) "
                    "VALUES (:id, :tenant, :assessment, 1, 'published', '{}', '{}', now())"
                ),
                {
                    "id": south_version,
                    "tenant": ids["south"],
                    "assessment": south_assessment,
                },
            )
        foreign = teacher.post(
            assignments(ids["north"]),
            json={
                "group_id": str(ids["group_teacher"]),
                "exam_version_id": str(south_version),
                **window(),
            },
            headers=headers(csrf),
        )
        assert foreign.status_code == 404
        assert foreign.json()["code"] == "exam_version_not_found"


def test_max_points_precision_and_duplicate_question_rejected(scenario) -> None:
    app, ids, emails, engine = scenario
    with TestClient(app, base_url=ORIGIN) as teacher:
        csrf = login(teacher, emails["teacher"], ids["north"])
        first = make_question(teacher, csrf, ids["north"], ids["math"])
        assessment = create_assessment(teacher, csrf, ids["north"], ids["math"])
        target = f"{assessments(ids['north'])}/{assessment['id']}/versions"
        base = {
            "question_version_id": first["version_id"],
            "position": 0,
            "max_points": "2.50",
        }
        for items in (
            [base | {"max_points": "2.505"}],
            [base, base | {"position": 1}],
        ):
            response = teacher.post(
                target, json={"items": items}, headers=headers(csrf)
            )
            assert response.status_code == 422, response.text
        with engine.connect() as conn:
            assert (
                conn.execute(text("SELECT count(*) FROM exam_versions")).scalar_one()
                == 0
            )


def test_version_view_exposes_exam_version_id_for_assignments(scenario) -> None:
    app, ids, emails, engine = scenario
    with TestClient(app, base_url=ORIGIN) as teacher:
        csrf = login(teacher, emails["teacher"], ids["north"])
        question = make_question(teacher, csrf, ids["north"], ids["math"])
        assessment = create_assessment(teacher, csrf, ids["north"], ids["math"])
        created = create_version(
            teacher,
            csrf,
            ids["north"],
            assessment["id"],
            [
                {
                    "question_version_id": question["version_id"],
                    "position": 0,
                    "max_points": "2.50",
                }
            ],
        )
        with engine.connect() as conn:
            stored = conn.execute(
                text(
                    "SELECT id FROM exam_versions "
                    "WHERE assessment_id = :assessment AND version = 1"
                ),
                {"assessment": assessment["id"]},
            ).scalar_one()
        assert created["id"] == str(stored)

        published = publish(teacher, csrf, ids["north"], assessment["id"], 1)
        assert published.status_code == 200, published.text
        assert published.json()["id"] == str(stored)

        read = teacher.get(f"{assessments(ids['north'])}/{assessment['id']}/versions/1")
        assert read.status_code == 200, read.text
        assert read.json()["id"] == str(stored)

        assignment = teacher.post(
            assignments(ids["north"]),
            json={
                "group_id": str(ids["group_teacher"]),
                "exam_version_id": created["id"],
                **window(),
            },
            headers=headers(csrf),
        )
        assert assignment.status_code == 201, assignment.text
        assert assignment.json()["exam_version_id"] == created["id"]
        assert "answer_key" not in str(read.json())
