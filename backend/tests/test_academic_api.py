from contextlib import ExitStack
from os import environ
from pathlib import Path
from uuid import uuid4

import pytest
from alembic import command
from alembic.config import Config
from fastapi.testclient import TestClient
from sqlalchemy import create_engine, text
from sqlalchemy.exc import IntegrityError

ORIGIN = "https://demo.example.test"
PASSWORD = "synthetic test credential"
API = "/api/v1"


@pytest.fixture
def scenario():
    url = environ.get("TEST_DATABASE_URL")
    if not url:
        pytest.skip("Set TEST_DATABASE_URL to a disposable PostgreSQL database")

    from app.auth.domain import hash_password
    from app.main import create_app

    schema = f"academics_test_{uuid4().hex}"
    admin = create_engine(url, hide_parameters=True)
    engine = create_engine(
        url, hide_parameters=True, connect_args={"options": f"-csearch_path={schema}"}
    )
    with admin.begin() as conn:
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
                    "south_admin",
                )
            }
            users = {
                "admin": "admin@example.test",
                "teacher": "teacher@example.test",
                "teacher2": "teacher2@example.test",
                "director": "director@example.test",
                "supervisor": "supervisor@example.test",
                "committee": "committee@example.test",
                "south_admin": "south@example.test",
            }
            conn.execute(
                text(
                    "INSERT INTO tenants (id, slug, name) VALUES "
                    "(:north, 'north', 'Synthetic North'), (:south, 'south', 'Synthetic South')"
                ),
                ids,
            )
            for key, email in users.items():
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
            roles = {
                "admin": ("north", "admin"),
                "teacher": ("north", "teacher"),
                "teacher2": ("north", "teacher"),
                "director": ("north", "director"),
                "supervisor": ("north", "supervisor"),
                "committee": ("north", "committee"),
                "south_admin": ("south", "admin"),
            }
            for key, (tenant, role) in roles.items():
                conn.execute(
                    text(
                        "INSERT INTO memberships (id, tenant_id, user_id, role) "
                        "VALUES (:id, :tenant, :user, :role)"
                    ),
                    {
                        "id": uuid4(),
                        "tenant": ids[tenant],
                        "user": ids[key],
                        "role": role,
                    },
                )
        app = create_app(auth_engine=engine, auth_origin=ORIGIN)
        yield app, ids, users, engine
    finally:
        engine.dispose()
        with admin.begin() as conn:
            conn.exec_driver_sql(f"DROP SCHEMA {schema} CASCADE")
        admin.dispose()


def login(client: TestClient, email: str, tenant_id) -> str:
    response = client.post(
        f"{API}/auth/login",
        json={"email": email, "password": PASSWORD, "tenant_id": str(tenant_id)},
        headers={"Origin": ORIGIN},
    )
    assert response.status_code == 200
    return response.json()["csrf_token"]


def write_headers(csrf: str) -> dict[str, str]:
    return {"Origin": ORIGIN, "X-CSRF-Token": csrf}


def test_subject_creation_requires_admin_and_uses_tenant_scope(scenario):
    app, ids, users, _ = scenario
    with ExitStack() as stack:
        admin = stack.enter_context(TestClient(app, base_url=ORIGIN))
        teacher = stack.enter_context(TestClient(app, base_url=ORIGIN))
        admin_csrf = login(admin, users["admin"], ids["north"])
        teacher_csrf = login(teacher, users["teacher"], ids["north"])
        path = f"{API}/tenants/{ids['north']}/subjects"

        created = admin.post(
            path,
            json={"code": "MATH", "name": "Mathematics"},
            headers=write_headers(admin_csrf),
        )
        assert created.status_code == 201
        assert created.json()["code"] == "MATH"

        duplicate = admin.post(
            path,
            json={"code": "MATH", "name": "Other"},
            headers=write_headers(admin_csrf),
        )
        assert duplicate.status_code == 409
        assert duplicate.json()["code"] == "subject_exists"

        denied = teacher.post(
            path,
            json={"code": "SCI", "name": "Science"},
            headers=write_headers(teacher_csrf),
        )
        assert denied.status_code == 403
        assert denied.json()["code"] == "permission_denied"

        listed = teacher.get(path)
        assert listed.status_code == 200
        assert [subject["code"] for subject in listed.json()] == ["MATH"]


