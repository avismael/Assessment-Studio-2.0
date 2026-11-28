from contextlib import ExitStack
from hashlib import sha256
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

SUMMARY_FIELDS = {
    "id",
    "subject_id",
    "type",
    "stem",
    "points",
    "bloom",
    "difficulty",
    "tags",
    "version",
    "created_at",
}
FULL_FIELDS = SUMMARY_FIELDS | {"version_id", "body", "answer_key"}

OPTIONS = [
    {"id": "a", "text": "Uno"},
    {"id": "b", "text": "Dos"},
    {"id": "c", "text": "Tres"},
]
LEFT = [{"id": "l1", "text": "Uno"}, {"id": "l2", "text": "Dos"}]
RIGHT = [{"id": "r1", "text": "One"}, {"id": "r2", "text": "Two"}]

CONTENT = {
    "single_choice": {
        "body": {"options": OPTIONS},
        "answer_key": {"correct": "b"},
    },
    "multiple_choice": {
        "body": {"options": OPTIONS},
        "answer_key": {"correct": ["a", "c"]},
    },
    "true_false": {"body": {}, "answer_key": {"correct": True}},
    "short_answer": {
        "body": {},
        "answer_key": {"accepted": ["uno", "1"], "case_sensitive": False},
    },
    "numeric": {"body": {}, "answer_key": {"value": "-3.5", "tolerance": "0.01"}},
    "fill_blank": {
        "body": {"blanks": [{"id": "b1"}, {"id": "b2", "prompt": "Segundo"}]},
        "answer_key": {
            "blanks": {"b1": ["uno"], "b2": ["dos", "2"]},
            "case_sensitive": True,
        },
        "stem": "Primero {{b1}} y luego {{b2}}.",
    },
    "matching": {
        "body": {"left": LEFT, "right": RIGHT},
        "answer_key": {"pairs": {"l1": "r1", "l2": "r2"}},
    },
    "ordering": {
        "body": {"items": OPTIONS},
        "answer_key": {"order": ["c", "a", "b"]},
    },
}


@pytest.fixture
def scenario():
    url = environ.get("TEST_DATABASE_URL")
    if not url:
        pytest.skip("Set TEST_DATABASE_URL to a disposable PostgreSQL database")

    from app.auth.domain import hash_password
    from app.main import create_app

    schema = f"questions_api_{uuid4().hex}"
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
                    "admin_teacher",
                    "math",
                    "science",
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
                "admin_teacher": "admin.teacher@example.test",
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
                ("admin_teacher", "north", "admin"),
                ("admin_teacher", "north", "teacher"),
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
                    "(gen_random_uuid(), :south, 'MATH', 'Mathematics')"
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


def payload(kind: str, subject_id, **overrides) -> dict:
    return {
        "subject_id": str(subject_id),
        "type": kind,
        "stem": CONTENT[kind].get("stem", "Enunciado sintético"),
        "points": "2.50",
        "bloom": "apply",
        "difficulty": 3,
        "tags": ["algebra", "unidad-1"],
        "body": CONTENT[kind]["body"],
        "answer_key": CONTENT[kind]["answer_key"],
        **overrides,
    }


def bank(tenant_id) -> str:
    return f"{API}/tenants/{tenant_id}/questions"


def digest(engine) -> str:
    with engine.connect() as conn:
        rows = [
            conn.exec_driver_sql(
                f"SELECT to_jsonb(t)::text FROM {table} AS t ORDER BY 1"
            )
            .scalars()
            .all()
            for table in ("questions", "question_versions")
        ]
    return sha256(repr(rows).encode()).hexdigest()


