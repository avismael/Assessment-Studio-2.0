from contextlib import ExitStack
from os import environ
from pathlib import Path
from uuid import uuid4

import pytest
from alembic import command
from alembic.config import Config
from fastapi.testclient import TestClient
from sqlalchemy import create_engine, text

from app.ai.providers import DisabledProvider, SyntheticProvider

API = "/api/v1"
ORIGIN = "https://demo.example.test"
PASSWORD = "synthetic test credential"

SETTINGS_KEYS = {
    "provider",
    "effective_provider",
    "deployment_provider",
    "daily_job_quota",
    "effective_quota",
    "deployment_quota",
    "used_today",
    "limit_reached",
    "timeout_seconds",
}

SECRET_WORDS = ("token", "secret", "api_key", "password", "model", "prompt")


@pytest.fixture
def scenario():
    url = environ.get("TEST_DATABASE_URL")
    if not url:
        pytest.skip("Set TEST_DATABASE_URL to a disposable PostgreSQL database")

    from app.auth.domain import hash_password
    from app.main import create_app

    schema = f"ai_settings_api_{uuid4().hex}"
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
                    "director",
                    "curator",
                    "supervisor",
                    "south_admin",
                )
            }
            emails = {
                "admin": "admin@example.test",
                "teacher": "teacher@example.test",
                "director": "director@example.test",
                "curator": "curator@example.test",
                "supervisor": "supervisor@example.test",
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
                ("director", "north", "director"),
                ("curator", "north", "curator"),
                ("supervisor", "north", "supervisor"),
                ("south_admin", "south", "admin"),
            ):
                conn.execute(
                    text(
                        "INSERT INTO memberships (id, tenant_id, user_id, role) "
                        "VALUES (gen_random_uuid(), :tenant, :user, :role)"
                    ),
                    {"tenant": ids[tenant], "user": ids[key], "role": role},
                )
        app = create_app(auth_engine=engine, auth_origin=ORIGIN)
        app.state.ai_provider = SyntheticProvider()
        app.state.ai_timeout_seconds = 1.0
        app.state.ai_daily_job_quota = 20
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


def settings_path(tenant_id) -> str:
    return f"{API}/tenants/{tenant_id}/ai/settings"


def jobs_path(tenant_id) -> str:
    return f"{API}/tenants/{tenant_id}/ai/jobs"


def generation() -> dict:
    return {
        "kind": "generate_items",
        "request": {
            "topic": "Fracciones equivalentes",
            "count": 1,
            "types": ["true_false"],
        },
    }


def test_admin_reads_inherited_defaults(scenario) -> None:
    app, ids, emails, engine = scenario
    app.state.ai_daily_job_quota = 7
    app.state.ai_timeout_seconds = 2.5
    with TestClient(app, base_url=ORIGIN) as admin:
        login(admin, emails["admin"], ids["north"])
        response = admin.get(settings_path(ids["north"]))
        assert response.status_code == 200, response.text
        body = response.json()
        assert set(body) == SETTINGS_KEYS
        assert body == {
            "provider": "inherit",
            "effective_provider": "synthetic",
            "deployment_provider": "synthetic",
            "daily_job_quota": None,
            "effective_quota": 7,
            "deployment_quota": 7,
            "used_today": 0,
            "limit_reached": False,
            "timeout_seconds": 2.5,
        }
        lowered = response.text.casefold()
        for word in SECRET_WORDS:
            assert word not in lowered

    app.state.ai_provider = DisabledProvider()
    with TestClient(app, base_url=ORIGIN) as admin:
        login(admin, emails["admin"], ids["north"])
        body = admin.get(settings_path(ids["north"])).json()
        assert body["deployment_provider"] == "disabled"
        assert body["effective_provider"] == "disabled"

    with engine.connect() as conn:
        assert conn.execute(text("SELECT count(*) FROM ai_settings")).scalar_one() == 0


