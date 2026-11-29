from contextlib import ExitStack
from os import environ
from pathlib import Path
from uuid import uuid4

import pytest
from alembic import command
from alembic.config import Config
from fastapi.testclient import TestClient
from sqlalchemy import create_engine, text

from app.ai.providers import SyntheticProvider

API = "/api/v1"
ORIGIN = "https://demo.example.test"
PASSWORD = "synthetic test credential"


@pytest.fixture
def scenario():
    url = environ.get("TEST_DATABASE_URL")
    if not url:
        pytest.skip("Set TEST_DATABASE_URL to a disposable PostgreSQL database")

    from app.auth.domain import hash_password
    from app.main import create_app

    schema = f"ai_candidates_{uuid4().hex}"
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
                    "curator",
                    "south_admin",
                    "math",
                )
            }
            emails = {
                "admin": "admin@example.test",
                "teacher": "teacher@example.test",
                "teacher2": "teacher2@example.test",
                "director": "director@example.test",
                "supervisor": "supervisor@example.test",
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
                    "(gen_random_uuid(), :south, 'MATH', 'Mathematics')"
                ),
                ids,
            )
        app = create_app(auth_engine=engine, auth_origin=ORIGIN)
        app.state.ai_provider = SyntheticProvider()
        app.state.ai_timeout_seconds = 1.0
        app.state.ai_daily_job_quota = 50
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


def jobs_path(tenant_id) -> str:
    return f"{API}/tenants/{tenant_id}/ai/jobs"


def candidates_path(tenant_id, job_id) -> str:
    return f"{jobs_path(tenant_id)}/{job_id}/candidates"


def candidate_path(tenant_id, candidate_id) -> str:
    return f"{API}/tenants/{tenant_id}/ai/candidates/{candidate_id}"


def generation(subject_id, **overrides) -> dict:
    request = {
        "topic": "Fracciones equivalentes",
        "count": 1,
        "types": ["single_choice"],
        "points": "2.50",
    }
    if subject_id is not None:
        request["subject_id"] = str(subject_id)
    request.update(overrides)
    return {"kind": "generate_items", "request": request}


def make_job(teacher, csrf, tenant_id, subject_id, **overrides):
    created = teacher.post(
        jobs_path(tenant_id),
        json=generation(subject_id, **overrides),
        headers=headers(csrf),
    )
    assert created.status_code == 202, created.text
    assert created.json()["status"] == "succeeded"
    job_id = created.json()["id"]
    candidates = teacher.get(candidates_path(tenant_id, job_id)).json()
    return job_id, candidates


def test_accept_creates_question_and_version_with_audit(scenario) -> None:
    app, ids, emails, engine = scenario
    with TestClient(app, base_url=ORIGIN) as teacher:
        csrf = login(teacher, emails["teacher"], ids["north"])
        job_id, candidates = make_job(teacher, csrf, ids["north"], ids["math"])
        candidate = candidates[0]

        accepted = teacher.post(
            f"{candidate_path(ids['north'], candidate['id'])}/accept",
            json={"rationale": "Revisado por el docente"},
            headers=headers(csrf),
        )
        assert accepted.status_code == 200, accepted.text
        body = accepted.json()
        assert body["status"] == "accepted"
        assert body["edited"] is False
        assert body["decided_by"] == str(ids["teacher"])
        assert body["rationale"] == "Revisado por el docente"
        assert body["question_id"] is not None
        assert body["question_version_id"] is not None

        question = teacher.get(
            f"{API}/tenants/{ids['north']}/questions/{body['question_id']}"
        )
        assert question.status_code == 200, question.text
        assert question.json()["version"] == 1
        assert question.json()["version_id"] == body["question_version_id"]
        assert question.json()["stem"] == candidate["payload"]["stem"]
        assert question.json()["answer_key"] == candidate["payload"]["answer_key"]

    with engine.connect() as conn:
        assert conn.execute(text("SELECT count(*) FROM questions")).scalar_one() == 1
        assert (
            conn.execute(text("SELECT count(*) FROM question_versions")).scalar_one()
            == 1
        )
        assert (
            conn.execute(
                text(
                    "SELECT count(*) FROM audit_events "
                    "WHERE action = 'ai_candidate.accept' "
                    "AND actor_user_id = :actor"
                ),
                {"actor": ids["teacher"]},
            ).scalar_one()
            == 1
        )
        row = conn.execute(
            text(
                "SELECT status, question_id IS NOT NULL, "
                "question_version_id IS NOT NULL, decided_by "
                "FROM ai_candidates WHERE job_id = :job"
            ),
            {"job": job_id},
        ).one()
        assert row[0] == "accepted"
        assert row[1] is True and row[2] is True
        assert row[3] == ids["teacher"]