def test_teacher_authors_all_eight_types_and_roles_see_only_what_they_may(
    scenario,
) -> None:
    app, ids, emails, engine = scenario
    with ExitStack() as stack:
        teacher = stack.enter_context(TestClient(app, base_url=ORIGIN))
        teacher2 = stack.enter_context(TestClient(app, base_url=ORIGIN))
        admin = stack.enter_context(TestClient(app, base_url=ORIGIN))
        director = stack.enter_context(TestClient(app, base_url=ORIGIN))
        admin_teacher = stack.enter_context(TestClient(app, base_url=ORIGIN))
        csrf = login(teacher, emails["teacher"], ids["north"])
        csrf2 = login(teacher2, emails["teacher2"], ids["north"])
        admin_csrf = login(admin, emails["admin"], ids["north"])
        director_csrf = login(director, emails["director"], ids["north"])
        dual_csrf = login(admin_teacher, emails["admin_teacher"], ids["north"])
        path = bank(ids["north"])

        created = {}
        for kind in CONTENT:
            response = teacher.post(
                path,
                json=payload(kind, ids["math"]),
                headers=headers(csrf),
            )
            assert response.status_code == 201, (kind, response.text)
            body = response.json()
            assert set(body) == FULL_FIELDS
            assert body["type"] == kind
            assert body["version"] == 1
            assert body["subject_id"] == str(ids["math"])
            assert body["stem"] == payload(kind, ids["math"])["stem"]
            assert body["points"] == "2.50"
            assert body["bloom"] == "apply"
            assert body["difficulty"] == 3
            assert body["tags"] == ["algebra", "unidad-1"]
            assert body["body"] == CONTENT[kind]["body"]
            assert body["answer_key"] == CONTENT[kind]["answer_key"]
            created[kind] = body

        listed = teacher.get(path)
        assert listed.status_code == 200
        summaries = listed.json()
        assert len(summaries) == len(CONTENT)
        assert all(set(summary) == SUMMARY_FIELDS for summary in summaries)
        assert "answer_key" not in listed.text and "correct" not in listed.text
        assert {row["id"] for row in summaries} == {
            row["id"] for row in created.values()
        }
        order = [row["id"] for row in summaries]
        assert [row["id"] for row in teacher.get(path).json()] == order
        for summary in summaries:
            assert summary["version"] == 1
            assert summary["type"] == created[summary["type"]]["type"]

        detail = teacher.get(f"{path}/{created['single_choice']['id']}")
        assert detail.status_code == 200
        assert set(detail.json()) == FULL_FIELDS
        assert detail.json()["answer_key"] == {"correct": "b"}

        non_owner = teacher2.get(f"{path}/{created['single_choice']['id']}")
        assert non_owner.status_code == 404
        assert non_owner.json()["code"] == "question_not_found"
        assert teacher2.get(path).json() == []

        admin_list = admin.get(path)
        assert admin_list.status_code == 200
        assert len(admin_list.json()) == len(CONTENT)
        assert all(set(row) == SUMMARY_FIELDS for row in admin_list.json())
        assert "correct" not in admin_list.text
        admin_detail = admin.get(f"{path}/{created['single_choice']['id']}")
        director_detail = director.get(f"{path}/{created['single_choice']['id']}")
        for response in (admin_detail, director_detail):
            assert response.status_code == 200
            assert set(response.json()) == SUMMARY_FIELDS
            assert "answer_key" not in response.json()
            assert "body" not in response.json()
        assert "correct" not in admin_detail.text + director_detail.text
        assert len(director.get(path).json()) == len(CONTENT)

        roles = admin_teacher.get(f"{API}/tenants/{ids['north']}/permissions").json()
        assert set(roles["roles"]) == {"admin", "teacher"}
        owned = admin_teacher.post(
            path,
            json=payload("true_false", ids["math"]),
            headers=headers(dual_csrf),
        )
        assert owned.status_code == 201
        dual_detail = admin_teacher.get(f"{path}/{owned.json()['id']}")
        assert dual_detail.status_code == 200
        assert set(dual_detail.json()) == SUMMARY_FIELDS
        assert "answer_key" not in dual_detail.json()
        assert "correct" not in dual_detail.text
        assert len(admin_teacher.get(path).json()) == len(CONTENT) + 1

        mixed = teacher.post(
            path,
            json=payload("true_false", ids["math"]),
            headers=headers(csrf),
        )
        assert mixed.status_code == 201
        teacher2_created = teacher2.post(
            path,
            json=payload("true_false", ids["math"], stem="Del segundo docente"),
            headers=headers(csrf2),
        )
        assert teacher2_created.status_code == 201
        assert len(teacher2.get(path).json()) == 1
        assert teacher2_created.json()["stem"] == "Del segundo docente"

        for actor, actor_csrf in ((admin, admin_csrf), (director, director_csrf)):
            denied = actor.post(
                path,
                json=payload("true_false", ids["math"]),
                headers=headers(actor_csrf),
            )
            assert denied.status_code == 403
            assert denied.json()["code"] == "permission_denied"

        for role in ("supervisor", "committee", "curator"):
            outsider = stack.enter_context(TestClient(app, base_url=ORIGIN))
            role_csrf = login(outsider, emails[role], ids["north"])
            assert outsider.get(path).status_code == 403
            assert outsider.get(path).json()["code"] == "permission_denied"
            assert (
                outsider.get(f"{path}/{created['single_choice']['id']}").status_code
                == 403
            )
            denied_write = outsider.post(
                path,
                json=payload("true_false", ids["math"]),
                headers=headers(role_csrf),
            )
            assert denied_write.status_code == 403

        with engine.connect() as conn:
            assert (
                conn.execute(text("SELECT count(*) FROM questions")).scalar_one()
                == len(CONTENT) + 3
            )
            assert (
                conn.execute(
                    text("SELECT count(*) FROM question_versions")
                ).scalar_one()
                == len(CONTENT) + 3
            )