def test_admin_writes_override_with_audit_and_can_clear_it(scenario) -> None:
    app, ids, emails, engine = scenario
    app.state.ai_daily_job_quota = 7
    with ExitStack() as stack:
        admin = stack.enter_context(TestClient(app, base_url=ORIGIN))
        csrf = login(admin, emails["admin"], ids["north"])

        written = admin.put(
            settings_path(ids["north"]),
            json={"provider": "disabled", "daily_job_quota": 0},
            headers=headers(csrf),
        )
        assert written.status_code == 200, written.text
        body = written.json()
        assert set(body) == SETTINGS_KEYS
        assert body["provider"] == "disabled"
        assert body["effective_provider"] == "disabled"
        assert body["deployment_provider"] == "synthetic"
        assert body["daily_job_quota"] == 0
        assert body["effective_quota"] == 0
        assert body["deployment_quota"] == 7
        assert body["limit_reached"] is True

        assert admin.get(settings_path(ids["north"])).json() == body

        cleared = admin.put(
            settings_path(ids["north"]),
            json={"provider": "inherit", "daily_job_quota": None},
            headers=headers(csrf),
        )
        assert cleared.status_code == 200, cleared.text
        cleared_body = cleared.json()
        assert cleared_body["provider"] == "inherit"
        assert cleared_body["effective_provider"] == "synthetic"
        assert cleared_body["daily_job_quota"] is None
        assert cleared_body["effective_quota"] == 7
        assert cleared_body["limit_reached"] is False

    with engine.connect() as conn:
        stored = conn.execute(
            text(
                "SELECT tenant_id, provider, daily_job_quota, updated_by "
                "FROM ai_settings"
            )
        ).one()
        assert stored[0] == ids["north"]
        assert stored[1] is None
        assert stored[2] is None
        assert stored[3] == ids["admin"]
        audit = conn.execute(
            text(
                "SELECT actor_user_id, action, target_type, result, metadata "
                "FROM audit_events WHERE action = 'ai.settings' "
                "ORDER BY created_at"
            )
        ).all()
        assert [row[0] for row in audit] == [ids["admin"], ids["admin"]]
        assert {row[2] for row in audit} == {"ai_settings"}
        assert {row[3] for row in audit} == {"success"}
        assert audit[0][4]["provider"] == "disabled"
        assert audit[0][4]["daily_job_quota"] == 0
        assert audit[1][4]["provider"] == "inherit"
        assert audit[1][4]["daily_job_quota"] is None


def test_only_administration_reads_and_writes(scenario) -> None:
    app, ids, emails, engine = scenario
    with ExitStack() as stack:
        clients = {
            role: stack.enter_context(TestClient(app, base_url=ORIGIN))
            for role in ("teacher", "director", "curator", "supervisor", "admin")
        }
        tokens = {
            role: login(client, emails[role], ids["north"])
            for role, client in clients.items()
        }
        for role in ("teacher", "director", "curator", "supervisor"):
            read = clients[role].get(settings_path(ids["north"]))
            assert read.status_code == 403, (role, read.text)
            assert read.json()["code"] == "permission_denied"
            written = clients[role].put(
                settings_path(ids["north"]),
                json={"provider": "synthetic", "daily_job_quota": 5},
                headers=headers(tokens[role]),
            )
            assert written.status_code == 403, (role, written.text)
            assert written.json()["code"] == "permission_denied"

        no_origin = clients["admin"].put(
            settings_path(ids["north"]),
            json={"provider": "synthetic", "daily_job_quota": 5},
            headers={"X-CSRF-Token": tokens["admin"]},
        )
        assert no_origin.status_code == 403
        assert no_origin.json()["code"] == "invalid_origin"

        no_csrf = clients["admin"].put(
            settings_path(ids["north"]),
            json={"provider": "synthetic", "daily_job_quota": 5},
            headers={"Origin": ORIGIN},
        )
        assert no_csrf.status_code == 403
        assert no_csrf.json()["code"] == "invalid_csrf"

    with engine.connect() as conn:
        assert conn.execute(text("SELECT count(*) FROM ai_settings")).scalar_one() == 0
        assert (
            conn.execute(
                text("SELECT count(*) FROM audit_events WHERE action = 'ai.settings'")
            ).scalar_one()
            == 0
        )