def test_group_scope_and_csrf_and_cross_tenant_isolation(scenario):
    app, ids, users, engine = scenario
    with ExitStack() as stack:
        admin = stack.enter_context(TestClient(app, base_url=ORIGIN))
        teacher = stack.enter_context(TestClient(app, base_url=ORIGIN))
        teacher2 = stack.enter_context(TestClient(app, base_url=ORIGIN))
        director = stack.enter_context(TestClient(app, base_url=ORIGIN))
        supervisor = stack.enter_context(TestClient(app, base_url=ORIGIN))
        south = stack.enter_context(TestClient(app, base_url=ORIGIN))
        admin_csrf = login(admin, users["admin"], ids["north"])
        teacher_csrf = login(teacher, users["teacher"], ids["north"])
        teacher2_csrf = login(teacher2, users["teacher2"], ids["north"])
        login(director, users["director"], ids["north"])
        login(supervisor, users["supervisor"], ids["north"])
        south_csrf = login(south, users["south_admin"], ids["south"])

        north = f"{API}/tenants/{ids['north']}"
        south_path = f"{API}/tenants/{ids['south']}"
        subject = admin.post(
            f"{north}/subjects",
            json={"code": "MATH", "name": "Mathematics"},
            headers=write_headers(admin_csrf),
        ).json()
        south_subject = south.post(
            f"{south_path}/subjects",
            json={"code": "MATH", "name": "Mathematics"},
            headers=write_headers(south_csrf),
        ).json()

        group = {
            "subject_id": subject["id"],
            "school_year": 2026,
            "grade": "7",
            "section": "A",
        }
        missing_csrf = teacher.post(
            f"{north}/groups", json=group, headers={"Origin": ORIGIN}
        )
        assert missing_csrf.status_code == 403
        assert missing_csrf.json()["code"] == "invalid_csrf"

        teacher_group = teacher.post(
            f"{north}/groups", json=group, headers=write_headers(teacher_csrf)
        )
        assert teacher_group.status_code == 201
        teacher_group_id = teacher_group.json()["id"]

        second_group = teacher2.post(
            f"{north}/groups",
            json=group | {"section": "B"},
            headers=write_headers(teacher2_csrf),
        )
        assert second_group.status_code == 201

        own = teacher.get(f"{north}/groups").json()
        assert [item["id"] for item in own] == [teacher_group_id]

        director_response = director.get(f"{north}/groups")
        assert director_response.status_code == 200, director_response.text
        all_groups = director_response.json()
        assert {item["id"] for item in all_groups} == {
            teacher_group_id,
            second_group.json()["id"],
        }

        denied = supervisor.get(f"{north}/groups")
        assert denied.status_code == 403

        cross_tenant = admin.get(f"{south_path}/groups")
        assert cross_tenant.status_code == 404
        assert cross_tenant.json()["code"] == "tenant_not_found"

        foreign_subject = teacher.post(
            f"{north}/groups",
            json=group | {"subject_id": south_subject["id"]},
            headers=write_headers(teacher_csrf),
        )
        assert foreign_subject.status_code == 404
        assert foreign_subject.json()["code"] == "subject_not_found"

        invalid = teacher.post(
            f"{north}/groups",
            json=group | {"school_year": 0},
            headers=write_headers(teacher_csrf),
        )
        assert invalid.status_code == 422
        assert invalid.json()["code"] == "invalid_request"

        with engine.begin() as conn:
            conn.execute(
                text("DELETE FROM memberships WHERE user_id = :user"),
                {"user": ids["teacher"]},
            )
        revoked = teacher.get(f"{north}/groups")
        assert revoked.status_code == 401


