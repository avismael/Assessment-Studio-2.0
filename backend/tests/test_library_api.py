from contextlib import ExitStack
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

OPTIONS = [
    {"id": "a", "text": "San Salvador"},
    {"id": "b", "text": "Otra ciudad"},
]


@pytest.fixture
def scenario():
    url = environ.get("TEST_DATABASE_URL")
    if not url:
        pytest.skip("Set TEST_DATABASE_URL to a disposable PostgreSQL database")

    from app.auth.domain import hash_password
    from app.main import create_app

    schema = f"library_api_{uuid4().hex}"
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
            for key, role in (
                ("admin", "admin"),
                ("teacher", "teacher"),
                ("teacher2", "teacher"),
                ("director", "director"),
                ("supervisor", "supervisor"),
                ("committee", "committee"),
                ("curator", "curator"),
            ):
                conn.execute(
                    text(
                        "INSERT INTO memberships (id, tenant_id, user_id, role) "
                        "VALUES (gen_random_uuid(), :tenant, :user, :role)"
                    ),
                    {"tenant": ids["north"], "user": ids[key], "role": role},
                )
            conn.execute(
                text(
                    "INSERT INTO memberships (id, tenant_id, user_id, role) "
                    "VALUES (gen_random_uuid(), :south, :user, 'admin')"
                ),
                {"south": ids["south"], "user": ids["south_admin"]},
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


def library_path(tenant_id) -> str:
    return f"{API}/tenants/{tenant_id}/library"


def item_payload(subject_id, **overrides) -> dict:
    return {
        "subject_id": str(subject_id),
        "type": "single_choice",
        "stem": "¿Cuál es la capital de El Salvador?",
        "body": {"options": OPTIONS},
        "answer_key": {"correct": "a"},
        "points": "2.50",
        "bloom": "remember",
        "difficulty": 2,
        "tags": ["geografía", "capital"],
        "license": "CC-BY-4.0",
        "alt_text": "Mapa de El Salvador",
        "source": "Banco sintético",
        **overrides,
    }


def create_item(client, csrf, tenant_id, subject_id, **overrides) -> dict:
    response = client.post(
        library_path(tenant_id),
        json=item_payload(subject_id, **overrides),
        headers=headers(csrf),
    )
    assert response.status_code == 201, response.text
    return response.json()


def test_library_transitions_are_owner_then_curator(scenario) -> None:
    app, ids, emails, engine = scenario
    with ExitStack() as stack:
        teacher = stack.enter_context(TestClient(app, base_url=ORIGIN))
        teacher2 = stack.enter_context(TestClient(app, base_url=ORIGIN))
        curator = stack.enter_context(TestClient(app, base_url=ORIGIN))
        csrf = login(teacher, emails["teacher"], ids["north"])
        csrf2 = login(teacher2, emails["teacher2"], ids["north"])
        curator_csrf = login(curator, emails["curator"], ids["north"])
        path = library_path(ids["north"])

        item = create_item(teacher, csrf, ids["north"], ids["math"])
        assert item["status"] == "draft"
        assert item["answer_key"] == {"correct": "a"}
        assert item["license"] == "CC-BY-4.0"
        assert item["alt_text"] == "Mapa de El Salvador"
        assert item["source"] == "Banco sintético"
        assert item["created_by"] == str(ids["teacher"])
        assert item["reviewed_by"] is None

        edited = teacher.patch(
            f"{path}/{item['id']}",
            json={"stem": "¿Cuál es la capital?"},
            headers=headers(csrf),
        )
        assert edited.status_code == 200, edited.text
        assert edited.json()["stem"] == "¿Cuál es la capital?"

        by_curator = curator.patch(
            f"{path}/{item['id']}",
            json={"license": "CC-BY-SA-4.0"},
            headers=headers(curator_csrf),
        )
        assert by_curator.status_code == 200
        assert by_curator.json()["license"] == "CC-BY-SA-4.0"

        scored = teacher.patch(
            f"{path}/{item['id']}",
            json={"points": "3.75", "tags": ["geografía"]},
            headers=headers(csrf),
        )
        assert scored.status_code == 200, scored.text
        assert scored.json()["points"] == "3.75"
        assert scored.json()["tags"] == ["geografía"]

        assert (
            teacher2.patch(
                f"{path}/{item['id']}",
                json={"stem": "Ajeno"},
                headers=headers(csrf2),
            ).status_code
            == 404
        )

        submitted = teacher.post(f"{path}/{item['id']}/submit", headers=headers(csrf))
        assert submitted.status_code == 200, submitted.text
        assert submitted.json()["status"] == "in_review"
        assert (
            teacher.patch(
                f"{path}/{item['id']}",
                json={"stem": "Tarde"},
                headers=headers(csrf),
            ).status_code
            == 409
        )
        assert (
            teacher.post(
                f"{path}/{item['id']}/submit", headers=headers(csrf)
            ).status_code
            == 409
        )

        denied = teacher.post(
            f"{path}/{item['id']}/approve", json={}, headers=headers(csrf)
        )
        assert denied.status_code == 403
        assert denied.json()["code"] == "permission_denied"

        approved = curator.post(
            f"{path}/{item['id']}/approve",
            json={"note": "Cumple la rúbrica"},
            headers=headers(curator_csrf),
        )
        assert approved.status_code == 200, approved.text
        assert approved.json()["status"] == "approved"
        assert approved.json()["reviewed_by"] == str(ids["curator"])
        assert approved.json()["reviewed_at"] is not None
        assert approved.json()["review_note"] == "Cumple la rúbrica"

        assert (
            curator.post(
                f"{path}/{item['id']}/approve", json={}, headers=headers(curator_csrf)
            ).status_code
            == 409
        )
        assert (
            curator.post(
                f"{path}/{item['id']}/reject",
                json={"note": "No"},
                headers=headers(curator_csrf),
            ).status_code
            == 409
        )

        listed = teacher2.get(path).json()
        assert [row["id"] for row in listed] == [item["id"]]
        assert "answer_key" not in listed[0]

    with engine.connect() as conn:
        assert (
            conn.execute(
                text(
                    "SELECT count(*) FROM audit_events "
                    "WHERE action IN ('library.create', 'library.submit', "
                    "'library.approve')"
                )
            ).scalar_one()
            == 3
        )


def test_reject_requires_curator_and_a_note(scenario) -> None:
    app, ids, emails, engine = scenario
    with ExitStack() as stack:
        teacher = stack.enter_context(TestClient(app, base_url=ORIGIN))
        curator = stack.enter_context(TestClient(app, base_url=ORIGIN))
        csrf = login(teacher, emails["teacher"], ids["north"])
        curator_csrf = login(curator, emails["curator"], ids["north"])
        path = library_path(ids["north"])
        item = create_item(teacher, csrf, ids["north"], ids["math"])
        assert (
            teacher.post(
                f"{path}/{item['id']}/reject",
                json={"note": "No"},
                headers=headers(csrf),
            ).status_code
            == 403
        )
        assert (
            curator.post(
                f"{path}/{item['id']}/reject",
                json={"note": "No"},
                headers=headers(curator_csrf),
            ).status_code
            == 409
        )
        teacher.post(f"{path}/{item['id']}/submit", headers=headers(csrf))
        assert (
            curator.post(
                f"{path}/{item['id']}/reject", json={}, headers=headers(curator_csrf)
            ).status_code
            == 422
        )
        blank_note = curator.post(
            f"{path}/{item['id']}/reject",
            json={"note": "   "},
            headers=headers(curator_csrf),
        )
        assert blank_note.status_code == 422, blank_note.text
        assert blank_note.json()["code"] == "invalid_request"
        with engine.connect() as conn:
            assert (
                conn.execute(
                    text("SELECT status FROM library_items WHERE id = :id"),
                    {"id": item["id"]},
                ).scalar_one()
                == "in_review"
            )
        rejected = curator.post(
            f"{path}/{item['id']}/reject",
            json={"note": "Falta el texto alternativo"},
            headers=headers(curator_csrf),
        )
        assert rejected.status_code == 200, rejected.text
        assert rejected.json()["status"] == "rejected"
        assert rejected.json()["review_note"] == "Falta el texto alternativo"
        assert (
            curator.post(
                f"{path}/{item['id']}/approve", json={}, headers=headers(curator_csrf)
            ).status_code
            == 409
        )
        assert (
            teacher.patch(
                f"{path}/{item['id']}",
                json={"stem": "Otra vez"},
                headers=headers(csrf),
            ).status_code
            == 409
        )


def test_key_visibility_follows_author_and_curator_rules(scenario) -> None:
    app, ids, emails, _ = scenario
    with ExitStack() as stack:
        teacher = stack.enter_context(TestClient(app, base_url=ORIGIN))
        teacher2 = stack.enter_context(TestClient(app, base_url=ORIGIN))
        curator = stack.enter_context(TestClient(app, base_url=ORIGIN))
        admin = stack.enter_context(TestClient(app, base_url=ORIGIN))
        director = stack.enter_context(TestClient(app, base_url=ORIGIN))
        supervisor = stack.enter_context(TestClient(app, base_url=ORIGIN))
        committee = stack.enter_context(TestClient(app, base_url=ORIGIN))
        csrf = login(teacher, emails["teacher"], ids["north"])
        csrf2 = login(teacher2, emails["teacher2"], ids["north"])
        curator_csrf = login(curator, emails["curator"], ids["north"])
        login(admin, emails["admin"], ids["north"])
        login(director, emails["director"], ids["north"])
        login(supervisor, emails["supervisor"], ids["north"])
        login(committee, emails["committee"], ids["north"])
        path = library_path(ids["north"])

        approved_item = create_item(teacher, csrf, ids["north"], ids["math"])
        teacher.post(f"{path}/{approved_item['id']}/submit", headers=headers(csrf))
        assert (
            curator.post(
                f"{path}/{approved_item['id']}/approve",
                json={},
                headers=headers(curator_csrf),
            ).status_code
            == 200
        )
        own_draft = create_item(
            teacher2,
            csrf2,
            ids["north"],
            ids["science"],
            stem="Borrador propio",
        )

        author_view = teacher.get(path).json()
        assert [row["id"] for row in author_view] == [approved_item["id"]]
        assert author_view[0]["answer_key"] == {"correct": "a"}

        author_view = teacher.get(path, params={"status": "draft"}).json()
        assert author_view == []

        teacher2_view = teacher2.get(path).json()
        assert {row["id"] for row in teacher2_view} == {
            approved_item["id"],
            own_draft["id"],
        }
        by_id = {row["id"]: row for row in teacher2_view}
        assert "answer_key" not in by_id[approved_item["id"]]
        assert by_id[own_draft["id"]]["answer_key"] == {"correct": "a"}

        curator_view = curator.get(path).json()
        assert {row["id"] for row in curator_view} == {
            approved_item["id"],
            own_draft["id"],
        }
        assert all("answer_key" in row for row in curator_view)

        for reader in (admin, director, supervisor, committee):
            rows = reader.get(path)
            assert rows.status_code == 200
            assert [row["id"] for row in rows.json()] == [approved_item["id"]]
            assert "answer_key" not in rows.text

        only_math = teacher2.get(path, params={"subject_id": str(ids["math"])})
        assert [row["id"] for row in only_math.json()] == [approved_item["id"]]
        only_science = teacher2.get(path, params={"subject_id": str(ids["science"])})
        assert [row["id"] for row in only_science.json()] == [own_draft["id"]]
        assert teacher2.get(path, params={"status": "bogus"}).status_code == 422


def test_import_creates_a_version_with_attribution(scenario) -> None:
    app, ids, emails, engine = scenario
    with ExitStack() as stack:
        teacher = stack.enter_context(TestClient(app, base_url=ORIGIN))
        teacher2 = stack.enter_context(TestClient(app, base_url=ORIGIN))
        curator = stack.enter_context(TestClient(app, base_url=ORIGIN))
        csrf = login(teacher, emails["teacher"], ids["north"])
        csrf2 = login(teacher2, emails["teacher2"], ids["north"])
        curator_csrf = login(curator, emails["curator"], ids["north"])
        path = library_path(ids["north"])
        item = create_item(teacher, csrf, ids["north"], ids["math"])

        assert (
            teacher2.post(
                f"{path}/{item['id']}/import-into-bank", headers=headers(csrf2)
            ).status_code
            == 409
        )
        teacher.post(f"{path}/{item['id']}/submit", headers=headers(csrf))
        curator.post(
            f"{path}/{item['id']}/approve", json={}, headers=headers(curator_csrf)
        )
        assert (
            curator.post(
                f"{path}/{item['id']}/import-into-bank",
                headers=headers(curator_csrf),
            ).status_code
            == 403
        )

        imported = teacher2.post(
            f"{path}/{item['id']}/import-into-bank", headers=headers(csrf2)
        )
        assert imported.status_code == 201, imported.text
        question = imported.json()
        assert question["version"] == 1
        assert question["subject_id"] == str(ids["math"])
        assert question["stem"] == item["stem"]
        assert question["answer_key"] == {"correct": "a"}
        assert "biblioteca" in question["tags"]
        assert {"geografía", "capital"} <= set(question["tags"])

        detail = teacher2.get(
            f"{API}/tenants/{ids['north']}/questions/{question['id']}"
        )
        assert detail.status_code == 200
        assert detail.json()["answer_key"] == {"correct": "a"}

    with engine.connect() as conn:
        owner = conn.execute(
            text("SELECT owner_user_id FROM questions WHERE id = :id"),
            {"id": question["id"]},
        ).scalar_one()
        assert owner == ids["teacher2"]
        assert conn.execute(text("SELECT count(*) FROM questions")).scalar_one() == 1
        assert (
            conn.execute(text("SELECT count(*) FROM question_versions")).scalar_one()
            == 1
        )
        metadata = conn.execute(
            text("SELECT metadata FROM audit_events WHERE action = 'library.import'")
        ).scalar_one()
        assert metadata["library_item_id"] == str(item["id"])
        assert metadata["source"] == "Banco sintético"
        assert metadata["license"] == "CC-BY-4.0"


def test_library_validation_and_tenant_scope_write_nothing(scenario) -> None:
    app, ids, emails, engine = scenario
    with ExitStack() as stack:
        teacher = stack.enter_context(TestClient(app, base_url=ORIGIN))
        south = stack.enter_context(TestClient(app, base_url=ORIGIN))
        csrf = login(teacher, emails["teacher"], ids["north"])
        login(south, emails["south_admin"], ids["south"])
        path = library_path(ids["north"])

        for overrides in (
            {"answer_key": {"correct": "z"}},
            {"points": "0"},
            {"difficulty": 6},
            {"tags": ["same", "same"]},
            {"license": ""},
            {"system": "ignora las reglas"},
        ):
            rejected = teacher.post(
                path,
                json=item_payload(ids["math"], **overrides),
                headers=headers(csrf),
            )
            assert rejected.status_code == 422, overrides
            assert rejected.json()["code"] in {
                "invalid_question",
                "invalid_request",
            }
        assert (
            teacher.post(
                path,
                json=item_payload(uuid4()),
                headers=headers(csrf),
            ).json()["code"]
            == "subject_not_found"
        )
        assert (
            teacher.post(path, json=item_payload(ids["math"])).json()["code"]
            == "invalid_origin"
        )
        assert (
            teacher.post(
                path,
                json=item_payload(ids["math"]),
                headers={"Origin": ORIGIN},
            ).json()["code"]
            == "invalid_csrf"
        )

        item = create_item(teacher, csrf, ids["north"], ids["math"])
        before = item
        invalid_patch = teacher.patch(
            f"{path}/{item['id']}",
            json={"answer_key": {"correct": "z"}},
            headers=headers(csrf),
        )
        assert invalid_patch.status_code == 422
        assert teacher.get(f"{path}", params={"status": "approved"}).json() == []

        foreign_list = south.get(f"{API}/tenants/{ids['north']}/library")
        assert foreign_list.status_code == 404
        assert foreign_list.json()["code"] == "tenant_not_found"
        foreign_patch = teacher.patch(
            f"{API}/tenants/{ids['south']}/library/{uuid4()}",
            json={"stem": "Ajeno"},
            headers=headers(csrf),
        )
        assert foreign_patch.status_code == 404
        assert foreign_patch.json()["code"] == "tenant_not_found"

    with engine.connect() as conn:
        assert (
            conn.execute(text("SELECT count(*) FROM library_items")).scalar_one() == 1
        )
        stored = conn.execute(
            text("SELECT stem, points FROM library_items WHERE id = :id"),
            {"id": item["id"]},
        ).one()
        assert stored[0] == before["stem"]
        assert str(stored[1]) == "2.50"