def test_list_filters_are_exact_and_ordered(scenario) -> None:
    app, ids, emails, engine = scenario
    with TestClient(app, base_url=ORIGIN) as teacher:
        csrf = login(teacher, emails["teacher"], ids["north"])
        path = bank(ids["north"])
        created = []
        for kind, subject, bloom, difficulty, tags in (
            ("single_choice", "math", "remember", 1, ["algebra"]),
            ("ordering", "math", "apply", 2, ["algebra", "unit-1"]),
            ("true_false", "science", "evaluate", 5, ["geometry"]),
            ("short_answer", "math", "understand", 3, ["algebra-2"]),
        ):
            response = teacher.post(
                path,
                json=payload(
                    kind,
                    ids[subject],
                    bloom=bloom,
                    difficulty=difficulty,
                    tags=tags,
                ),
                headers=headers(csrf),
            )
            assert response.status_code == 201, response.text
            created.append(response.json())

        def listed(**params) -> list[str]:
            response = teacher.get(path, params=params)
            assert response.status_code == 200, response.text
            return [row["id"] for row in response.json()]

        assert len(listed()) == 4
        assert listed() == listed()
        assert len(listed(subject_id=str(ids["math"]))) == 3
        assert len(listed(subject_id=str(ids["science"]))) == 1
        assert listed(type="ordering") == [created[1]["id"]]
        assert listed(bloom="evaluate") == [created[2]["id"]]
        assert listed(difficulty=3) == [created[3]["id"]]
        assert listed(tag="algebra") == [created[0]["id"], created[1]["id"]]
        assert listed(tag="algebra-2") == [created[3]["id"]]
        assert listed(tag="algeb") == []
        assert listed(type="open_question") == []
        assert listed(
            subject_id=str(ids["math"]), tag="algebra", difficulty=2, type="ordering"
        ) == [created[1]["id"]]
        assert listed(difficulty=0) == []
        assert listed(difficulty=6) == []
        assert len(listed(tag="")) == 4

        with engine.connect() as conn:
            assert (
                conn.execute(text("SELECT count(*) FROM questions")).scalar_one() == 4
            )