def _digest(engine):
    from hashlib import sha256

    with engine.connect() as conn:
        rows = conn.execute(
            text(
                "SELECT id, tenant_id, subject_id, owner_user_id, school_year, grade, section "
                "FROM groups ORDER BY id"
            )
        ).all()
        subjects = conn.execute(
            text("SELECT id, tenant_id, code, name FROM subjects ORDER BY id")
        ).all()
    return sha256((repr(rows) + repr(subjects)).encode()).hexdigest()


def test_cross_tenant_and_foreign_ids_are_indistinguishable(scenario):
    from uuid import uuid4

    app, ids, users, engine = scenario
    with ExitStack() as stack:
        admin = stack.enter_context(TestClient(app, base_url=ORIGIN))
        csrf = login(admin, users["admin"], ids["north"])
        north = f"{API}/tenants/{ids['north']}"
        south = f"{API}/tenants/{ids['south']}"
        admin.post(
            f"{north}/subjects",
            json={"code": "MATH", "name": "Math"},
            headers=write_headers(csrf),
        )
        before = _digest(engine)
        real = admin.get(f"{south}/subjects")
        unknown = admin.get(f"{API}/tenants/{uuid4()}/subjects")
        assert real.status_code == unknown.status_code == 404
        assert (
            real.json()
            == unknown.json()
            == {
                "code": "tenant_not_found",
                "message": "Institution not found",
                "request_id": None,
                "details": None,
            }
        )
        foreign = admin.post(
            f"{north}/groups",
            json={
                "subject_id": str(uuid4()),
                "school_year": 2026,
                "grade": "7",
                "section": "A",
            },
            headers=write_headers(csrf),
        )
        assert foreign.status_code == 404
        assert foreign.json()["code"] == "subject_not_found"
        assert _digest(engine) == before


def test_write_csrf_is_session_bound_and_origin_checked(scenario):
    app, ids, users, _ = scenario
    with ExitStack() as stack:
        admin = stack.enter_context(TestClient(app, base_url=ORIGIN))
        teacher = stack.enter_context(TestClient(app, base_url=ORIGIN))
        admin_csrf = login(admin, users["admin"], ids["north"])
        teacher_csrf = login(teacher, users["teacher"], ids["north"])
        body = {"code": "SCI", "name": "Science"}
        path = f"{API}/tenants/{ids['north']}/subjects"

        assert (
            admin.post(path, json=body, headers={"X-CSRF-Token": admin_csrf}).json()[
                "code"
            ]
            == "invalid_origin"
        )
        assert (
            admin.post(
                path,
                json=body,
                headers={"Origin": "https://evil.test", "X-CSRF-Token": admin_csrf},
            ).json()["code"]
            == "invalid_origin"
        )
        assert (
            admin.post(path, json=body, headers={"Origin": ORIGIN}).json()["code"]
            == "invalid_csrf"
        )
        crossed = teacher.post(path, json=body, headers=write_headers(admin_csrf))
        assert crossed.status_code == 403
        assert crossed.json()["code"] == "invalid_csrf"
        denied = teacher.post(path, json=body, headers=write_headers(teacher_csrf))
        assert denied.status_code == 403
        assert denied.json()["code"] == "permission_denied"


def test_role_matrix_and_committee_denial(scenario):
    app, ids, users, _ = scenario
    with ExitStack() as stack:
        committee = stack.enter_context(TestClient(app, base_url=ORIGIN))
        supervisor = stack.enter_context(TestClient(app, base_url=ORIGIN))
        committee_csrf = login(committee, users["committee"], ids["north"])
        supervisor_csrf = login(supervisor, users["supervisor"], ids["north"])
        path = f"{API}/tenants/{ids['north']}/groups"
        body = {
            "subject_id": str(uuid4()),
            "school_year": 2026,
            "grade": "7",
            "section": "A",
        }
        for client, csrf in (
            (committee, committee_csrf),
            (supervisor, supervisor_csrf),
        ):
            assert client.get(path).status_code == 403
            denied = client.post(path, json=body, headers=write_headers(csrf))
            assert denied.status_code == 403
            assert denied.json()["code"] == "permission_denied"