def test_accept_with_edited_payload_uses_the_edit(scenario) -> None:
    app, ids, emails, engine = scenario
    with TestClient(app, base_url=ORIGIN) as teacher:
        csrf = login(teacher, emails["teacher"], ids["north"])
        _, candidates = make_job(teacher, csrf, ids["north"], ids["math"])
        candidate = candidates[0]
        payload = candidate["payload"] | {
            "stem": "Enunciado editado por el docente",
            "points": "3.00",
            "type": "true_false",
            "body": {},
            "answer_key": {"correct": False},
        }
        accepted = teacher.post(
            f"{candidate_path(ids['north'], candidate['id'])}/accept",
            json={"payload": payload},
            headers=headers(csrf),
        )
        assert accepted.status_code == 200, accepted.text
        assert accepted.json()["edited"] is True
        assert accepted.json()["payload"]["stem"] == "Enunciado editado por el docente"

        question = teacher.get(
            f"{API}/tenants/{ids['north']}/questions/{accepted.json()['question_id']}"
        ).json()
        assert question["stem"] == "Enunciado editado por el docente"
        assert question["points"] == "3.00"
        assert question["type"] == "true_false"
        assert question["answer_key"] == {"correct": False}

    with engine.connect() as conn:
        stored = conn.execute(
            text("SELECT payload->>'stem', edited FROM ai_candidates WHERE id = :id"),
            {"id": candidate["id"]},
        ).one()
        assert stored[0] == "Enunciado editado por el docente"
        assert stored[1] is True


def test_invalid_accept_payload_writes_nothing(scenario) -> None:
    app, ids, emails, engine = scenario
    with TestClient(app, base_url=ORIGIN) as teacher:
        csrf = login(teacher, emails["teacher"], ids["north"])
        job_id, candidates = make_job(teacher, csrf, ids["north"], ids["math"])
        candidate = candidates[0]
        before = candidate["payload"]
        rejected = teacher.post(
            f"{candidate_path(ids['north'], candidate['id'])}/accept",
            json={"payload": candidate["payload"] | {"answer_key": {"correct": "z"}}},
            headers=headers(csrf),
        )
        assert rejected.status_code == 422
        assert rejected.json()["code"] == "invalid_question"

        unchanged = teacher.get(candidates_path(ids["north"], job_id)).json()
        assert unchanged[0]["payload"] == before
        assert unchanged[0]["status"] == "proposed"

    with engine.connect() as conn:
        candidate_row = conn.execute(
            text("SELECT status, payload FROM ai_candidates WHERE id = :id"),
            {"id": candidate["id"]},
        ).one()
        assert candidate_row[0] == "proposed"
        assert candidate_row[1] == before
        assert conn.execute(text("SELECT count(*) FROM questions")).scalar_one() == 0
        assert (
            conn.execute(text("SELECT count(*) FROM question_versions")).scalar_one()
            == 0
        )
        assert (
            conn.execute(
                text(
                    "SELECT count(*) FROM audit_events WHERE action LIKE 'ai_candidate.%'"
                )
            ).scalar_one()
            == 0
        )


def test_accept_rejects_blank_rationale_without_writing(scenario) -> None:
    app, ids, emails, engine = scenario
    with TestClient(app, base_url=ORIGIN) as teacher:
        csrf = login(teacher, emails["teacher"], ids["north"])
        job_id, candidates = make_job(teacher, csrf, ids["north"], ids["math"])
        candidate = candidates[0]
        rejected = teacher.post(
            f"{candidate_path(ids['north'], candidate['id'])}/accept",
            json={"rationale": "   "},
            headers=headers(csrf),
        )
        assert rejected.status_code == 422, rejected.text
        assert rejected.json()["code"] == "invalid_request"
        unchanged = teacher.get(candidates_path(ids["north"], job_id)).json()
        assert unchanged[0]["status"] == "proposed"
        assert unchanged[0]["rationale"] is None

    with engine.connect() as conn:
        assert (
            conn.execute(
                text("SELECT status FROM ai_candidates WHERE id = :id"),
                {"id": candidate["id"]},
            ).scalar_one()
            == "proposed"
        )
        assert conn.execute(text("SELECT count(*) FROM questions")).scalar_one() == 0
        assert (
            conn.execute(
                text(
                    "SELECT count(*) FROM audit_events WHERE action LIKE 'ai_candidate.%'"
                )
            ).scalar_one()
            == 0
        )