def test_new_version_appends_without_mutating_the_previous_one(scenario) -> None:
    app, ids, emails, engine = scenario
    with ExitStack() as stack:
        teacher = stack.enter_context(TestClient(app, base_url=ORIGIN))
        teacher2 = stack.enter_context(TestClient(app, base_url=ORIGIN))
        admin = stack.enter_context(TestClient(app, base_url=ORIGIN))
        csrf = login(teacher, emails["teacher"], ids["north"])
        csrf2 = login(teacher2, emails["teacher2"], ids["north"])
        admin_csrf = login(admin, emails["admin"], ids["north"])
        path = bank(ids["north"])
        created = teacher.post(
            path, json=payload("single_choice", ids["math"]), headers=headers(csrf)
        ).json()
        question_path = f"{path}/{created['id']}"
        original = teacher.get(f"{question_path}/versions/1")
        assert original.status_code == 200

        with engine.connect() as conn:
            original_row = conn.execute(
                text(
                    "SELECT to_jsonb(v)::text FROM question_versions AS v "
                    "WHERE question_id = :question AND version = 1"
                ),
                {"question": created["id"]},
            ).scalar_one()

        changed = payload(
            "multiple_choice",
            ids["math"],
            stem="Enunciado corregido",
            points="7.25",
            bloom="analyze",
            difficulty=5,
            tags=["geometria"],
        )
        second = teacher.post(
            f"{question_path}/versions", json=changed, headers=headers(csrf)
        )
        assert second.status_code == 201, second.text
        version_two = second.json()
        assert set(version_two) == FULL_FIELDS
        assert version_two["id"] == created["id"]
        assert version_two["version"] == 2
        assert version_two["version_id"] != created["version_id"]
        assert version_two["subject_id"] == str(ids["math"])
        assert version_two["stem"] == "Enunciado corregido"
        assert version_two["type"] == "multiple_choice"
        assert version_two["points"] == "7.25"
        assert version_two["answer_key"] == {"correct": ["a", "c"]}

        moved = teacher.post(
            f"{question_path}/versions",
            json=changed | {"subject_id": str(ids["science"])},
            headers=headers(csrf),
        )
        assert moved.status_code == 422
        assert moved.json()["code"] == "invalid_question"

        again = teacher.get(f"{question_path}/versions/1")
        assert again.json() == original.json()
        with engine.connect() as conn:
            row_now = conn.execute(
                text(
                    "SELECT to_jsonb(v)::text FROM question_versions AS v "
                    "WHERE question_id = :question AND version = 1"
                ),
                {"question": created["id"]},
            ).scalar_one()
            assert (
                conn.execute(
                    text("SELECT count(*) FROM questions WHERE id = :id"),
                    {"id": created["id"]},
                ).scalar_one()
                == 1
            )
            assert (
                conn.execute(
                    text(
                        "SELECT count(*) FROM question_versions WHERE question_id = :id"
                    ),
                    {"id": created["id"]},
                ).scalar_one()
                == 2
            )
        assert row_now == original_row

        summaries = teacher.get(path).json()
        assert [(row["id"], row["version"]) for row in summaries] == [
            (created["id"], 2)
        ]
        assert summaries[0]["stem"] == "Enunciado corregido"
        detail = teacher.get(question_path).json()
        assert detail["version"] == 2
        assert detail["answer_key"] == {"correct": ["a", "c"]}

        summary_two = admin.get(f"{question_path}/versions/2")
        assert summary_two.status_code == 200
        assert set(summary_two.json()) == SUMMARY_FIELDS
        assert "answer_key" not in summary_two.json()
        assert summary_two.json()["version"] == 2

        assert (
            teacher2.post(
                f"{question_path}/versions", json=changed, headers=headers(csrf2)
            ).status_code
            == 404
        )
        assert (
            teacher.post(
                f"{path}/{uuid4()}/versions", json=changed, headers=headers(csrf)
            ).status_code
            == 404
        )
        assert teacher.get(f"{question_path}/versions/3").status_code == 404
        assert (
            admin.post(
                f"{question_path}/versions", json=changed, headers=headers(admin_csrf)
            ).status_code
            == 403
        )
        assert (
            teacher.patch(
                question_path,
                json={"stem": "No permitido"},
                headers=headers(csrf),
            ).status_code
            == 405
        )
        with engine.connect() as conn:
            assert (
                conn.execute(
                    text(
                        "SELECT count(*) FROM question_versions WHERE question_id = :id"
                    ),
                    {"id": created["id"]},
                ).scalar_one()
                == 2
            )