def test_revocation_is_tenant_bound(scenario):
    from sqlalchemy import text as sql_text

    app, ids, users, engine = scenario
    with ExitStack() as stack:
        client = stack.enter_context(TestClient(app, base_url=ORIGIN))
        csrf = login(client, users["teacher"], ids["north"])
        with engine.begin() as conn:
            conn.execute(
                sql_text(
                    "INSERT INTO memberships (id, tenant_id, user_id, role) "
                    "VALUES (:id, :tenant, :user, 'teacher')"
                ),
                {"id": uuid4(), "tenant": ids["south"], "user": ids["teacher"]},
            )
        assert client.get(f"{API}/tenants/{ids['north']}/groups").status_code == 200
        assert (
            client.get(f"{API}/tenants/{ids['south']}/groups").json()["code"]
            == "tenant_not_found"
        )
        with engine.begin() as conn:
            conn.execute(
                sql_text(
                    "DELETE FROM memberships WHERE user_id = :user AND tenant_id = :tenant"
                ),
                {"user": ids["teacher"], "tenant": ids["north"]},
            )
        assert client.get(f"{API}/tenants/{ids['north']}/groups").status_code == 401
        denied = client.post(
            f"{API}/tenants/{ids['north']}/groups",
            json={
                "subject_id": str(uuid4()),
                "school_year": 2026,
                "grade": "7",
                "section": "A",
            },
            headers=write_headers(csrf),
        )
        assert denied.status_code == 401


ROSTER = "nie,first_name,last_name\n00123,Ana,López\n00124,Luis,Pérez\n"