def test_double_decide_returns_409(scenario) -> None:
    app, ids, emails, engine = scenario
    with TestClient(app, base_url=ORIGIN) as teacher:
        csrf = login(teacher, emails["teacher"], ids["north"])
        _, candidates = make_job(teacher, csrf, ids["north"], ids["math"])
        candidate = candidates[0]
        assert (
            teacher.post(
                f"{candidate_path(ids['north'], candidate['id'])}/accept",
                json={},
                headers=headers(csrf),
            ).status_code
            == 200
        )
        again = teacher.post(
            f"{candidate_path(ids['north'], candidate['id'])}/accept",
            json={},
            headers=headers(csrf),
        )
        assert again.status_code == 409
        assert again.json()["code"] == "candidate_decided"
        rejected = teacher.post(
            f"{candidate_path(ids['north'], candidate['id'])}/reject",
            json={"rationale": "Tarde"},
            headers=headers(csrf),
        )
        assert rejected.status_code == 409
        assert rejected.json()["code"] == "candidate_decided"
        edited = teacher.patch(
            candidate_path(ids["north"], candidate["id"]),
            json={"payload": candidate["payload"]},
            headers=headers(csrf),
        )
        assert edited.status_code == 409

    with engine.connect() as conn:
        assert conn.execute(text("SELECT count(*) FROM questions")).scalar_one() == 1


def test_reject_records_actor_and_rationale(scenario) -> None:
    app, ids, emails, engine = scenario
    with TestClient(app, base_url=ORIGIN) as teacher:
        csrf = login(teacher, emails["teacher"], ids["north"])
        _, candidates = make_job(teacher, csrf, ids["north"], ids["math"])
        candidate = candidates[0]
        rejected = teacher.post(
            f"{candidate_path(ids['north'], candidate['id'])}/reject",
            json={"rationale": "No corresponde al indicador"},
            headers=headers(csrf),
        )
        assert rejected.status_code == 200, rejected.text
        assert rejected.json()["status"] == "rejected"
        assert rejected.json()["decided_by"] == str(ids["teacher"])
        assert rejected.json()["decided_at"] is not None
        assert rejected.json()["rationale"] == "No corresponde al indicador"
        assert rejected.json()["question_id"] is None

        missing = teacher.post(
            f"{candidate_path(ids['north'], candidate['id'])}/reject",
            json={},
            headers=headers(csrf),
        )
        assert missing.status_code == 422

    with engine.connect() as conn:
        assert (
            conn.execute(
                text(
                    "SELECT count(*) FROM audit_events "
                    "WHERE action = 'ai_candidate.reject' AND actor_user_id = :actor"
                ),
                {"actor": ids["teacher"]},
            ).scalar_one()
            == 1
        )
        assert conn.execute(text("SELECT count(*) FROM questions")).scalar_one() == 0


def test_patch_is_only_available_while_proposed(scenario) -> None:
    app, ids, emails, engine = scenario
    with ExitStack() as stack:
        teacher = stack.enter_context(TestClient(app, base_url=ORIGIN))
        teacher2 = stack.enter_context(TestClient(app, base_url=ORIGIN))
        csrf = login(teacher, emails["teacher"], ids["north"])
        csrf2 = login(teacher2, emails["teacher2"], ids["north"])
        _, candidates = make_job(teacher, csrf, ids["north"], ids["math"])
        candidate = candidates[0]
        edited_payload = candidate["payload"] | {"stem": "Editado antes de aceptar"}

        outsider = teacher2.patch(
            candidate_path(ids["north"], candidate["id"]),
            json={"payload": edited_payload},
            headers=headers(csrf2),
        )
        assert outsider.status_code == 404

        first = teacher.patch(
            candidate_path(ids["north"], candidate["id"]),
            json={"payload": edited_payload},
            headers=headers(csrf),
        )
        assert first.status_code == 200, first.text
        assert first.json()["edited"] is True
        assert first.json()["payload"]["stem"] == "Editado antes de aceptar"

        invalid = teacher.patch(
            candidate_path(ids["north"], candidate["id"]),
            json={"payload": edited_payload | {"answer_key": {"correct": "z"}}},
            headers=headers(csrf),
        )
        assert invalid.status_code == 422

        accepted = teacher.post(
            f"{candidate_path(ids['north'], candidate['id'])}/accept",
            json={},
            headers=headers(csrf),
        )
        assert accepted.status_code == 200
        assert accepted.json()["payload"]["stem"] == "Editado antes de aceptar"

        blocked = teacher.patch(
            candidate_path(ids["north"], candidate["id"]),
            json={"payload": edited_payload | {"stem": "Después"}},
            headers=headers(csrf),
        )
        assert blocked.status_code == 409

    with engine.connect() as conn:
        stored = conn.execute(
            text("SELECT payload->>'stem' FROM ai_candidates WHERE id = :id"),
            {"id": candidate["id"]},
        ).scalar_one()
        assert stored == "Editado antes de aceptar"