def test_writes_require_exact_origin_and_session_csrf(scenario) -> None:
    app, ids, emails, engine = scenario
    with TestClient(app, base_url=ORIGIN) as teacher:
        csrf = login(teacher, emails["teacher"], ids["north"])
        path = bank(ids["north"])
        body = payload("true_false", ids["math"])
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
            headers_ = {
                key: value for key, value in header.items() if value is not None
            }
            created = teacher.post(path, json=body, headers=headers_)
            assert created.status_code == 403
            assert created.json()["code"] == code
        valid = teacher.post(path, json=body, headers=headers(csrf))
        assert valid.status_code == 201
        question_path = f"{path}/{valid.json()['id']}"
        staged = payload("single_choice", ids["math"])
        for header, code in cases:
            headers_ = {
                key: value for key, value in header.items() if value is not None
            }
            changed = teacher.post(
                f"{question_path}/versions", json=staged, headers=headers_
            )
            assert changed.status_code == 403
            assert changed.json()["code"] == code
        assert teacher.get(f"{question_path}/versions/2").status_code == 404
        with engine.connect() as conn:
            assert (
                conn.execute(text("SELECT count(*) FROM questions")).scalar_one() == 1
            )
            assert (
                conn.execute(
                    text("SELECT count(*) FROM question_versions")
                ).scalar_one()
                == 1
            )


def test_validation_rejects_bad_content_and_never_writes_partial_rows(
    scenario,
) -> None:
    app, ids, emails, engine = scenario
    invalid = {
        "single_choice": {"answer_key": {"correct": "z"}},
        "multiple_choice": {"answer_key": {"correct": ["a"]}},
        "true_false": {"body": {"extra": True}},
        "short_answer": {
            "answer_key": {"accepted": [], "case_sensitive": False},
        },
        "numeric": {"answer_key": {"value": "1,5", "tolerance": "0"}},
        "fill_blank": {"stem": "Sin marcador"},
        "matching": {"answer_key": {"pairs": {"l1": "r1", "l2": "r1"}}},
        "ordering": {"answer_key": {"order": ["c", "a"]}},
    }
    with TestClient(app, base_url=ORIGIN) as teacher:
        csrf = login(teacher, emails["teacher"], ids["north"])
        path = bank(ids["north"])
        assert (
            teacher.post(
                path, json=payload("true_false", ids["math"]), headers=headers(csrf)
            ).status_code
            == 201
        )
        before = digest(engine)
        for kind, changes in invalid.items():
            response = teacher.post(
                path,
                json=payload(kind, ids["math"], **changes),
                headers=headers(csrf),
            )
            assert response.status_code == 422, (kind, response.text)
            assert response.json()["code"] == "invalid_question"
        for changes in (
            {"points": "0"},
            {"points": "100.01"},
            {"points": "1.234"},
            {"points": "abc"},
            {"bloom": "Remember"},
            {"difficulty": 0},
            {"difficulty": 6},
            {"tags": ["x"] * 11},
            {"tags": ["same", "same"]},
            {"tags": ["x" * 33]},
            {"stem": " "},
            {"stem": "x" * 2001},
            {"type": "open_question"},
            {"tenant_id": str(ids["north"])},
            {"owner_user_id": str(ids["teacher"])},
        ):
            response = teacher.post(
                path,
                json=payload("true_false", ids["math"], **changes),
                headers=headers(csrf),
            )
            assert response.status_code == 422, changes
            assert response.json()["code"] in {"invalid_question", "invalid_request"}
        assert digest(engine) == before
        assert (
            teacher.post(
                path,
                json=payload("true_false", ids["science"]) | {"answer_key": {}},
                headers=headers(csrf),
            ).json()["code"]
            == "invalid_question"
        )
        assert (
            teacher.post(
                f"{path}/{uuid4()}/versions",
                json=payload("true_false", ids["math"]),
                headers=headers(csrf),
            ).status_code
            == 404
        )
        assert digest(engine) == before
        with engine.connect() as conn:
            assert (
                conn.execute(text("SELECT count(*) FROM questions")).scalar_one() == 1
            )
            assert (
                conn.execute(
                    text("SELECT count(*) FROM question_versions")
                ).scalar_one()
                == 1
            )