def test_roster_preview_confirm_and_retry_preserve_nie(scenario):
    app, ids, users, engine = scenario
    with ExitStack() as stack:
        admin = stack.enter_context(TestClient(app, base_url=ORIGIN))
        teacher = stack.enter_context(TestClient(app, base_url=ORIGIN))
        teacher2 = stack.enter_context(TestClient(app, base_url=ORIGIN))
        admin_csrf = login(admin, users["admin"], ids["north"])
        teacher_csrf = login(teacher, users["teacher"], ids["north"])
        teacher2_csrf = login(teacher2, users["teacher2"], ids["north"])
        north = f"{API}/tenants/{ids['north']}"
        subject = admin.post(
            f"{north}/subjects",
            json={"code": "MATH", "name": "Mathematics"},
            headers=write_headers(admin_csrf),
        ).json()
        group_id = teacher.post(
            f"{north}/groups",
            json={
                "subject_id": subject["id"],
                "school_year": 2026,
                "grade": "7",
                "section": "A",
            },
            headers=write_headers(teacher_csrf),
        ).json()["id"]
        imports = f"{north}/groups/{group_id}/imports"
        csv_headers = {"Content-Type": "text/csv"}

        preview = teacher.post(
            imports + "?mode=preview",
            content=ROSTER.encode(),
            headers=write_headers(teacher_csrf) | csv_headers,
        )
        assert preview.status_code == 200
        assert preview.json()["summary"] == {
            "rows": 2,
            "valid": 2,
            "errors": 0,
            "new_students": 2,
            "enrolled": 0,
            "already_enrolled": 0,
        }
        assert [row["status"] for row in preview.json()["rows"]] == ["new", "new"]
        with engine.connect() as conn:
            assert conn.scalar(text("SELECT count(*) FROM students")) == 0

        confirm = teacher.post(
            imports + "?mode=confirm",
            content=ROSTER.encode(),
            headers=write_headers(teacher_csrf) | csv_headers,
        )
        assert confirm.status_code == 200
        assert confirm.json()["summary"] == {
            "rows": 2,
            "valid": 2,
            "errors": 0,
            "new_students": 2,
            "enrolled": 2,
            "already_enrolled": 0,
        }
        with engine.connect() as conn:
            assert conn.execute(
                text("SELECT external_id FROM students ORDER BY external_id")
            ).scalars().all() == ["00123", "00124"]
            assert conn.scalar(text("SELECT count(*) FROM enrollments")) == 2

        retry = teacher.post(
            imports + "?mode=confirm",
            content=ROSTER.encode(),
            headers=write_headers(teacher_csrf) | csv_headers,
        )
        assert retry.status_code == 200
        assert retry.json()["summary"] == {
            "rows": 2,
            "valid": 2,
            "errors": 0,
            "new_students": 0,
            "enrolled": 0,
            "already_enrolled": 2,
        }
        with engine.connect() as conn:
            assert conn.scalar(text("SELECT count(*) FROM enrollments")) == 2

        duplicate = "nie,first_name,last_name\n00123,Ana,López\n00123,Otra,Persona\n"
        duplicate_preview = teacher.post(
            imports + "?mode=preview",
            content=duplicate.encode(),
            headers=write_headers(teacher_csrf) | csv_headers,
        )
        assert duplicate_preview.status_code == 200
        assert duplicate_preview.json()["rows"][1]["errors"] == ["duplicate_nie"]
        assert duplicate_preview.json()["summary"]["errors"] == 1
        duplicate_confirm = teacher.post(
            imports + "?mode=confirm",
            content=duplicate.encode(),
            headers=write_headers(teacher_csrf) | csv_headers,
        )
        assert duplicate_confirm.status_code == 422
        assert duplicate_confirm.json()["code"] == "import_invalid"
        with engine.connect() as conn:
            assert conn.scalar(text("SELECT count(*) FROM students")) == 2
            assert conn.scalar(text("SELECT count(*) FROM enrollments")) == 2

        denied = teacher2.post(
            imports + "?mode=confirm",
            content=ROSTER.encode(),
            headers=write_headers(teacher2_csrf) | csv_headers,
        )
        assert denied.status_code == 403

        no_csrf = teacher.post(
            imports + "?mode=preview",
            content=ROSTER.encode(),
            headers={"Origin": ORIGIN} | csv_headers,
        )
        assert no_csrf.status_code == 403
        assert no_csrf.json()["code"] == "invalid_csrf"

        admin_import = admin.post(
            imports + "?mode=confirm",
            content="nie,first_name,last_name\n00125,Carla,Rivas\n".encode(),
            headers=write_headers(admin_csrf) | csv_headers,
        )
        assert admin_import.status_code == 200
        assert admin_import.json()["summary"]["enrolled"] == 1
        with engine.connect() as conn:
            assert conn.scalar(text("SELECT count(*) FROM enrollments")) == 3


def _roster_digest(engine):
    from hashlib import sha256

    with engine.connect() as conn:
        students = conn.execute(
            text(
                "SELECT id, tenant_id, external_id, first_name, last_name "
                "FROM students ORDER BY id"
            )
        ).all()
        enrollments = conn.execute(
            text(
                "SELECT id, tenant_id, group_id, student_id FROM enrollments ORDER BY id"
            )
        ).all()
    return sha256((repr(students) + repr(enrollments)).encode()).hexdigest()


