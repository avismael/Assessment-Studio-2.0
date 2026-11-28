from contextlib import ExitStack
from datetime import datetime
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
ACCEPT = f"{API}/auth/invitations/accept"
INVALID = {
    "code": "invalid_invitation",
    "message": "Invalid invitation",
    "request_id": None,
    "details": None,
}


@pytest.fixture
def scenario():
    url = environ.get("TEST_DATABASE_URL")
    if not url:
        pytest.skip("Set TEST_DATABASE_URL to a disposable PostgreSQL database")

    from app.auth.domain import hash_password
    from app.main import create_app

    schema = f"invitations_api_{uuid4().hex}"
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
                for name in ("north", "south", "admin", "teacher", "south_admin")
            }
            emails = {
                "admin": "admin@example.test",
                "teacher": "teacher@example.test",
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
                ("south_admin", "south", "admin"),
            ):
                conn.execute(
                    text(
                        "INSERT INTO memberships (id, tenant_id, user_id, role) "
                        "VALUES (gen_random_uuid(), :tenant, :user, :role)"
                    ),
                    {
                        "tenant": ids[tenant],
                        "user": ids[key],
                        "role": role,
                    },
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
    assert response.status_code == 200
    return response.json()["csrf_token"]


def headers(csrf: str) -> dict[str, str]:
    return {"Origin": ORIGIN, "X-CSRF-Token": csrf}


def invite(client: TestClient, tenant_id, csrf: str, email: str, role: str):
    return client.post(
        f"{API}/tenants/{tenant_id}/invitations",
        json={"email": email, "role": role},
        headers=headers(csrf),
    )


def accept(client: TestClient, token: str, password: str = "fresh credential 123"):
    return client.post(ACCEPT, json={"token": token, "password": password})


def count(engine, table: str) -> int:
    with engine.connect() as conn:
        return conn.execute(text(f"SELECT count(*) FROM {table}")).scalar_one()


def test_admin_creates_lists_and_accepts_a_single_use_invitation(scenario):
    app, ids, emails, engine = scenario
    with ExitStack() as stack:
        admin = stack.enter_context(TestClient(app, base_url=ORIGIN))
        csrf = login(admin, emails["admin"], ids["north"])
        path = f"{API}/tenants/{ids['north']}/invitations"

        created = invite(
            admin, ids["north"], csrf, "New.Teacher@Example.TEST", "teacher"
        )
        assert created.status_code == 201, created.text
        invitation = created.json()
        assert set(invitation) == {"id", "email", "role", "expires_at", "token"}
        assert invitation["email"] == "new.teacher@example.test"
        assert invitation["role"] == "teacher"
        assert len(invitation["token"]) == 43
        expires = datetime.fromisoformat(invitation["expires_at"])
        lifetime = expires - datetime.now(tz=expires.tzinfo)
        assert abs(lifetime.total_seconds() - 7 * 24 * 60 * 60) < 120

        with engine.connect() as conn:
            stored = conn.execute(
                text(
                    "SELECT tenant_id, email_normalized, role, token_digest, "
                    "accepted_at, accepted_user_id FROM invitations WHERE id = :id"
                ),
                {"id": invitation["id"]},
            ).one()
        assert stored.tenant_id == ids["north"]
        assert stored.email_normalized == "new.teacher@example.test"
        assert stored.token_digest == sha256(invitation["token"].encode()).digest()
        assert stored.accepted_at is None and stored.accepted_user_id is None

        listed = admin.get(path)
        assert listed.status_code == 200
        assert listed.json() == [
            {
                "id": invitation["id"],
                "email": invitation["email"],
                "role": "teacher",
                "created_at": listed.json()[0]["created_at"],
                "expires_at": invitation["expires_at"],
                "accepted_at": None,
            }
        ]
        assert "token" not in listed.json()[0]

        foreign = admin.get(f"{API}/tenants/{ids['south']}/invitations")
        assert foreign.status_code == 404
        assert foreign.json()["code"] == "tenant_not_found"

    public = TestClient(app, base_url=ORIGIN)
    accepted = accept(public, invitation["token"])
    assert accepted.status_code == 200, accepted.text
    assert accepted.json() == {
        "tenant_id": str(ids["north"]),
        "email": "new.teacher@example.test",
        "roles": ["teacher"],
    }
    assert "set-cookie" not in {name.lower() for name in accepted.headers}
    with engine.connect() as conn:
        user = conn.execute(
            text(
                "SELECT id, status, password_hash FROM users "
                "WHERE email_normalized = 'new.teacher@example.test'"
            )
        ).one()
        membership = conn.execute(
            text("SELECT tenant_id, role FROM memberships WHERE user_id = :user"),
            {"user": user.id},
        ).all()
        stored = conn.execute(
            text(
                "SELECT accepted_at, accepted_user_id FROM invitations WHERE id = :id"
            ),
            {"id": invitation["id"]},
        ).one()
    assert user.status == "active"
    assert user.password_hash.startswith("$argon2id$")
    assert [(row.tenant_id, row.role) for row in membership] == [
        (ids["north"], "teacher")
    ]
    assert stored.accepted_at is not None
    assert stored.accepted_user_id == user.id

    with ExitStack() as stack:
        signed_in = stack.enter_context(TestClient(app, base_url=ORIGIN))
        response = signed_in.post(
            f"{API}/auth/login",
            json={
                "email": "new.teacher@example.test",
                "password": "fresh credential 123",
                "tenant_id": str(ids["north"]),
            },
            headers={"Origin": ORIGIN},
        )
        assert response.status_code == 200
        assert response.json()["roles"] == ["teacher"]

    reuse = accept(public, invitation["token"])
    unknown = accept(public, "x" * 43)
    assert reuse.status_code == unknown.status_code == 401
    assert reuse.json() == unknown.json() == INVALID
    with engine.connect() as conn:
        assert (
            conn.execute(
                text("SELECT count(*) FROM users WHERE email_normalized = :email"),
                {"email": "new.teacher@example.test"},
            ).scalar_one()
            == 1
        )


def test_only_admin_can_manage_invitations_with_origin_and_csrf(scenario):
    app, ids, emails, engine = scenario
    with ExitStack() as stack:
        admin = stack.enter_context(TestClient(app, base_url=ORIGIN))
        teacher = stack.enter_context(TestClient(app, base_url=ORIGIN))
        south = stack.enter_context(TestClient(app, base_url=ORIGIN))
        admin_csrf = login(admin, emails["admin"], ids["north"])
        teacher_csrf = login(teacher, emails["teacher"], ids["north"])
        south_csrf = login(south, emails["south_admin"], ids["south"])
        path = f"{API}/tenants/{ids['north']}/invitations"

        denied_list = teacher.get(path)
        denied_write = invite(
            teacher, ids["north"], teacher_csrf, "blocked@example.test", "teacher"
        )
        assert denied_list.status_code == denied_write.status_code == 403
        assert (
            denied_list.json()["code"]
            == denied_write.json()["code"]
            == ("permission_denied")
        )

        cross_write = invite(
            south, ids["north"], south_csrf, "blocked@example.test", "teacher"
        )
        cross_list = south.get(path)
        assert cross_write.status_code == cross_list.status_code == 404
        assert cross_write.json()["code"] == "tenant_not_found"

        for payload in (
            {"email": "valid@example.test", "role": "admin"},
            {"email": "valid@example.test", "role": "owner"},
            {"email": "valid@example.test", "role": "teacher", "tenant_id": "x"},
            {"email": "not-an-email", "role": "teacher"},
            {"email": "a" * 250 + "@example.test", "role": "teacher"},
            {"email": "", "role": "teacher"},
        ):
            rejected = admin.post(path, json=payload, headers=headers(admin_csrf))
            assert rejected.status_code == 422, payload
            assert rejected.json()["code"] == "invalid_request"

        missing_origin = admin.post(
            path,
            json={"email": "valid@example.test", "role": "teacher"},
            headers={"X-CSRF-Token": admin_csrf},
        )
        wrong_origin = admin.post(
            path,
            json={"email": "valid@example.test", "role": "teacher"},
            headers={
                "Origin": "https://other.example.test",
                "X-CSRF-Token": admin_csrf,
            },
        )
        missing_csrf = admin.post(
            path,
            json={"email": "valid@example.test", "role": "teacher"},
            headers={"Origin": ORIGIN},
        )
        assert missing_origin.json()["code"] == "invalid_origin"
        assert wrong_origin.json()["code"] == "invalid_origin"
        assert missing_csrf.json()["code"] == "invalid_csrf"
        assert {
            missing_origin.status_code,
            wrong_origin.status_code,
            missing_csrf.status_code,
        } == {403}
        assert count(engine, "invitations") == 0


def test_duplicates_and_existing_memberships_conflict_without_new_rows(scenario):
    app, ids, emails, engine = scenario
    with ExitStack() as stack:
        admin = stack.enter_context(TestClient(app, base_url=ORIGIN))
        csrf = login(admin, emails["admin"], ids["north"])

        member = invite(admin, ids["north"], csrf, "Teacher@Example.test", "teacher")
        assert member.status_code == 409
        assert member.json()["code"] == "membership_exists"

        created = invite(admin, ids["north"], csrf, "new@example.test", "teacher")
        assert created.status_code == 201
        duplicate = invite(admin, ids["north"], csrf, "NEW@example.test", "teacher")
        assert duplicate.status_code == 409
        assert duplicate.json()["code"] == "invitation_exists"
        other_role = invite(admin, ids["north"], csrf, "new@example.test", "director")
        assert other_role.status_code == 201
        assert count(engine, "invitations") == 2

        path = f"{API}/tenants/{ids['north']}/invitations"
        assert len(admin.get(path).json()) == 2


def test_accept_rejects_expired_accepted_disabled_and_unknown_generically(scenario):
    app, ids, emails, engine = scenario
    from app.auth.domain import hash_password

    with engine.begin() as conn:
        conn.execute(
            text(
                "INSERT INTO users (id, email_normalized, password_hash, status) "
                "VALUES (:id, 'disabled@example.test', :password, 'disabled')"
            ),
            {"id": uuid4(), "password": hash_password(PASSWORD)},
        )
    with ExitStack() as stack:
        admin = stack.enter_context(TestClient(app, base_url=ORIGIN))
        csrf = login(admin, emails["admin"], ids["north"])
        expired = invite(
            admin, ids["north"], csrf, "expired@example.test", "teacher"
        ).json()
        accepted = invite(
            admin, ids["north"], csrf, "accepted@example.test", "teacher"
        ).json()
        disabled = invite(
            admin, ids["north"], csrf, "disabled@example.test", "teacher"
        ).json()
        pending = invite(
            admin, ids["north"], csrf, "pending@example.test", "teacher"
        ).json()
    with engine.begin() as conn:
        conn.execute(
            text(
                "UPDATE invitations SET expires_at = now() - interval '1 second' "
                "WHERE id = :id"
            ),
            {"id": expired["id"]},
        )
        conn.execute(
            text(
                "UPDATE invitations SET accepted_at = now(), accepted_user_id = :user "
                "WHERE id = :id"
            ),
            {"id": accepted["id"], "user": ids["admin"]},
        )

    public = TestClient(app, base_url=ORIGIN)
    responses = [
        accept(public, expired["token"]),
        accept(public, accepted["token"]),
        accept(public, disabled["token"]),
        accept(public, "x" * 43),
        accept(public, ""),
        accept(public, pending["token"], "short"),
        accept(public, pending["token"], "x" * 1025),
    ]
    assert [response.status_code for response in responses] == [
        401,
        401,
        401,
        401,
        422,
        422,
        422,
    ]
    for response in responses[:4]:
        assert response.json() == INVALID
    for response in responses[4:]:
        assert response.json()["code"] == "invalid_request"
        assert "x" * 20 not in response.text

    with engine.connect() as conn:
        pending_row = conn.execute(
            text(
                "SELECT accepted_at, accepted_user_id FROM invitations WHERE id = :id"
            ),
            {"id": pending["id"]},
        ).one()
        disabled_row = conn.execute(
            text(
                "SELECT accepted_at, accepted_user_id FROM invitations WHERE id = :id"
            ),
            {"id": disabled["id"]},
        ).one()
        assert pending_row.accepted_at is None and disabled_row.accepted_at is None
        assert (
            conn.execute(
                text("SELECT count(*) FROM users WHERE email_normalized = :email"),
                {"email": "pending@example.test"},
            ).scalar_one()
            == 0
        )
        assert (
            conn.execute(
                text("SELECT count(*) FROM users WHERE email_normalized = :email"),
                {"email": "expired@example.test"},
            ).scalar_one()
            == 0
        )
        assert (
            conn.execute(
                text(
                    "SELECT count(*) FROM memberships WHERE user_id = "
                    "(SELECT id FROM users WHERE email_normalized = 'disabled@example.test')"
                )
            ).scalar_one()
            == 0
        )


def test_accept_rate_limits_each_peer_and_writes_nothing(scenario):
    app, _, _, engine = scenario
    with TestClient(app, base_url=ORIGIN) as public:
        for _ in range(10):
            assert accept(public, "x" * 43).status_code == 401
        limited = accept(public, "x" * 43)
    assert limited.status_code == 429
    assert limited.json()["code"] == "invitation_limited"
    assert int(limited.headers["Retry-After"]) > 0
    assert count(engine, "invitations") == 0
    assert count(engine, "users") == 3


def test_accept_reuses_existing_user_and_scopes_the_membership(scenario):
    app, ids, emails, engine = scenario
    from app.auth.domain import hash_password, verify_password

    existing_password = "existing synthetic password"
    with engine.begin() as conn:
        user_id = uuid4()
        conn.execute(
            text(
                "INSERT INTO users (id, email_normalized, password_hash) "
                "VALUES (:id, 'existing@example.test', :password)"
            ),
            {"id": user_id, "password": hash_password(existing_password)},
        )
        conn.execute(
            text(
                "INSERT INTO memberships (id, tenant_id, user_id, role) "
                "VALUES (gen_random_uuid(), :tenant, :user, 'teacher')"
            ),
            {"tenant": ids["south"], "user": user_id},
        )
    with ExitStack() as stack:
        admin = stack.enter_context(TestClient(app, base_url=ORIGIN))
        csrf = login(admin, emails["admin"], ids["north"])
        director = invite(
            admin, ids["north"], csrf, "Existing@Example.test", "director"
        ).json()
        curator = invite(
            admin, ids["north"], csrf, "curator@example.test", "curator"
        ).json()
    public = TestClient(app, base_url=ORIGIN)
    assert accept(public, director["token"], "replacement password").json() == {
        "tenant_id": str(ids["north"]),
        "email": "existing@example.test",
        "roles": ["director"],
    }
    assert accept(public, curator["token"], "curator password 123").json() == {
        "tenant_id": str(ids["north"]),
        "email": "curator@example.test",
        "roles": ["curator"],
    }
    with engine.connect() as conn:
        roles = conn.execute(
            text(
                "SELECT tenant_id, role FROM memberships WHERE user_id = :user "
                "ORDER BY tenant_id, role"
            ),
            {"user": user_id},
        ).all()
        stored = conn.execute(
            text("SELECT password_hash FROM users WHERE id = :user"),
            {"user": user_id},
        ).scalar_one()
    assert {(row.tenant_id, row.role) for row in roles} == {
        (ids["south"], "teacher"),
        (ids["north"], "director"),
    }
    assert len(roles) == 2
    assert verify_password(stored, existing_password)
    assert not verify_password(stored, "replacement password")

    with ExitStack() as stack:
        old_password = stack.enter_context(TestClient(app, base_url=ORIGIN))
        new_password = stack.enter_context(TestClient(app, base_url=ORIGIN))
        south = stack.enter_context(TestClient(app, base_url=ORIGIN))
        allowed = old_password.post(
            f"{API}/auth/login",
            json={
                "email": "existing@example.test",
                "password": existing_password,
                "tenant_id": str(ids["north"]),
            },
            headers={"Origin": ORIGIN},
        )
        denied = new_password.post(
            f"{API}/auth/login",
            json={
                "email": "existing@example.test",
                "password": "replacement password",
                "tenant_id": str(ids["north"]),
            },
            headers={"Origin": ORIGIN},
        )
        south_login = south.post(
            f"{API}/auth/login",
            json={
                "email": "existing@example.test",
                "password": existing_password,
                "tenant_id": str(ids["south"]),
            },
            headers={"Origin": ORIGIN},
        )
    assert allowed.status_code == 200
    assert allowed.json()["roles"] == ["director"]
    assert denied.status_code == 401
    assert south_login.status_code == 200
    assert south_login.json()["roles"] == ["teacher"]


def test_acceptance_sets_password_for_existing_user_without_hash(scenario):
    app, ids, emails, engine = scenario
    with ExitStack() as stack:
        admin = stack.enter_context(TestClient(app, base_url=ORIGIN))
        public = stack.enter_context(TestClient(app, base_url=ORIGIN))
        csrf = login(admin, emails["admin"], ids["north"])
        created = invite(admin, ids["north"], csrf, "nohash@example.test", "teacher")
        assert created.status_code == 201
        with engine.begin() as conn:
            conn.execute(
                text(
                    "INSERT INTO users (id, email_normalized) "
                    "VALUES (:id, 'nohash@example.test')"
                ),
                {"id": uuid4()},
            )
        accepted = accept(public, created.json()["token"], "new password 123")
        assert accepted.status_code == 200
        login_response = public.post(
            f"{API}/auth/login",
            json={
                "email": "nohash@example.test",
                "password": "new password 123",
                "tenant_id": str(ids["north"]),
            },
            headers={"Origin": ORIGIN},
        )
    assert login_response.status_code == 200
    assert login_response.json()["roles"] == ["teacher"]


def test_expired_pending_invitation_can_be_replaced(scenario):
    app, ids, emails, engine = scenario
    with ExitStack() as stack:
        admin = stack.enter_context(TestClient(app, base_url=ORIGIN))
        public = stack.enter_context(TestClient(app, base_url=ORIGIN))
        csrf = login(admin, emails["admin"], ids["north"])
        first = invite(admin, ids["north"], csrf, "expired@example.test", "teacher")
        assert first.status_code == 201
        with engine.begin() as conn:
            conn.execute(
                text(
                    "UPDATE invitations SET expires_at = now() - interval '1 second' "
                    "WHERE id = :id"
                ),
                {"id": first.json()["id"]},
            )
        second = invite(admin, ids["north"], csrf, "expired@example.test", "teacher")
        assert second.status_code == 201
        assert second.json()["token"] != first.json()["token"]
        old = accept(public, first.json()["token"])
        new = accept(public, second.json()["token"])
    assert old.status_code == 401
    assert new.status_code == 200


def test_limiter_is_shared_between_login_and_acceptance(scenario):
    app, ids, emails, engine = scenario
    with TestClient(app, base_url=ORIGIN) as public:
        for _ in range(5):
            failed = public.post(
                f"{API}/auth/login",
                json={
                    "email": emails["admin"],
                    "password": "wrong password",
                    "tenant_id": str(ids["north"]),
                },
                headers={"Origin": ORIGIN},
            )
            assert failed.status_code == 401
        for _ in range(5):
            assert accept(public, "x" * 43).status_code == 401
        limited = accept(public, "x" * 43)
        assert limited.status_code == 429
        assert limited.json()["code"] == "invitation_limited"
        limited_login = public.post(
            f"{API}/auth/login",
            json={
                "email": emails["admin"],
                "password": "wrong password",
                "tenant_id": str(ids["north"]),
            },
            headers={"Origin": ORIGIN},
        )
        assert limited_login.status_code == 429
        assert limited_login.json()["code"] == "login_limited"


def test_all_invitable_roles_and_admin_rejection(scenario):
    app, ids, emails, engine = scenario
    with TestClient(app, base_url=ORIGIN) as admin:
        csrf = login(admin, emails["admin"], ids["north"])
        for role in ("director", "teacher", "supervisor", "committee", "curator"):
            created = invite(
                admin, ids["north"], csrf, f"{role}@roles.example.test", role
            )
            assert created.status_code == 201
            assert created.json()["role"] == role
        rejected = invite(
            admin, ids["north"], csrf, "admin@roles.example.test", "admin"
        )
    assert rejected.status_code == 422
    assert rejected.json()["code"] == "invalid_request"


def test_foreign_and_unknown_tenant_are_indistinguishable(scenario):
    app, ids, emails, engine = scenario
    with TestClient(app, base_url=ORIGIN) as admin:
        csrf = login(admin, emails["admin"], ids["north"])
        foreign = admin.get(f"{API}/tenants/{ids['south']}/invitations")
        unknown = admin.get(f"{API}/tenants/{uuid4()}/invitations")
        assert foreign.status_code == unknown.status_code == 404
        assert foreign.json() == unknown.json()
        foreign_write = invite(
            admin, ids["south"], csrf, "probe@example.test", "teacher"
        )
        unknown_write = invite(admin, uuid4(), csrf, "probe@example.test", "teacher")
        assert foreign_write.status_code == unknown_write.status_code == 404
        assert foreign_write.json() == unknown_write.json()
        assert count(engine, "invitations") == 0