def test_cross_tenant_subjects_questions_and_paths_are_not_visible(
    scenario,
) -> None:
    app, ids, emails, engine = scenario
    with ExitStack() as stack:
        teacher = stack.enter_context(TestClient(app, base_url=ORIGIN))
        south = stack.enter_context(TestClient(app, base_url=ORIGIN))
        csrf = login(teacher, emails["teacher"], ids["north"])
        login(south, emails["south_admin"], ids["south"])
        path = bank(ids["north"])
        foreign_subject = teacher.post(
            path,
            json=payload("true_false", uuid4()),
            headers=headers(csrf),
        )
        assert foreign_subject.status_code == 404
        assert foreign_subject.json()["code"] == "subject_not_found"

        with engine.connect() as conn:
            south_subject = conn.execute(
                text("SELECT id FROM subjects WHERE tenant_id = :tenant"),
                {"tenant": ids["south"]},
            ).scalar_one()
        cross_subject = teacher.post(
            path,
            json=payload("true_false", south_subject),
            headers=headers(csrf),
        )
        assert cross_subject.status_code == 404
        assert cross_subject.json()["code"] == "subject_not_found"

        created = teacher.post(
            path, json=payload("true_false", ids["math"]), headers=headers(csrf)
        )
        assert created.status_code == 201
        question_id = created.json()["id"]

        foreign_list = south.get(path)
        foreign_detail = south.get(f"{path}/{question_id}")
        unknown_path = south.get(bank(uuid4()))
        for response in (foreign_list, foreign_detail, unknown_path):
            assert response.status_code == 404
            assert response.json()["code"] == "tenant_not_found"

        south_question = uuid4()
        with engine.begin() as conn:
            conn.execute(
                text(
                    "INSERT INTO questions (id, tenant_id, subject_id, owner_user_id) "
                    "VALUES (:id, :tenant, :subject, :owner)"
                ),
                {
                    "id": south_question,
                    "tenant": ids["south"],
                    "subject": south_subject,
                    "owner": ids["south_admin"],
                },
            )
            conn.execute(
                text(
                    "INSERT INTO question_versions "
                    "(id, tenant_id, question_id, version, type, stem, body, "
                    "answer_key, points, bloom, difficulty, tags) VALUES "
                    "(gen_random_uuid(), :tenant, :question, 1, 'true_false', "
                    "'Sur', '{}', '{}', 1, 'remember', 1, '[]')"
                ),
                {"tenant": ids["south"], "question": south_question},
            )
        hidden = teacher.get(f"{path}/{south_question}")
        assert hidden.status_code == 404
        assert hidden.json()["code"] == "question_not_found"
        assert teacher.get(f"{path}/{uuid4()}").status_code == 404
        assert teacher.get(f"{path}/{question_id}/versions/99").status_code == 404


def test_api_rejects_wrong_typed_difficulty_without_writing(scenario) -> None:
    app, ids, emails, engine = scenario
    with TestClient(app, base_url=ORIGIN) as teacher:
        csrf = login(teacher, emails["teacher"], ids["north"])
        path = bank(ids["north"])
        assert (
            teacher.post(
                path,
                json=payload("true_false", ids["math"]),
                headers=headers(csrf),
            ).status_code
            == 201
        )
        before = digest(engine)
        for value in (True, "3", 3.0):
            response = teacher.post(
                path,
                json=payload("true_false", ids["math"], difficulty=value),
                headers=headers(csrf),
            )
            assert response.status_code == 422, (value, response.text)
            assert response.json()["code"] in {
                "invalid_question",
                "invalid_request",
            }
        assert digest(engine) == before


def test_points_are_canonical_two_decimals_and_reject_exponent(scenario) -> None:
    app, ids, emails, _ = scenario
    with TestClient(app, base_url=ORIGIN) as teacher:
        csrf = login(teacher, emails["teacher"], ids["north"])
        path = bank(ids["north"])
        created = teacher.post(
            path,
            json=payload("true_false", ids["math"], points="2.5"),
            headers=headers(csrf),
        )
        assert created.status_code == 201
        assert created.json()["points"] == "2.50"
        detail = teacher.get(f"{path}/{created.json()['id']}")
        assert detail.status_code == 200
        assert detail.json()["points"] == "2.50"
        for value in ("1e2", "1E2", True):
            rejected = teacher.post(
                path,
                json=payload("true_false", ids["math"], points=value),
                headers=headers(csrf),
            )
            assert rejected.status_code == 422, (value, rejected.text)