def _roster_setup(scenario):
    app, ids, users, engine = scenario
    stack = ExitStack()
    admin = stack.enter_context(TestClient(app, base_url=ORIGIN))
    teacher = stack.enter_context(TestClient(app, base_url=ORIGIN))
    teacher2 = stack.enter_context(TestClient(app, base_url=ORIGIN))
    south = stack.enter_context(TestClient(app, base_url=ORIGIN))
    admin_csrf = login(admin, users["admin"], ids["north"])
    teacher_csrf = login(teacher, users["teacher"], ids["north"])
    teacher2_csrf = login(teacher2, users["teacher2"], ids["north"])
    south_csrf = login(south, users["south_admin"], ids["south"])
    north = f"{API}/tenants/{ids['north']}"
    south_path = f"{API}/tenants/{ids['south']}"
    north_subject = admin.post(
        f"{north}/subjects",
        json={"code": "MATH", "name": "Mathematics"},
        headers=write_headers(admin_csrf),
    ).json()
    south_subject = south.post(
        f"{south_path}/subjects",
        json={"code": "MATH", "name": "Mathematics"},
        headers=write_headers(south_csrf),
    ).json()
    group = teacher.post(
        f"{north}/groups",
        json={
            "subject_id": north_subject["id"],
            "school_year": 2026,
            "grade": "7",
            "section": "A",
        },
        headers=write_headers(teacher_csrf),
    ).json()
    south_group = south.post(
        f"{south_path}/groups",
        json={
            "subject_id": south_subject["id"],
            "school_year": 2026,
            "grade": "7",
            "section": "A",
        },
        headers=write_headers(south_csrf),
    ).json()
    return (
        stack,
        {
            "admin": admin,
            "teacher": teacher,
            "teacher2": teacher2,
            "south": south,
        },
        {
            "admin": admin_csrf,
            "teacher": teacher_csrf,
            "teacher2": teacher2_csrf,
            "south": south_csrf,
        },
        engine,
        f"{north}/groups/{group['id']}/imports",
        group,
        south_group,
        south_path,
    )


def _import(client, path, csrf, body, mode):
    return client.post(
        f"{path}?mode={mode}",
        content=body if isinstance(body, bytes) else body.encode(),
        headers=write_headers(csrf) | {"Content-Type": "text/csv"},
    )


def test_roster_preview_and_invalid_confirm_never_write(scenario):
    stack, clients, tokens, engine, imports, _, _, _ = _roster_setup(scenario)
    admin, csrf = clients["admin"], tokens["admin"]
    with stack:
        before = _roster_digest(engine)
        preview = _import(
            admin,
            imports,
            csrf,
            "nie,first_name,last_name\n00123,Ana,Lopez\n",
            "preview",
        )
        assert preview.status_code == 200
        assert preview.json()["summary"]["new_students"] == 1
        assert preview.json()["summary"]["enrolled"] == 0
        assert _roster_digest(engine) == before

        duplicate = "nie,first_name,last_name\nA1,Ana,Lopez\nA1,Otra,Persona\n"
        assert _import(admin, imports, csrf, duplicate, "preview").json()["rows"][1][
            "errors"
        ] == ["duplicate_nie"]
        assert _import(admin, imports, csrf, duplicate, "confirm").status_code == 422
        assert _roster_digest(engine) == before

        four = "nie,first_name,last_name\nA2,Ana,Lopez,extra\n"
        assert _import(admin, imports, csrf, four, "preview").json()["rows"][0][
            "errors"
        ] == ["expected_three_columns"]
        assert _import(admin, imports, csrf, four, "confirm").status_code == 422
        assert _roster_digest(engine) == before

        for body in (
            b"",
            b"nie,first_name,last_name\n",
            b"nie,first_name,last_name\n,,\n",
            b"nie,nombre,apellido\nA3,Ana,Lopez\n",
        ):
            response = _import(admin, imports, csrf, body, "preview")
            assert response.status_code == 422
            assert response.json()["code"] == "invalid_import"
        assert _roster_digest(engine) == before

        rows = [f"W{index:05d},Nombre{index},Apellido{index}" for index in range(1001)]
        too_many = _import(
            admin,
            imports,
            csrf,
            "nie,first_name,last_name\n" + "\n".join(rows) + "\n",
            "preview",
        )
        assert too_many.status_code == 422
        assert too_many.json()["message"] == "import has too many rows"
        over = _import(
            admin,
            imports,
            csrf,
            b"nie,first_name,last_name\n" + b"Z" * 1_048_576,
            "preview",
        )
        assert over.status_code == 422
        assert over.json()["message"] == "import too large"

        oversized_field = (
            b"nie,first_name,last_name\n001," + b"A" * 131_073 + b",Lopez\n"
        )
        field_response = _import(admin, imports, csrf, oversized_field, "preview")
        assert field_response.status_code == 422
        assert field_response.json()["code"] == "invalid_import"

        bom_crlf = (
            b"\xef\xbb\xbfNIE,First_Name,Last_Name\r\n"
            b"00124,Jos\xc3\xa9 \xc3\x81ngel,Mu\xc3\xb1oz\r\n"
        )
        assert _import(admin, imports, csrf, bom_crlf, "preview").status_code == 200
        confirmed = _import(admin, imports, csrf, bom_crlf, "confirm")
        assert confirmed.status_code == 200
        assert confirmed.json()["rows"][0]["nie"] == "00124"
        with engine.connect() as conn:
            assert tuple(
                conn.execute(
                    text("SELECT external_id, first_name, last_name FROM students")
                ).one()
            ) == ("00124", "José Ángel", "Muñoz")


