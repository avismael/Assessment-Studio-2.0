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

ORIGIN = "https://demo.example.test"
PASSWORD = "synthetic test credential"
API = "/api/v1"

TABLES = (
    "curriculum_versions",
    "curriculum_units",
    "curriculum_objectives",
    "curriculum_indicators",
)


@pytest.fixture
def scenario():
    url = environ.get("TEST_DATABASE_URL")
    if not url:
        pytest.skip("Set TEST_DATABASE_URL to a disposable PostgreSQL database")

    from app.auth.domain import hash_password
    from app.main import create_app

    schema = f"curriculum_api_test_{uuid4().hex}"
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
                    "director",
                    "supervisor",
                    "committee",
                    "south_admin",
                )
            }
            users = {
                "admin": "admin@example.test",
                "teacher": "teacher@example.test",
                "director": "director@example.test",
                "supervisor": "supervisor@example.test",
                "committee": "committee@example.test",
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


def _digest(engine) -> str:
    with engine.connect() as conn:
        rows = [
            conn.execute(text(f"SELECT to_jsonb(t)::text FROM {table} AS t ORDER BY 1"))
            .scalars()
            .all()
            for table in TABLES
        ]
    return sha256(repr(rows).encode()).hexdigest()


def _subject(client: TestClient, tenant_id, csrf: str, code: str = "MATH") -> dict:
    response = client.post(
        f"{API}/tenants/{tenant_id}/subjects",
        json={"code": code, "name": f"Subject {code}"},
        headers=write_headers(csrf),
    )
    assert response.status_code == 201, response.text
    return response.json()


def _version(
    client: TestClient,
    tenant_id,
    csrf: str,
    subject_id,
    number: int = 1,
    label: str = "Malla 2026",
) -> dict:
    response = client.post(
        f"{API}/tenants/{tenant_id}/curriculum",
        json={"subject_id": subject_id, "label": label, "version": number},
        headers=write_headers(csrf),
    )
    assert response.status_code == 201, response.text
    return response.json()


def test_admin_builds_versioned_catalog_and_reads_nested_tree(scenario):
    app, ids, users, _ = scenario
    with ExitStack() as stack:
        admin = stack.enter_context(TestClient(app, base_url=ORIGIN))
        csrf = login(admin, users["admin"], ids["north"])
        north = f"{API}/tenants/{ids['north']}"
        subject = _subject(admin, ids["north"], csrf)

        created = admin.post(
            f"{north}/curriculum",
            json={
                "subject_id": subject["id"],
                "label": "  Malla 2026  ",
                "version": 1,
            },
            headers=write_headers(csrf),
        )
        assert created.status_code == 201, created.text
        version = created.json()
        assert set(version) == {"id", "subject_id", "label", "version", "created_at"}
        assert version["label"] == "Malla 2026"
        assert version["version"] == 1
        assert version["subject_id"] == subject["id"]
        assert datetime.fromisoformat(version["created_at"]).tzinfo is not None

        listed = admin.get(f"{north}/curriculum")
        assert listed.status_code == 200
        assert listed.json() == [version]

        units = {}
        for code, name, position in (("U2", "Geometria", 1), ("U1", "Numeros", 0)):
            response = admin.post(
                f"{north}/curriculum/{version['id']}/units",
                json={"code": code, "name": name, "position": position},
                headers=write_headers(csrf),
            )
            assert response.status_code == 201, response.text
            units[code] = response.json()
            assert set(units[code]) == {"id", "code", "name", "position"}

        objective = admin.post(
            f"{north}/curriculum/units/{units['U1']['id']}/objectives",
            json={"statement": "Resolver ecuaciones lineales", "position": 0},
            headers=write_headers(csrf),
        )
        assert objective.status_code == 201, objective.text
        assert set(objective.json()) == {"id", "statement", "position"}

        indicator = admin.post(
            f"{north}/curriculum/objectives/{objective.json()['id']}/indicators",
            json={"statement": "Identifica la incognita", "position": 0},
            headers=write_headers(csrf),
        )
        assert indicator.status_code == 201, indicator.text
        assert set(indicator.json()) == {"id", "statement", "position"}

        detail = admin.get(f"{north}/curriculum/{version['id']}")
        assert detail.status_code == 200, detail.text
        assert detail.json() == {
            **version,
            "units": [
                {
                    **units["U1"],
                    "objectives": [
                        {
                            **objective.json(),
                            "indicators": [indicator.json()],
                        }
                    ],
                },
                {**units["U2"], "objectives": []},
            ],
        }


def test_duplicate_version_and_unit_code_conflict(scenario):
    app, ids, users, engine = scenario
    with ExitStack() as stack:
        admin = stack.enter_context(TestClient(app, base_url=ORIGIN))
        csrf = login(admin, users["admin"], ids["north"])
        north = f"{API}/tenants/{ids['north']}"
        math = _subject(admin, ids["north"], csrf, "MATH")
        science = _subject(admin, ids["north"], csrf, "SCI")
        version = _version(admin, ids["north"], csrf, math["id"])

        before = _digest(engine)
        duplicate = admin.post(
            f"{north}/curriculum",
            json={"subject_id": math["id"], "label": "Otra", "version": 1},
            headers=write_headers(csrf),
        )
        assert duplicate.status_code == 409
        assert duplicate.json()["code"] == "curriculum_version_exists"
        assert _digest(engine) == before

        other = _version(admin, ids["north"], csrf, science["id"])
        assert other["version"] == 1

        unit = admin.post(
            f"{north}/curriculum/{version['id']}/units",
            json={"code": "U1", "name": "Numeros", "position": 0},
            headers=write_headers(csrf),
        )
        assert unit.status_code == 201
        before = _digest(engine)
        repeated = admin.post(
            f"{north}/curriculum/{version['id']}/units",
            json={"code": "U1", "name": "Otra", "position": 1},
            headers=write_headers(csrf),
        )
        assert repeated.status_code == 409
        assert repeated.json()["code"] == "unit_exists"
        assert _digest(engine) == before

        elsewhere = admin.post(
            f"{north}/curriculum/{other['id']}/units",
            json={"code": "U1", "name": "Numeros", "position": 0},
            headers=write_headers(csrf),
        )
        assert elsewhere.status_code == 201


def test_writes_are_admin_only_and_reads_open_to_active_staff(scenario):
    app, ids, users, engine = scenario
    with ExitStack() as stack:
        admin = stack.enter_context(TestClient(app, base_url=ORIGIN))
        teacher = stack.enter_context(TestClient(app, base_url=ORIGIN))
        director = stack.enter_context(TestClient(app, base_url=ORIGIN))
        supervisor = stack.enter_context(TestClient(app, base_url=ORIGIN))
        committee = stack.enter_context(TestClient(app, base_url=ORIGIN))
        admin_csrf = login(admin, users["admin"], ids["north"])
        teacher_csrf = login(teacher, users["teacher"], ids["north"])
        director_csrf = login(director, users["director"], ids["north"])
        supervisor_csrf = login(supervisor, users["supervisor"], ids["north"])
        committee_csrf = login(committee, users["committee"], ids["north"])
        north = f"{API}/tenants/{ids['north']}"
        subject = _subject(admin, ids["north"], admin_csrf)
        version = _version(admin, ids["north"], admin_csrf, subject["id"])
        unit = admin.post(
            f"{north}/curriculum/{version['id']}/units",
            json={"code": "U1", "name": "Numeros", "position": 0},
            headers=write_headers(admin_csrf),
        ).json()
        objective = admin.post(
            f"{north}/curriculum/units/{unit['id']}/objectives",
            json={"statement": "Resolver ecuaciones lineales", "position": 0},
            headers=write_headers(admin_csrf),
        ).json()

        before = _digest(engine)
        attempts = (
            (teacher, teacher_csrf, f"{north}/curriculum"),
            (director, director_csrf, f"{north}/curriculum"),
            (supervisor, supervisor_csrf, f"{north}/curriculum"),
            (committee, committee_csrf, f"{north}/curriculum"),
            (teacher, teacher_csrf, f"{north}/curriculum/{version['id']}/units"),
            (director, director_csrf, f"{north}/curriculum/{version['id']}/units"),
            (
                teacher,
                teacher_csrf,
                f"{north}/curriculum/units/{unit['id']}/objectives",
            ),
            (
                director,
                director_csrf,
                f"{north}/curriculum/units/{unit['id']}/objectives",
            ),
            (
                teacher,
                teacher_csrf,
                f"{north}/curriculum/objectives/{objective['id']}/indicators",
            ),
            (
                director,
                director_csrf,
                f"{north}/curriculum/objectives/{objective['id']}/indicators",
            ),
        )
        bodies = {
            "curriculum": {"subject_id": subject["id"], "label": "Nueva", "version": 2},
            "units": {"code": "U2", "name": "Geometria", "position": 1},
            "objectives": {"statement": "Otra", "position": 1},
            "indicators": {"statement": "Otro", "position": 1},
        }
        for client, csrf, path in attempts:
            payload = bodies[path.rsplit("/", 1)[-1]]
            denied = client.post(path, json=payload, headers=write_headers(csrf))
            assert denied.status_code == 403, (path, denied.text)
            assert denied.json()["code"] == "permission_denied"
        assert _digest(engine) == before

        for client in (teacher, director, supervisor, committee):
            assert client.get(f"{north}/curriculum").status_code == 200
            assert client.get(f"{north}/curriculum/{version['id']}").status_code == 200


def test_cross_tenant_paths_and_foreign_parents_are_indistinguishable(scenario):
    app, ids, users, engine = scenario
    with ExitStack() as stack:
        admin = stack.enter_context(TestClient(app, base_url=ORIGIN))
        south = stack.enter_context(TestClient(app, base_url=ORIGIN))
        admin_csrf = login(admin, users["admin"], ids["north"])
        south_csrf = login(south, users["south_admin"], ids["south"])
        north = f"{API}/tenants/{ids['north']}"
        south_path = f"{API}/tenants/{ids['south']}"
        north_subject = _subject(admin, ids["north"], admin_csrf)
        south_subject = _subject(south, ids["south"], south_csrf)
        north_version = _version(admin, ids["north"], admin_csrf, north_subject["id"])
        south_version = _version(south, ids["south"], south_csrf, south_subject["id"])
        south_unit = south.post(
            f"{south_path}/curriculum/{south_version['id']}/units",
            json={"code": "U1", "name": "Numeros", "position": 0},
            headers=write_headers(south_csrf),
        ).json()
        south_objective = south.post(
            f"{south_path}/curriculum/units/{south_unit['id']}/objectives",
            json={"statement": "Sur", "position": 0},
            headers=write_headers(south_csrf),
        ).json()

        before = _digest(engine)
        unknown = str(uuid4())
        checks = (
            (
                admin.get(f"{south_path}/curriculum"),
                admin.get(f"{API}/tenants/{unknown}/curriculum"),
            ),
            (
                admin.get(f"{north}/curriculum/{south_version['id']}"),
                admin.get(f"{north}/curriculum/{unknown}"),
            ),
            (
                admin.post(
                    f"{north}/curriculum",
                    json={
                        "subject_id": south_subject["id"],
                        "label": "Cruzada",
                        "version": 5,
                    },
                    headers=write_headers(admin_csrf),
                ),
                admin.post(
                    f"{north}/curriculum",
                    json={"subject_id": unknown, "label": "Cruzada", "version": 5},
                    headers=write_headers(admin_csrf),
                ),
            ),
            (
                admin.post(
                    f"{north}/curriculum/{south_version['id']}/units",
                    json={"code": "U9", "name": "Cruzada", "position": 0},
                    headers=write_headers(admin_csrf),
                ),
                admin.post(
                    f"{north}/curriculum/{unknown}/units",
                    json={"code": "U9", "name": "Cruzada", "position": 0},
                    headers=write_headers(admin_csrf),
                ),
            ),
            (
                admin.post(
                    f"{north}/curriculum/units/{south_unit['id']}/objectives",
                    json={"statement": "Cruzado", "position": 0},
                    headers=write_headers(admin_csrf),
                ),
                admin.post(
                    f"{north}/curriculum/units/{unknown}/objectives",
                    json={"statement": "Cruzado", "position": 0},
                    headers=write_headers(admin_csrf),
                ),
            ),
            (
                admin.post(
                    f"{north}/curriculum/objectives/{south_objective['id']}/indicators",
                    json={"statement": "Cruzado", "position": 0},
                    headers=write_headers(admin_csrf),
                ),
                admin.post(
                    f"{north}/curriculum/objectives/{unknown}/indicators",
                    json={"statement": "Cruzado", "position": 0},
                    headers=write_headers(admin_csrf),
                ),
            ),
        )
        for foreign, missing in checks:
            assert foreign.status_code == missing.status_code == 404
            assert foreign.json() == missing.json()
        assert (
            admin.get(f"{north}/curriculum/{south_version['id']}").json()["code"]
            == "curriculum_version_not_found"
        )
        assert _digest(engine) == before
        assert admin.get(f"{north}/curriculum/{north_version['id']}").status_code == 200


def test_writes_require_exact_origin_and_session_csrf(scenario):
    app, ids, users, engine = scenario
    with ExitStack() as stack:
        admin = stack.enter_context(TestClient(app, base_url=ORIGIN))
        teacher = stack.enter_context(TestClient(app, base_url=ORIGIN))
        admin_csrf = login(admin, users["admin"], ids["north"])
        teacher_csrf = login(teacher, users["teacher"], ids["north"])
        north = f"{API}/tenants/{ids['north']}"
        subject = _subject(admin, ids["north"], admin_csrf)
        version = _version(admin, ids["north"], admin_csrf, subject["id"])
        unit = admin.post(
            f"{north}/curriculum/{version['id']}/units",
            json={"code": "U1", "name": "Numeros", "position": 0},
            headers=write_headers(admin_csrf),
        ).json()
        objective = admin.post(
            f"{north}/curriculum/units/{unit['id']}/objectives",
            json={"statement": "Resolver ecuaciones lineales", "position": 0},
            headers=write_headers(admin_csrf),
        ).json()

        before = _digest(engine)
        writes = (
            (
                f"{north}/curriculum",
                {"subject_id": subject["id"], "label": "Nueva", "version": 2},
            ),
            (
                f"{north}/curriculum/{version['id']}/units",
                {"code": "U2", "name": "Geometria", "position": 1},
            ),
            (
                f"{north}/curriculum/units/{unit['id']}/objectives",
                {"statement": "Otra", "position": 1},
            ),
            (
                f"{north}/curriculum/objectives/{objective['id']}/indicators",
                {"statement": "Otro", "position": 1},
            ),
        )
        for path, payload in writes:
            missing_origin = admin.post(
                path, json=payload, headers={"X-CSRF-Token": admin_csrf}
            )
            assert missing_origin.status_code == 403
            assert missing_origin.json()["code"] == "invalid_origin"
            wrong_origin = admin.post(
                path,
                json=payload,
                headers={"Origin": "https://evil.test", "X-CSRF-Token": admin_csrf},
            )
            assert wrong_origin.status_code == 403
            assert wrong_origin.json()["code"] == "invalid_origin"
            missing_csrf = admin.post(path, json=payload, headers={"Origin": ORIGIN})
            assert missing_csrf.status_code == 403
            assert missing_csrf.json()["code"] == "invalid_csrf"
            crossed = admin.post(
                path, json=payload, headers=write_headers(teacher_csrf)
            )
            assert crossed.status_code == 403
            assert crossed.json()["code"] == "invalid_csrf"
        assert _digest(engine) == before


def test_payload_validation_rejects_invalid_and_extra_fields(scenario):
    app, ids, users, engine = scenario
    with ExitStack() as stack:
        admin = stack.enter_context(TestClient(app, base_url=ORIGIN))
        csrf = login(admin, users["admin"], ids["north"])
        north = f"{API}/tenants/{ids['north']}"
        subject = _subject(admin, ids["north"], csrf)
        version = _version(admin, ids["north"], csrf, subject["id"])
        unit = admin.post(
            f"{north}/curriculum/{version['id']}/units",
            json={"code": "U1", "name": "Numeros", "position": 0},
            headers=write_headers(csrf),
        ).json()
        objective = admin.post(
            f"{north}/curriculum/units/{unit['id']}/objectives",
            json={"statement": "Resolver ecuaciones lineales", "position": 0},
            headers=write_headers(csrf),
        ).json()

        before = _digest(engine)
        invalid = (
            (
                f"{north}/curriculum",
                {"subject_id": subject["id"], "label": "   ", "version": 1},
            ),
            (
                f"{north}/curriculum",
                {"subject_id": subject["id"], "label": "x" * 101, "version": 1},
            ),
            (
                f"{north}/curriculum",
                {"subject_id": subject["id"], "label": "Valida", "version": 0},
            ),
            (
                f"{north}/curriculum",
                {"subject_id": subject["id"], "label": "Valida", "version": 1000},
            ),
            (
                f"{north}/curriculum",
                {"subject_id": subject["id"], "label": "Valida"},
            ),
            (
                f"{north}/curriculum",
                {
                    "subject_id": subject["id"],
                    "label": "Valida",
                    "version": 2,
                    "diagnosis": "no permitido",
                },
            ),
            (
                f"{north}/curriculum/{version['id']}/units",
                {"code": "u1", "name": "Minuscula", "position": 0},
            ),
            (
                f"{north}/curriculum/{version['id']}/units",
                {"code": "U 1", "name": "Con espacio", "position": 0},
            ),
            (
                f"{north}/curriculum/{version['id']}/units",
                {"code": "U" * 33, "name": "Codigo largo", "position": 0},
            ),
            (
                f"{north}/curriculum/{version['id']}/units",
                {"code": "U9", "name": "", "position": 0},
            ),
            (
                f"{north}/curriculum/{version['id']}/units",
                {"code": "U9", "name": "n" * 161, "position": 0},
            ),
            (
                f"{north}/curriculum/{version['id']}/units",
                {"code": "U9", "name": "Valida", "position": -1},
            ),
            (
                f"{north}/curriculum/{version['id']}/units",
                {"code": "U9", "name": "Valida", "position": 1000},
            ),
            (
                f"{north}/curriculum/{version['id']}/units",
                {"code": "U9", "name": "Valida", "position": 0, "extra": True},
            ),
            (
                f"{north}/curriculum/{version['id']}/units",
                {"code": "U9", "name": "Valida"},
            ),
            (
                f"{north}/curriculum/units/{unit['id']}/objectives",
                {"statement": "", "position": 0},
            ),
            (
                f"{north}/curriculum/units/{unit['id']}/objectives",
                {"statement": "s" * 501, "position": 0},
            ),
            (
                f"{north}/curriculum/units/{unit['id']}/objectives",
                {"statement": "Valida", "position": 1000},
            ),
            (
                f"{north}/curriculum/units/{unit['id']}/objectives",
                {"statement": "Valida", "position": 0, "extra": True},
            ),
            (
                f"{north}/curriculum/objectives/{objective['id']}/indicators",
                {"statement": "s" * 501, "position": 0},
            ),
            (
                f"{north}/curriculum/objectives/{objective['id']}/indicators",
                {"statement": "Valida", "position": 0, "extra": True},
            ),
        )
        for path, payload in invalid:
            response = admin.post(path, json=payload, headers=write_headers(csrf))
            assert response.status_code == 422, (path, payload, response.text)
            assert response.json()["code"] == "invalid_request"
        assert _digest(engine) == before


def test_admin_can_edit_catalog_rows_and_rejections_do_not_write(scenario):
    app, ids, users, engine = scenario
    with ExitStack() as stack:
        admin = stack.enter_context(TestClient(app, base_url=ORIGIN))
        teacher = stack.enter_context(TestClient(app, base_url=ORIGIN))
        admin_csrf = login(admin, users["admin"], ids["north"])
        teacher_csrf = login(teacher, users["teacher"], ids["north"])
        north = f"{API}/tenants/{ids['north']}"
        subject = _subject(admin, ids["north"], admin_csrf)
        version = _version(admin, ids["north"], admin_csrf, subject["id"])
        unit = admin.post(
            f"{north}/curriculum/{version['id']}/units",
            json={"code": "U1", "name": "Numros", "position": 0},
            headers=write_headers(admin_csrf),
        ).json()
        objective = admin.post(
            f"{north}/curriculum/units/{unit['id']}/objectives",
            json={"statement": "Mal escrito", "position": 0},
            headers=write_headers(admin_csrf),
        ).json()
        indicator = admin.post(
            f"{north}/curriculum/objectives/{objective['id']}/indicators",
            json={"statement": "Mal escrito", "position": 0},
            headers=write_headers(admin_csrf),
        ).json()

        edits = (
            (f"{north}/curriculum/{version['id']}", {"label": "Malla 2026"}),
            (f"{north}/curriculum/units/{unit['id']}", {"name": "Numeros"}),
            (
                f"{north}/curriculum/objectives/{objective['id']}",
                {"statement": "Bien escrito"},
            ),
            (
                f"{north}/curriculum/indicators/{indicator['id']}",
                {"statement": "Bien escrito"},
            ),
        )
        for path, body in edits:
            response = admin.patch(path, json=body, headers=write_headers(admin_csrf))
            assert response.status_code == 200, response.text

        detail = admin.get(f"{north}/curriculum/{version['id']}").json()
        assert detail["label"] == "Malla 2026"
        assert detail["units"][0]["name"] == "Numeros"
        assert detail["units"][0]["objectives"][0]["statement"] == "Bien escrito"
        assert detail["units"][0]["objectives"][0]["indicators"][0]["statement"] == (
            "Bien escrito"
        )

        second = admin.post(
            f"{north}/curriculum/{version['id']}/units",
            json={"code": "U2", "name": "Geometria", "position": 1},
            headers=write_headers(admin_csrf),
        )
        assert second.status_code == 201
        before = _digest(engine)
        conflict = admin.patch(
            f"{north}/curriculum/units/{unit['id']}",
            json={"code": "U2"},
            headers=write_headers(admin_csrf),
        )
        assert conflict.status_code == 409
        assert conflict.json()["code"] == "unit_exists"
        assert _digest(engine) == before

        for path, body in (
            (f"{north}/curriculum/{version['id']}", {}),
            (f"{north}/curriculum/units/{unit['id']}", {}),
            (f"{north}/curriculum/units/{unit['id']}", {"diagnosis": "x"}),
            (f"{north}/curriculum/{version['id']}", {"label": ""}),
        ):
            rejected = admin.patch(path, json=body, headers=write_headers(admin_csrf))
            assert rejected.status_code == 422
            assert rejected.json()["code"] == "invalid_request"
        assert _digest(engine) == before

        no_csrf = admin.patch(
            f"{north}/curriculum/{version['id']}",
            json={"label": "Otra"},
            headers={"Origin": ORIGIN},
        )
        assert no_csrf.status_code == 403
        assert no_csrf.json()["code"] == "invalid_csrf"
        denied = teacher.patch(
            f"{north}/curriculum/{version['id']}",
            json={"label": "Otra"},
            headers=write_headers(teacher_csrf),
        )
        assert denied.status_code == 403
        unknown = admin.patch(
            f"{north}/curriculum/{uuid4()}",
            json={"label": "Otra"},
            headers=write_headers(admin_csrf),
        )
        assert unknown.status_code == 404
        assert unknown.json()["code"] == "curriculum_version_not_found"
        assert _digest(engine) == before


def test_version_list_never_includes_another_tenant(scenario):
    app, ids, users, _ = scenario
    with ExitStack() as stack:
        north_client = stack.enter_context(TestClient(app, base_url=ORIGIN))
        south_client = stack.enter_context(TestClient(app, base_url=ORIGIN))
        north_csrf = login(north_client, users["admin"], ids["north"])
        subject = _subject(north_client, ids["north"], north_csrf, "MATH")
        north_version = _version(north_client, ids["north"], north_csrf, subject["id"])
        south_csrf = login(south_client, users["south_admin"], ids["south"])
        south_subject = _subject(south_client, ids["south"], south_csrf, "MATH")
        _version(south_client, ids["south"], south_csrf, south_subject["id"])

        listed = north_client.get(f"{API}/tenants/{ids['north']}/curriculum")
        assert listed.status_code == 200
        assert [row["id"] for row in listed.json()] == [north_version["id"]]