def test_another_tenant_is_not_found(scenario) -> None:
    app, ids, emails, engine = scenario
    with ExitStack() as stack:
        south = stack.enter_context(TestClient(app, base_url=ORIGIN))
        csrf = login(south, emails["south_admin"], ids["south"])
        read = south.get(settings_path(ids["north"]))
        assert read.status_code == 404
        assert read.json()["code"] == "tenant_not_found"
        written = south.put(
            settings_path(ids["north"]),
            json={"provider": "synthetic", "daily_job_quota": 3},
            headers=headers(csrf),
        )
        assert written.status_code == 404
        assert written.json()["code"] == "tenant_not_found"
        own = south.get(settings_path(ids["south"]))
        assert own.status_code == 200
        assert own.json()["provider"] == "inherit"

    with engine.connect() as conn:
        assert conn.execute(text("SELECT count(*) FROM ai_settings")).scalar_one() == 0


def test_invalid_settings_return_422_without_writing(scenario) -> None:
    app, ids, emails, engine = scenario
    app.state.ai_daily_job_quota = 7
    with TestClient(app, base_url=ORIGIN) as admin:
        csrf = login(admin, emails["admin"], ids["north"])
        accepted = admin.put(
            settings_path(ids["north"]),
            json={"provider": "synthetic", "daily_job_quota": 4},
            headers=headers(csrf),
        )
        assert accepted.status_code == 200, accepted.text

        rejected = (
            {"provider": "openai", "daily_job_quota": 4},
            {"provider": "Synthetic", "daily_job_quota": 4},
            {"provider": "", "daily_job_quota": 4},
            {"provider": None, "daily_job_quota": 4},
            {"daily_job_quota": 4},
            {"provider": "synthetic", "daily_job_quota": 10001},
            {"provider": "synthetic", "daily_job_quota": -1},
            {"provider": "synthetic", "daily_job_quota": "many"},
            {"provider": "synthetic", "daily_job_quota": 4, "model": "gpt"},
        )
        for body in rejected:
            response = admin.put(
                settings_path(ids["north"]), json=body, headers=headers(csrf)
            )
            assert response.status_code == 422, (body, response.text)
            assert response.json()["code"] == "invalid_request", (body, response.text)

        kept = admin.get(settings_path(ids["north"])).json()
        assert kept["provider"] == "synthetic"
        assert kept["daily_job_quota"] == 4

    with engine.connect() as conn:
        stored = conn.execute(
            text("SELECT provider, daily_job_quota FROM ai_settings")
        ).one()
        assert stored[0] == "synthetic"
        assert stored[1] == 4
        assert (
            conn.execute(
                text("SELECT count(*) FROM audit_events WHERE action = 'ai.settings'")
            ).scalar_one()
            == 1
        )


def test_used_today_and_limit_reached_follow_the_effective_quota(scenario) -> None:
    app, ids, emails, engine = scenario
    app.state.ai_daily_job_quota = 20
    with ExitStack() as stack:
        admin = stack.enter_context(TestClient(app, base_url=ORIGIN))
        teacher = stack.enter_context(TestClient(app, base_url=ORIGIN))
        admin_csrf = login(admin, emails["admin"], ids["north"])
        teacher_csrf = login(teacher, emails["teacher"], ids["north"])

        initial = admin.get(settings_path(ids["north"])).json()
        assert initial["used_today"] == 0
        assert initial["limit_reached"] is False

        lowered = admin.put(
            settings_path(ids["north"]),
            json={"provider": "inherit", "daily_job_quota": 2},
            headers=headers(admin_csrf),
        )
        assert lowered.status_code == 200, lowered.text
        assert lowered.json()["effective_quota"] == 2

        for _ in range(2):
            created = teacher.post(
                jobs_path(ids["north"]),
                json=generation(),
                headers=headers(teacher_csrf),
            )
            assert created.status_code == 202, created.text

        used = admin.get(settings_path(ids["north"])).json()
        assert used["used_today"] == 2
        assert used["effective_quota"] == 2
        assert used["limit_reached"] is True

        blocked = teacher.post(
            jobs_path(ids["north"]), json=generation(), headers=headers(teacher_csrf)
        )
        assert blocked.status_code == 429
        assert blocked.json()["code"] == "ai_quota_exceeded"