def test_roster_cross_tenant_scope_roles_and_csrf(scenario):
    stack, clients, tokens, engine, imports, group, south_group, south_path = (
        _roster_setup(scenario)
    )
    admin, teacher2, south = clients["admin"], clients["teacher2"], clients["south"]
    north_tenant, south_tenant = scenario[1]["north"], scenario[1]["south"]
    with stack:
        assert (
            _import(
                admin,
                imports,
                tokens["admin"],
                "nie,first_name,last_name\nN1,Ana,Lopez\n",
                "confirm",
            ).status_code
            == 200
        )
        before = _roster_digest(engine)
        body = "nie,first_name,last_name\nX1,Ana,Lopez\n"
        assert (
            _import(teacher2, imports, tokens["teacher2"], body, "confirm").status_code
            == 403
        )
        assert (
            _import(south, imports, tokens["south"], body, "confirm").status_code == 404
        )
        assert (
            _import(
                admin,
                f"{API}/tenants/{north_tenant}/groups/{south_group['id']}/imports",
                tokens["admin"],
                body,
                "confirm",
            ).status_code
            == 404
        )
        cross = _import(admin, imports, tokens["south"], body, "confirm")
        assert cross.status_code == 403
        assert cross.json()["code"] == "invalid_csrf"
        assert _roster_digest(engine) == before

        owns = f"{south_path}/groups/{south_group['id']}/imports"
        assert _import(south, owns, tokens["south"], body, "confirm").status_code == 200
        assert _roster_digest(engine) != before

        with engine.connect() as conn:
            north_student = conn.execute(
                text("SELECT id FROM students WHERE tenant_id = :tenant"),
                {"tenant": north_tenant},
            ).one()
        rejected = 0
        for tenant, group_id, student_id in (
            (north_tenant, south_group["id"], north_student.id),
            (south_tenant, group["id"], north_student.id),
        ):
            try:
                with engine.begin() as conn:
                    conn.execute(
                        text(
                            "INSERT INTO enrollments (id, tenant_id, group_id, student_id) "
                            "VALUES (gen_random_uuid(), :tenant, :group, :student)"
                        ),
                        {"tenant": tenant, "group": group_id, "student": student_id},
                    )
            except IntegrityError:
                rejected += 1
        assert rejected == 2


def test_roster_confirm_reflects_persisted_names(scenario):
    stack, clients, tokens, engine, imports, _, _, _ = _roster_setup(scenario)
    admin = clients["admin"]
    with stack:
        assert (
            _import(
                admin,
                imports,
                tokens["admin"],
                "nie,first_name,last_name\n00123,Ana,Lopez\n",
                "confirm",
            ).status_code
            == 200
        )
        second = _import(
            admin,
            imports,
            tokens["admin"],
            "nie,first_name,last_name\n00123,Ana Maria,Lopez Diaz\n",
            "confirm",
        )
        assert second.status_code == 200
        echoed = second.json()["rows"][0]
        with engine.connect() as conn:
            stored = conn.execute(
                text(
                    "SELECT first_name, last_name FROM students "
                    "WHERE external_id = '00123'"
                )
            ).one()
        assert (echoed["first_name"], echoed["last_name"]) == tuple(stored)


