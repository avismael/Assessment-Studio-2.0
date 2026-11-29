import json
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


@pytest.fixture
def scenario():
    url = environ.get("TEST_DATABASE_URL")
    if not url:
        pytest.skip("Set TEST_DATABASE_URL to a disposable PostgreSQL database")

    from app.auth.domain import hash_password
    from app.main import create_app

    schema = f"hybrid_print_{uuid4().hex}"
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
                    "director",
                    "supervisor",
                    "south_admin",
                    "math",
                    "math_south",
                    "group_teacher",
                    "group_south",
                    "student_one",
                    "student_two",
                    "student_three",
                    "student_four",
                    "student_south",
                )
            }
            emails = {
                "teacher": "teacher@example.test",
                "teacher2": "teacher2@example.test",
                "admin": "admin@example.test",
                "director": "director@example.test",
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
                ("teacher", "north", "teacher"),
                ("teacher2", "north", "teacher"),
                ("admin", "north", "admin"),
                ("director", "north", "director"),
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
            conn.execute(
                text(
                    "INSERT INTO subjects (id, tenant_id, code, name) VALUES "
                    "(:math, :north, 'MATH', 'Mathematics'), "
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
                    "(:group_south, :south, :math_south, :south_admin, "
                    "2026, '7', 'A')"
                ),
                ids,
            )
            conn.execute(
                text(
                    "INSERT INTO students "
                    "(id, tenant_id, external_id, first_name, last_name) VALUES "
                    "(:student_one, :north, '00123', 'Ana', 'Lopez'), "
                    "(:student_two, :north, '00124', 'Beto', 'Ruiz'), "
                    "(:student_three, :north, '00125', 'Carla', 'Sur'), "
                    "(:student_four, :north, '00126', 'Diego', 'Vega'), "
                    "(:student_south, :south, '00123', 'Sofia', 'Sur')"
                ),
                ids,
            )
            conn.execute(
                text(
                    "INSERT INTO enrollments (id, tenant_id, group_id, student_id) "
                    "VALUES "
                    "(gen_random_uuid(), :north, :group_teacher, :student_one), "
                    "(gen_random_uuid(), :north, :group_teacher, :student_two), "
                    "(gen_random_uuid(), :north, :group_teacher, :student_three), "
                    "(gen_random_uuid(), :north, :group_teacher, :student_four), "
                    "(gen_random_uuid(), :south, :group_south, :student_south)"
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


def write_headers(csrf: str, **extra: str) -> dict[str, str]:
    return {"Origin": ORIGIN, "X-CSRF-Token": csrf, **extra}


def make_question(
    client: TestClient, csrf: str, tenant_id, subject_id, *, stem: str
) -> str:
    response = client.post(
        f"{API}/tenants/{tenant_id}/questions",
        json={
            "subject_id": str(subject_id),
            "type": "single_choice",
            "stem": stem,
            "points": "5.00",
            "bloom": "apply",
            "difficulty": 3,
            "tags": ["synthetic"],
            "body": {
                "options": [
                    {"id": "a", "text": "Opción Alfa"},
                    {"id": "b", "text": "Opción Beta"},
                    {"id": "c", "text": "Opción Gamma"},
                    {"id": "d", "text": "Opción Delta"},
                ]
            },
            "answer_key": {"correct": "a"},
        },
        headers=write_headers(csrf),
    )
    assert response.status_code == 201, response.text
    return response.json()["version_id"]


def make_typed_question(
    client: TestClient,
    csrf: str,
    tenant_id,
    subject_id,
    *,
    question_type: str,
    stem: str,
    body: dict,
    answer_key: dict,
) -> str:
    response = client.post(
        f"{API}/tenants/{tenant_id}/questions",
        json={
            "subject_id": str(subject_id),
            "type": question_type,
            "stem": stem,
            "points": "5.00",
            "bloom": "apply",
            "difficulty": 3,
            "tags": ["synthetic"],
            "body": body,
            "answer_key": answer_key,
        },
        headers=write_headers(csrf),
    )
    assert response.status_code == 201, response.text
    return response.json()["version_id"]


def publish_assignment(client: TestClient, csrf: str, ids, versions) -> dict:
    tenant_id = ids["north"]
    now = datetime.now(timezone.utc)
    created = client.post(
        f"{API}/tenants/{tenant_id}/assessments",
        json={"subject_id": str(ids["math"]), "name": "Evaluación sintética"},
        headers=write_headers(csrf),
    )
    assert created.status_code == 201, created.text
    assessment_id = created.json()["id"]
    version = client.post(
        f"{API}/tenants/{tenant_id}/assessments/{assessment_id}/versions",
        json={
            "items": [
                {
                    "question_version_id": question,
                    "position": position,
                    "max_points": "5.00",
                }
                for position, question in enumerate(versions)
            ]
        },
        headers=write_headers(csrf),
    )
    assert version.status_code == 201, version.text
    assert (
        client.post(
            f"{API}/tenants/{tenant_id}/assessments/{assessment_id}/versions/1/publish",
            headers=write_headers(csrf),
        ).status_code
        == 200
    )
    with client.app.state.auth_engine.connect() as conn:
        exam_version = conn.execute(
            text(
                "SELECT id FROM exam_versions "
                "WHERE tenant_id = :tenant AND assessment_id = :assessment"
            ),
            {"tenant": tenant_id, "assessment": assessment_id},
        ).scalar_one()
    assignment = client.post(
        f"{API}/tenants/{tenant_id}/assignments",
        json={
            "group_id": str(ids["group_teacher"]),
            "exam_version_id": str(exam_version),
            "starts_at": (now - timedelta(minutes=5)).isoformat(),
            "ends_at": (now + timedelta(hours=2)).isoformat(),
            "duration_seconds": 3600,
            "max_attempts": 2,
            "policy": {"order": "fixed", "feedback": "score"},
        },
        headers=write_headers(csrf),
    )
    assert assignment.status_code == 201, assignment.text
    return assignment.json()


def make_exam(client: TestClient, csrf: str, ids) -> dict:
    versions = [
        make_question(client, csrf, ids["north"], ids["math"], stem=f"Pregunta {index}")
        for index in (1, 2)
    ]
    return publish_assignment(client, csrf, ids, versions)


def create_variants(client, csrf, tenant_id, assignment_id, labels):
    response = client.post(
        f"{API}/tenants/{tenant_id}/assignments/{assignment_id}/variants",
        json={"labels": labels},
        headers=write_headers(csrf),
    )
    assert response.status_code == 201, response.text
    return response.json()


def generate_sheets(client, csrf, tenant_id, assignment_id, variant_id):
    response = client.post(
        f"{API}/tenants/{tenant_id}/assignments/{assignment_id}/sheets/generate",
        json={"variant_id": variant_id},
        headers=write_headers(csrf),
    )
    assert response.status_code == 201, response.text
    return response.json()


def test_print_document_has_layout_sheets_and_qr_without_keys(scenario) -> None:
    app, ids, emails, engine = scenario
    tenant = ids["north"]
    with ExitStack() as stack:
        teacher = stack.enter_context(TestClient(app, base_url=ORIGIN))
        csrf = login(teacher, emails["teacher"], tenant)
        assignment = make_exam(teacher, csrf, ids)
        variants = create_variants(teacher, csrf, tenant, assignment["id"], ["A", "B"])
        sheets = generate_sheets(
            teacher, csrf, tenant, assignment["id"], variants[0]["id"]
        )
        assert len(sheets) == 4
        detail = teacher.get(
            f"{API}/tenants/{tenant}/assignments/{assignment['id']}"
            f"/variants/{variants[0]['id']}"
        ).json()

        response = teacher.get(
            f"{API}/tenants/{tenant}/assignments/{assignment['id']}"
            f"/print/{variants[0]['id']}"
        )
        assert response.status_code == 200, response.text
        assert response.headers["content-type"].startswith("text/html")
        html = response.text
        assert "Synthetic North" in html
        assert assignment["code"] in html
        assert "Versión A" in html
        assert "Pregunta 1" in html
        assert "Pregunta 2" in html
        assert "@page" in html
        assert "page-break-before" in html
        assert "Hoja de respuestas" in html
        assert html.count('class="answer-sheet"') == 4
        assert "<svg" in html
        for sheet in sheets:
            assert sheet["code"] in html

        assert "answer_key" not in html
        assert '"correct"' not in html
        assert "correct" not in html.lower()
        assert "00123" not in html
        assert "Ana" not in html
        assert "Lopez" not in html
        assert "NIE" not in html

        payloads = re.findall(r"data-payload='([^']*)'", html)
        assert len(payloads) == 4
        payload = json.loads(payloads[0])
        assert payload["tenant"] == str(tenant)
        assert payload["assignment"] == assignment["id"]
        assert payload["exam_version"] == assignment["exam_version_id"]
        assert payload["variant"] == variants[0]["id"]
        assert payload["sheet"] in {sheet["code"] for sheet in sheets}

        first_choice = next(
            item for item in detail["items"] if item["type"] == "single_choice"
        )
        expected = ["Opción Alfa", "Opción Beta", "Opción Gamma", "Opción Delta"]
        labels = {
            "a": "Opción Alfa",
            "b": "Opción Beta",
            "c": "Opción Gamma",
            "d": "Opción Delta",
        }
        positions = [
            html.index(labels[option]) for option in first_choice["option_order"]
        ]
        assert positions == sorted(positions)
        assert sorted(expected) == sorted(labels.values())


def test_print_renders_matching_ordering_fill_blank_and_answer_lines(scenario) -> None:
    app, ids, emails, engine = scenario
    tenant = ids["north"]
    with ExitStack() as stack:
        teacher = stack.enter_context(TestClient(app, base_url=ORIGIN))
        csrf = login(teacher, emails["teacher"], tenant)
        tenant_id = ids["north"]
        versions = [
            make_typed_question(
                teacher,
                csrf,
                tenant_id,
                ids["math"],
                question_type="matching",
                stem="Relacionar sintético",
                body={
                    "left": [
                        {"id": "l1", "text": "Izquierda Uno"},
                        {"id": "l2", "text": "Izquierda Dos"},
                    ],
                    "right": [
                        {"id": "r1", "text": "Derecha Uno"},
                        {"id": "r2", "text": "Derecha Dos"},
                    ],
                },
                answer_key={"pairs": {"l1": "r1", "l2": "r2"}},
            ),
            make_typed_question(
                teacher,
                csrf,
                tenant_id,
                ids["math"],
                question_type="ordering",
                stem="Ordenar sintético",
                body={
                    "items": [
                        {"id": "o1", "text": "Paso Uno"},
                        {"id": "o2", "text": "Paso Dos"},
                        {"id": "o3", "text": "Paso Tres"},
                    ]
                },
                answer_key={"order": ["o1", "o2", "o3"]},
            ),
            make_typed_question(
                teacher,
                csrf,
                tenant_id,
                ids["math"],
                question_type="fill_blank",
                stem="Color {{b1}} y número {{b2}}",
                body={
                    "blanks": [
                        {"id": "b1", "prompt": "Primer color"},
                        {"id": "b2", "prompt": "Segundo número"},
                    ]
                },
                answer_key={
                    "blanks": {"b1": ["rojo"], "b2": ["dos"]},
                    "case_sensitive": False,
                },
            ),
            make_typed_question(
                teacher,
                csrf,
                tenant_id,
                ids["math"],
                question_type="numeric",
                stem="Valor numérico",
                body={},
                answer_key={"value": "1.5", "tolerance": "0.25"},
            ),
            make_typed_question(
                teacher,
                csrf,
                tenant_id,
                ids["math"],
                question_type="short_answer",
                stem="Respuesta corta",
                body={},
                answer_key={"accepted": ["Corazón"], "case_sensitive": False},
            ),
            make_typed_question(
                teacher,
                csrf,
                tenant_id,
                ids["math"],
                question_type="true_false",
                stem="Verdadero o falso",
                body={},
                answer_key={"correct": True},
            ),
        ]
        assignment = publish_assignment(teacher, csrf, ids, versions)
        variant = create_variants(teacher, csrf, tenant, assignment["id"], ["A"])[0]
        generate_sheets(teacher, csrf, tenant, assignment["id"], variant["id"])
        path = (
            f"{API}/tenants/{tenant}/assignments/{assignment['id']}"
            f"/print/{variant['id']}"
        )
        response = teacher.get(path)
        assert response.status_code == 200, response.text
        html = response.text
        assert response.text == teacher.get(path).text

        for text in (
            "Izquierda Uno",
            "Izquierda Dos",
            "Derecha Uno",
            "Derecha Dos",
            "Paso Uno",
            "Paso Dos",
            "Paso Tres",
            "Primer color",
            "Segundo número",
        ):
            assert text in html
        assert html.count('class="match-columns"') == 1
        assert html.count('class="order-items"') == 1
        assert html.count('class="blank-line"') == 2
        assert "{{b1}}" not in html
        assert "{{b2}}" not in html
        assert html.count('class="answer-lines"') == 2
        assert "Verdadero" in html and "Falso" in html
        for identifier in ("l1", "l2", "r1", "r2", "o1", "o2", "o3"):
            assert f'"{identifier}"' not in html
        assert "rojo" not in html
        assert "Corazón" not in html
        assert "answer_key" not in html
        assert "correct" not in html.lower()
        assert html.count('class="answer-sheet"') == 4


def test_print_invalid_variant_and_permissions(scenario) -> None:
    app, ids, emails, engine = scenario
    tenant = ids["north"]
    with ExitStack() as stack:
        teacher = stack.enter_context(TestClient(app, base_url=ORIGIN))
        teacher2 = stack.enter_context(TestClient(app, base_url=ORIGIN))
        admin = stack.enter_context(TestClient(app, base_url=ORIGIN))
        director = stack.enter_context(TestClient(app, base_url=ORIGIN))
        supervisor = stack.enter_context(TestClient(app, base_url=ORIGIN))
        south = stack.enter_context(TestClient(app, base_url=ORIGIN))
        csrf = login(teacher, emails["teacher"], tenant)
        login(teacher2, emails["teacher2"], tenant)
        login(admin, emails["admin"], tenant)
        login(director, emails["director"], tenant)
        login(supervisor, emails["supervisor"], tenant)
        login(south, emails["south_admin"], ids["south"])
        assignment = make_exam(teacher, csrf, ids)
        variant = create_variants(teacher, csrf, tenant, assignment["id"], ["A"])[0]
        base = f"{API}/tenants/{tenant}/assignments/{assignment['id']}/print"
        assert teacher.get(f"{base}/{uuid4()}").status_code == 404
        assert teacher.get(f"{base}/{variant['id']}").status_code == 200
        assert teacher2.get(f"{base}/{variant['id']}").status_code == 404
        for actor in (admin, director):
            allowed = actor.get(f"{base}/{variant['id']}")
            assert allowed.status_code == 200, allowed.text
            assert allowed.headers["content-type"].startswith("text/html")
            assert "Pregunta 1" in allowed.text
        assert supervisor.get(f"{base}/{variant['id']}").status_code == 403
        assert (
            south.get(
                f"{API}/tenants/{ids['south']}/assignments/{assignment['id']}"
                f"/print/{variant['id']}"
            ).status_code
            == 404
        )