def test_admin_and_director_read_payloads_without_keys_and_cannot_decide(
    scenario,
) -> None:
    app, ids, emails, engine = scenario
    with ExitStack() as stack:
        teacher = stack.enter_context(TestClient(app, base_url=ORIGIN))
        admin = stack.enter_context(TestClient(app, base_url=ORIGIN))
        director = stack.enter_context(TestClient(app, base_url=ORIGIN))
        curator = stack.enter_context(TestClient(app, base_url=ORIGIN))
        csrf = login(teacher, emails["teacher"], ids["north"])
        admin_csrf = login(admin, emails["admin"], ids["north"])
        login(director, emails["director"], ids["north"])
        curator_csrf = login(curator, emails["curator"], ids["north"])
        job_id, candidates = make_job(teacher, csrf, ids["north"], ids["math"])
        candidate = candidates[0]

        admin_view = admin.get(candidates_path(ids["north"], job_id))
        assert admin_view.status_code == 200
        assert "answer_key" not in admin_view.text
        assert all("answer_key" not in row["payload"] for row in admin_view.json())

        director_view = director.get(candidates_path(ids["north"], job_id))
        assert director_view.status_code == 200
        assert "answer_key" not in director_view.text

        teacher_view = teacher.get(candidates_path(ids["north"], job_id))
        assert teacher_view.status_code == 200
        assert "answer_key" in teacher_view.json()[0]["payload"]

        for actor, actor_csrf in ((admin, admin_csrf), (curator, curator_csrf)):
            assert (
                actor.post(
                    f"{candidate_path(ids['north'], candidate['id'])}/accept",
                    json={},
                    headers=headers(actor_csrf),
                ).status_code
                == 403
            )
            assert (
                actor.post(
                    f"{candidate_path(ids['north'], candidate['id'])}/reject",
                    json={"rationale": "No"},
                    headers=headers(actor_csrf),
                ).status_code
                == 403
            )
            assert (
                actor.patch(
                    candidate_path(ids["north"], candidate["id"]),
                    json={"payload": candidate["payload"]},
                    headers=headers(actor_csrf),
                ).status_code
                == 403
            )

    with engine.connect() as conn:
        assert conn.execute(text("SELECT count(*) FROM questions")).scalar_one() == 0


def test_accept_resolves_subject_from_the_request_or_the_body(scenario) -> None:
    app, ids, emails, engine = scenario
    with TestClient(app, base_url=ORIGIN) as teacher:
        csrf = login(teacher, emails["teacher"], ids["north"])
        job_id, candidates = make_job(teacher, csrf, ids["north"], None, count=2)
        first, second = candidates[0], candidates[1]

        missing = teacher.post(
            f"{candidate_path(ids['north'], first['id'])}/accept",
            json={},
            headers=headers(csrf),
        )
        assert missing.status_code == 422
        assert missing.json()["code"] == "invalid_question"

        provided = teacher.post(
            f"{candidate_path(ids['north'], second['id'])}/accept",
            json={"subject_id": str(ids["math"])},
            headers=headers(csrf),
        )
        assert provided.status_code == 200, provided.text
        assert provided.json()["question_id"] is not None

        cross = teacher.post(
            f"{candidate_path(ids['north'], first['id'])}/accept",
            json={"subject_id": str(uuid4())},
            headers=headers(csrf),
        )
        assert cross.status_code == 404
        assert cross.json()["code"] == "subject_not_found"

    with engine.connect() as conn:
        assert conn.execute(text("SELECT count(*) FROM questions")).scalar_one() == 1


def test_candidate_access_is_tenant_scoped(scenario) -> None:
    app, ids, emails, engine = scenario
    with ExitStack() as stack:
        teacher = stack.enter_context(TestClient(app, base_url=ORIGIN))
        south = stack.enter_context(TestClient(app, base_url=ORIGIN))
        csrf = login(teacher, emails["teacher"], ids["north"])
        login(south, emails["south_admin"], ids["south"])
        job_id, candidates = make_job(teacher, csrf, ids["north"], ids["math"])
        candidate = candidates[0]

        foreign_list = south.get(
            f"{API}/tenants/{ids['south']}/ai/jobs/{job_id}/candidates"
        )
        assert foreign_list.status_code == 404
        assert foreign_list.json()["code"] == "job_not_found"

        foreign_decide = teacher.post(
            f"{API}/tenants/{ids['south']}/ai/candidates/{candidate['id']}/accept",
            json={},
            headers=headers(csrf),
        )
        assert foreign_decide.status_code == 404
        assert foreign_decide.json()["code"] == "tenant_not_found"