def test_accommodation_is_validated_and_scoped(scenario):
    stack, clients, tokens, engine, imports, group, _, _ = _roster_setup(scenario)
    admin, teacher, teacher2, south = (
        clients["admin"],
        clients["teacher"],
        clients["teacher2"],
        clients["south"],
    )
    ids = scenario[1]
    north = f"{API}/tenants/{ids['north']}"
    enrollments = f"{north}/groups/{group['id']}/enrollments"
    with stack:
        assert (
            _import(
                admin,
                imports,
                tokens["admin"],
                "nie,first_name,last_name\n00123,Ana,Lopez\n",
                "confirm",
            ).status_code
            == 200
        )
        listing = teacher.get(enrollments)
        assert listing.status_code == 200
        assert listing.json()[0]["accommodation"] == {
            "extra_time_percent": 0,
            "read_aloud": False,
        }
        student_id = listing.json()[0]["student_id"]
        target = f"{enrollments}/{student_id}/accommodation"

        updated = teacher.put(
            target,
            json={"extra_time_percent": 25, "read_aloud": True},
            headers=write_headers(tokens["teacher"]),
        )
        assert updated.status_code == 200
        assert updated.json()["accommodation"] == {
            "extra_time_percent": 25,
            "read_aloud": True,
        }
        assert teacher.get(enrollments).json()[0]["accommodation"] == {
            "extra_time_percent": 25,
            "read_aloud": True,
        }
        with engine.connect() as conn:
            assert (
                conn.scalar(
                    text("SELECT accommodation->>'extra_time_percent' FROM enrollments")
                )
                == "25"
            )

        diagnosis = teacher.put(
            target,
            json={
                "extra_time_percent": 25,
                "read_aloud": True,
                "diagnosis": "private",
            },
            headers=write_headers(tokens["teacher"]),
        )
        assert diagnosis.status_code == 422
        over = teacher.put(
            target,
            json={"extra_time_percent": 101, "read_aloud": False},
            headers=write_headers(tokens["teacher"]),
        )
        assert over.status_code == 422
        for payload in (
            {"extra_time_percent": True, "read_aloud": False},
            {"extra_time_percent": "25", "read_aloud": False},
        ):
            coerced = teacher.put(
                target,
                json=payload,
                headers=write_headers(tokens["teacher"]),
            )
            assert coerced.status_code == 422
        no_csrf = teacher.put(
            target,
            json={"extra_time_percent": 10, "read_aloud": False},
            headers={"Origin": ORIGIN},
        )
        assert no_csrf.status_code == 403
        assert no_csrf.json()["code"] == "invalid_csrf"
        not_owner = teacher2.put(
            target,
            json={"extra_time_percent": 10, "read_aloud": False},
            headers=write_headers(tokens["teacher2"]),
        )
        assert not_owner.status_code == 403
        denied_read = teacher2.get(enrollments)
        assert denied_read.status_code == 403
        cross_tenant = south.put(
            target,
            json={"extra_time_percent": 10, "read_aloud": False},
            headers=write_headers(tokens["south"]),
        )
        assert cross_tenant.status_code == 404
        assert cross_tenant.json()["code"] == "tenant_not_found"

        with engine.connect() as conn:
            assert (
                conn.scalar(
                    text("SELECT accommodation->>'extra_time_percent' FROM enrollments")
                )
                == "25"
            )

        with engine.begin() as conn:
            conn.execute(
                text("UPDATE enrollments SET accommodation = CAST(:value AS jsonb)"),
                {"value": '{"diagnosis":"private"}'},
            )
        legacy = teacher.get(enrollments)
        assert legacy.status_code == 200
        assert legacy.json()[0]["accommodation"] == {
            "extra_time_percent": 0,
            "read_aloud": False,
        }
        assert "diagnosis" not in legacy.text
