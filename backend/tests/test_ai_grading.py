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

CRITERIA = [
    {
        "criterion_id": "c1",
        "description": "Identifica el procedimiento",
        "max_points": "4.00",
    },
    {
        "criterion_id": "c2",
        "description": "Explica el resultado",
        "max_points": "2.50",
    },
]


@pytest.fixture
def scenario():
    url = environ.get("TEST_DATABASE_URL")
    if not url:
        pytest.skip("Set TEST_DATABASE_URL to a disposable PostgreSQL database")

    from app.auth.domain import hash_password
    from app.main import create_app

    schema = f"ai_grading_{uuid4().hex}"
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
                for name in ("north", "admin", "teacher", "teacher2", "math")
            }
            emails = {
                "admin": "admin@example.test",
                "teacher": "teacher@example.test",
                "teacher2": "teacher2@example.test",
            }
            conn.execute(
                text(
                    "INSERT INTO tenants (id, slug, name) VALUES "
                    "(:north, 'north', 'Synthetic North')"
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
            for key in ("admin", "teacher", "teacher2"):
                conn.execute(
                    text(
                        "INSERT INTO memberships (id, tenant_id, user_id, role) "
                        "VALUES (gen_random_uuid(), :tenant, :user, :role)"
                    ),
                    {
                        "tenant": ids["north"],
                        "user": ids[key],
                        "role": "teacher" if key != "admin" else "admin",
                    },
                )
            conn.execute(
                text(
                    "INSERT INTO subjects (id, tenant_id, code, name) VALUES "
                    "(:math, :north, 'MATH', 'Mathematics')"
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


class StubProvider:
    def __init__(self, suggestion):
        self.suggestion = suggestion

    def generate_items(self, request):
        return []

    def suggest_grade(self, request):
        return self.suggestion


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


def grading_body(criteria=None) -> dict:
    return {
        "kind": "suggest_grade",
        "request": {
            "stem": "Resuelve 3/4 + 1/4",
            "criteria": criteria or CRITERIA,
            "answer": "Respuesta desidentificada del estudiante.",
        },
    }


def suggestion(points: list[str], **overrides) -> dict:
    items = [
        {
            "criterion_id": criterion["criterion_id"],
            "points": value,
            "justification": f"Evidencia del criterio {criterion['criterion_id']}.",
            "uncertainty": "medium",
        }
        for criterion, value in zip(CRITERIA, points, strict=True)
    ]
    return {"criteria": items, **overrides}


def run_job(teacher, csrf, tenant_id) -> dict:
    created = teacher.post(
        f"{API}/tenants/{tenant_id}/ai/jobs",
        json=grading_body(),
        headers=headers(csrf),
    )
    assert created.status_code == 202, created.text
    return teacher.get(
        f"{API}/tenants/{tenant_id}/ai/jobs/{created.json()['id']}"
    ).json()


def test_synthetic_rubric_suggestion_is_capped_and_totals_are_recomputed(
    scenario,
) -> None:
    app, ids, emails, engine = scenario
    with TestClient(app, base_url=ORIGIN) as teacher:
        csrf = login(teacher, emails["teacher"], ids["north"])
        job = run_job(teacher, csrf, ids["north"])
        assert job["status"] == "succeeded", job
        result = job["result"]
        assert set(result) == {"criteria", "total_points", "total_max"}
        assert result["total_max"] == "6.50"
        assert result["total_points"] == "3.90"
        assert [row["criterion_id"] for row in result["criteria"]] == ["c1", "c2"]
        assert [row["points"] for row in result["criteria"]] == ["2.40", "1.50"]
        assert all(row["justification"] for row in result["criteria"])
        assert [row["uncertainty"] for row in result["criteria"]] == [
            "medium",
            "medium",
        ]
        assert all(
            set(row) == {"criterion_id", "points", "justification", "uncertainty"}
            for row in result["criteria"]
        )
        assert "Respuesta desidentificada" not in str(result)

    with engine.connect() as conn:
        assert (
            conn.execute(text("SELECT count(*) FROM grade_revisions")).scalar_one() == 0
        )
        assert conn.execute(text("SELECT count(*) FROM attempts")).scalar_one() == 0


def test_t06_over_max_suggestion_is_rejected_without_any_revision(scenario) -> None:
    app, ids, emails, engine = scenario
    app.state.ai_provider = StubProvider(suggestion(["4.01", "1.50"]))
    with TestClient(app, base_url=ORIGIN) as teacher:
        csrf = login(teacher, emails["teacher"], ids["north"])
        job = run_job(teacher, csrf, ids["north"])
        assert job["status"] == "failed"
        assert job["error_code"] == "invalid_suggestion"
        assert job["result"] is None
        assert job["attempts"] == 1
        candidates = teacher.get(
            f"{API}/tenants/{ids['north']}/ai/jobs/{job['id']}/candidates"
        )
        assert candidates.json() == []

    with engine.connect() as conn:
        assert (
            conn.execute(text("SELECT count(*) FROM grade_revisions")).scalar_one() == 0
        )
        assert conn.execute(text("SELECT count(*) FROM attempts")).scalar_one() == 0
        assert (
            conn.execute(text("SELECT count(*) FROM ai_candidates")).scalar_one() == 0
        )


def test_unknown_criterion_is_rejected(scenario) -> None:
    app, ids, emails, _ = scenario
    app.state.ai_provider = StubProvider(
        {
            "criteria": [
                {
                    "criterion_id": "c9",
                    "points": "1.00",
                    "justification": "Inventado",
                    "uncertainty": "low",
                }
            ]
        }
    )
    with TestClient(app, base_url=ORIGIN) as teacher:
        csrf = login(teacher, emails["teacher"], ids["north"])
        job = run_job(teacher, csrf, ids["north"])
        assert job["status"] == "failed"
        assert job["error_code"] == "invalid_suggestion"


def test_missing_justification_is_rejected(scenario) -> None:
    app, ids, emails, _ = scenario
    bad = suggestion(["2.00", "1.00"])
    bad["criteria"][0]["justification"] = ""
    app.state.ai_provider = StubProvider(bad)
    with TestClient(app, base_url=ORIGIN) as teacher:
        csrf = login(teacher, emails["teacher"], ids["north"])
        job = run_job(teacher, csrf, ids["north"])
        assert job["status"] == "failed"
        assert job["error_code"] == "invalid_suggestion"


def test_reported_total_above_the_rubric_total_is_rejected(scenario) -> None:
    app, ids, emails, _ = scenario
    app.state.ai_provider = StubProvider(
        suggestion(["2.40", "1.50"], total_points="6.51")
    )
    with TestClient(app, base_url=ORIGIN) as teacher:
        csrf = login(teacher, emails["teacher"], ids["north"])
        job = run_job(teacher, csrf, ids["north"])
        assert job["status"] == "failed"
        assert job["error_code"] == "invalid_suggestion"


def test_server_ignores_a_lower_reported_total_and_keeps_uncertainty(
    scenario,
) -> None:
    app, ids, emails, _ = scenario
    app.state.ai_provider = StubProvider(
        suggestion(["2.40", "1.50"], total_points="1.00", total_max="99.00")
    )
    with TestClient(app, base_url=ORIGIN) as teacher:
        csrf = login(teacher, emails["teacher"], ids["north"])
        job = run_job(teacher, csrf, ids["north"])
        assert job["status"] == "succeeded", job
        assert job["result"]["total_points"] == "3.90"
        assert job["result"]["total_max"] == "6.50"
        assert job["result"]["criteria"][0]["uncertainty"] == "medium"


def test_missing_criterion_and_bad_points_are_rejected(scenario) -> None:
    app, ids, emails, _ = scenario
    with TestClient(app, base_url=ORIGIN) as teacher:
        csrf = login(teacher, emails["teacher"], ids["north"])
        cases = [
            {
                "criteria": [
                    {
                        "criterion_id": "c1",
                        "points": "1.00",
                        "justification": "Solo uno",
                        "uncertainty": "low",
                    }
                ]
            },
            suggestion(["-1.00", "1.00"]),
            suggestion(["1.234", "1.00"]),
            {
                "criteria": [
                    {
                        "criterion_id": "c1",
                        "points": "1.00",
                        "justification": "Uno",
                        "uncertainty": "certain",
                    },
                    {
                        "criterion_id": "c2",
                        "points": "1.00",
                        "justification": "Dos",
                        "uncertainty": "low",
                    },
                ]
            },
        ]
        for case in cases:
            app.state.ai_provider = StubProvider(case)
            job = run_job(teacher, csrf, ids["north"])
            assert job["status"] == "failed", case
            assert job["error_code"] == "invalid_suggestion", case


def test_admin_sees_the_suggestion_without_the_answer_text(scenario) -> None:
    app, ids, emails, engine = scenario
    with TestClient(app, base_url=ORIGIN) as teacher:
        csrf = login(teacher, emails["teacher"], ids["north"])
        with TestClient(app, base_url=ORIGIN) as admin:
            login(admin, emails["admin"], ids["north"])
            created = teacher.post(
                f"{API}/tenants/{ids['north']}/ai/jobs",
                json=grading_body(),
                headers=headers(csrf),
            )
            assert created.status_code == 202
            job_id = created.json()["id"]
            admin_view = admin.get(f"{API}/tenants/{ids['north']}/ai/jobs/{job_id}")
            assert admin_view.status_code == 200
            body = admin_view.json()
            assert "request" not in body
            assert "Respuesta desidentificada" not in admin_view.text
            assert body["result"]["total_points"] == "3.90"

            other = teacher.get(f"{API}/tenants/{ids['north']}/ai/jobs/{job_id}")
            assert other.status_code == 200
            assert other.json()["request"]["answer"].startswith("Respuesta")

    with engine.connect() as conn:
        assert (
            conn.execute(text("SELECT count(*) FROM grade_revisions")).scalar_one() == 0
        )
