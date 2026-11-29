from contextlib import ExitStack
from decimal import Decimal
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

POLICY_FIELDS = {
    "id",
    "period_label",
    "version",
    "status",
    "weights",
    "absent_as_zero",
    "recovery_precedence",
    "created_by",
    "created_at",
    "published_at",
}
ENTRY_FIELDS = {
    "id",
    "policy_id",
    "student_id",
    "period_label",
    "category",
    "source",
    "assignment_id",
    "attempt_id",
    "label",
    "points",
    "max_points",
    "status",
    "supersedes_id",
    "created_at",
}


@pytest.fixture
def scenario():
    url = environ.get("TEST_DATABASE_URL")
    if not url:
        pytest.skip("Set TEST_DATABASE_URL to a disposable PostgreSQL database")
    from app.auth.domain import hash_password
    from app.main import create_app

    schema = f"gradebook_api_{uuid4().hex}"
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
                    "science",
                    "math_south",
                    "group_teacher",
                    "group_teacher2",
                    "group_south",
                    "student_south",
                )
            }
            for index in range(1, 5):
                ids[f"student_{index}"] = uuid4()
            emails = {
                "teacher": "teacher@example.test",
                "teacher2": "teacher2@example.test",
                "admin": "admin@example.test",
                "director": "director@example.test",
                "supervisor": "supervisor@example.test",
                "south_admin": "south@example.test",
            }
            conn.execute(
                text("""
                    INSERT INTO tenants (id, slug, name) VALUES
                        (:north, 'north', 'Synthetic North'),
                        (:south, 'south', 'Synthetic South')
                """),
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
                text("""
                    INSERT INTO subjects (id, tenant_id, code, name) VALUES
                        (:math, :north, 'MATH', 'Mathematics'),
                        (:science, :north, 'SCI', 'Science'),
                        (:math_south, :south, 'MATH', 'Mathematics')
                """),
                ids,
            )
            conn.execute(
                text("""
                    INSERT INTO groups
                        (id, tenant_id, subject_id, owner_user_id, school_year,
                         grade, section) VALUES
                        (:group_teacher, :north, :math, :teacher, 2026, '7', 'A'),
                        (:group_teacher2, :north, :science, :teacher2, 2026, '8',
                         'B'),
                        (:group_south, :south, :math_south, :south_admin, 2026, '7',
                         'A')
                """),
                ids,
            )
            conn.execute(
                text("""
                    INSERT INTO students
                        (id, tenant_id, external_id, first_name, last_name) VALUES
                        (:one, :north, '00123', 'Ana', 'Lopez'),
                        (:two, :north, '00124', 'Beto', 'Ruiz'),
                        (:three, :north, '00125', 'Carla', 'Sur'),
                        (:four, :north, '00126', 'Diego', 'Vega'),
                        (:student_south, :south, '00123', 'Sofia', 'Sur')
                """),
                {
                    **ids,
                    "one": ids["student_1"],
                    "two": ids["student_2"],
                    "three": ids["student_3"],
                    "four": ids["student_4"],
                },
            )
            conn.execute(
                text("""
                    INSERT INTO enrollments (id, tenant_id, group_id, student_id)
                    VALUES
                        (gen_random_uuid(), :north, :group, :one),
                        (gen_random_uuid(), :north, :group, :two),
                        (gen_random_uuid(), :north, :group, :three),
                        (gen_random_uuid(), :north, :group, :four),
                        (gen_random_uuid(), :south, :group_south, :student_south)
                """),
                {
                    **ids,
                    "one": ids["student_1"],
                    "two": ids["student_2"],
                    "three": ids["student_3"],
                    "four": ids["student_4"],
                    "group": ids["group_teacher"],
                    "group_south": ids["group_south"],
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
    assert response.status_code == 200, response.text
    return response.json()["csrf_token"]


def write_headers(csrf: str) -> dict[str, str]:
    return {"Origin": ORIGIN, "X-CSRF-Token": csrf}


def create_policy(
    client,
    csrf,
    tenant,
    *,
    period="2026-T1",
    weights=None,
    absent_as_zero=False,
    precedence="original",
):
    return client.post(
        f"{API}/tenants/{tenant}/gradebook/policies",
        json={
            "period_label": period,
            "weights": weights
            if weights is not None
            else [
                {"category": "exam", "weight": 40},
                {"category": "tasks", "weight": 60},
            ],
            "absent_as_zero": absent_as_zero,
            "recovery_precedence": precedence,
        },
        headers=write_headers(csrf),
    )


def published_policy(client, csrf, tenant, **kwargs):
    response = create_policy(client, csrf, tenant, **kwargs)
    assert response.status_code == 201, response.text
    policy = response.json()
    published = client.post(
        f"{API}/tenants/{tenant}/gradebook/policies/{policy['id']}/publish",
        headers=write_headers(csrf),
    )
    assert published.status_code == 200, published.text
    return published.json()


def create_entry(client, csrf, tenant, **body):
    payload = {
        "student_id": body.pop("student_id"),
        "period_label": body.pop("period_label", "2026-T1"),
        "category": body.pop("category", "exam"),
        "source": body.pop("source", "evaluation"),
        "label": body.pop("label", "Examen"),
        "max_points": body.pop("max_points", "10.00"),
        "status": body.pop("status", "confirmed"),
        **body,
    }
    for key in (
        "student_id",
        "policy_id",
        "assignment_id",
        "attempt_id",
        "supersedes_id",
    ):
        if payload.get(key) is not None:
            payload[key] = str(payload[key])
    return client.post(
        f"{API}/tenants/{tenant}/gradebook/entries",
        json=payload,
        headers=write_headers(csrf),
    )


def counts(engine) -> tuple[int, int]:
    with engine.connect() as conn:
        return (
            conn.execute(text("SELECT count(*) FROM gradebook_entries")).scalar_one(),
            conn.execute(text("SELECT count(*) FROM audit_events")).scalar_one(),
        )


def test_policies_are_versioned_immutable_and_weighted(scenario) -> None:
    app, ids, emails, engine = scenario
    tenant = ids["north"]
    with ExitStack() as stack:
        admin = stack.enter_context(TestClient(app, base_url=ORIGIN))
        teacher = stack.enter_context(TestClient(app, base_url=ORIGIN))
        teacher2 = stack.enter_context(TestClient(app, base_url=ORIGIN))
        director = stack.enter_context(TestClient(app, base_url=ORIGIN))
        south = stack.enter_context(TestClient(app, base_url=ORIGIN))
        admin_csrf = login(admin, emails["admin"], tenant)
        login(teacher, emails["teacher"], tenant)
        login(teacher2, emails["teacher2"], tenant)
        login(director, emails["director"], tenant)
        south_csrf = login(south, emails["south_admin"], ids["south"])

        created = create_policy(admin, admin_csrf, tenant)
        assert created.status_code == 201, created.text
        policy = created.json()
        assert set(policy) == POLICY_FIELDS
        assert policy["version"] == 1
        assert policy["status"] == "draft"
        assert policy["absent_as_zero"] is False
        assert policy["recovery_precedence"] == "original"
        assert policy["published_at"] is None
        assert [
            (row["category"], Decimal(str(row["weight"]))) for row in policy["weights"]
        ] == [("exam", Decimal("40")), ("tasks", Decimal("60"))]
        assert policy["created_by"] == str(ids["admin"])

        listed = teacher.get(f"{API}/tenants/{tenant}/gradebook/policies")
        assert listed.status_code == 200, listed.text
        assert [row["id"] for row in listed.json()] == [policy["id"]]
        assert (
            teacher.get(
                f"{API}/tenants/{tenant}/gradebook/policies?period=2026-T1"
            ).status_code
            == 200
        )

        before = counts(engine)
        for weights in (
            [
                {"category": "exam", "weight": 40},
                {"category": "tasks", "weight": 50},
            ],
            [
                {"category": "exam", "weight": 60},
                {"category": "tasks", "weight": 60},
            ],
            [
                {"category": "exam", "weight": 100},
                {"category": "exam", "weight": 100},
            ],
            [{"category": "exam", "weight": 0}, {"category": "tasks", "weight": 100}],
            [],
            [{"category": "exam", "weight": 100.001}],
        ):
            response = create_policy(admin, admin_csrf, tenant, weights=weights)
            assert response.status_code == 422, (weights, response.text)
            assert response.json()["code"] == "invalid_policy"
        assert (
            create_policy(
                admin,
                admin_csrf,
                tenant,
                precedence="both",
            ).status_code
            == 422
        )
        assert (
            create_policy(
                teacher, login(teacher, emails["teacher"], tenant), tenant
            ).status_code
            == 403
        )
        assert (
            create_policy(
                director, login(director, emails["director"], tenant), tenant
            ).status_code
            == 403
        )
        assert create_policy(south, south_csrf, ids["south"]).status_code == 201
        assert create_policy(admin, admin_csrf, ids["south"]).status_code == 404
        assert counts(engine)[0] == before[0]

        patched = admin.patch(
            f"{API}/tenants/{tenant}/gradebook/policies/{policy['id']}",
            json={
                "weights": [
                    {"category": "exam", "weight": 50},
                    {"category": "tasks", "weight": 50},
                ]
            },
            headers=write_headers(admin_csrf),
        )
        assert patched.status_code == 200, patched.text
        assert [row["weight"] for row in patched.json()["weights"]] == [50, 50]
        assert patched.json()["version"] == 1
        invalid_patch = admin.patch(
            f"{API}/tenants/{tenant}/gradebook/policies/{policy['id']}",
            json={"weights": [{"category": "exam", "weight": 90}]},
            headers=write_headers(admin_csrf),
        )
        assert invalid_patch.status_code == 422
        assert (
            teacher.patch(
                f"{API}/tenants/{tenant}/gradebook/policies/{policy['id']}",
                json={"absent_as_zero": True},
                headers=write_headers(login(teacher, emails["teacher"], tenant)),
            ).status_code
            == 403
        )

        published = admin.post(
            f"{API}/tenants/{tenant}/gradebook/policies/{policy['id']}/publish",
            headers=write_headers(admin_csrf),
        )
        assert published.status_code == 200, published.text
        published_body = published.json()
        assert published_body["status"] == "published"
        assert published_body["published_at"] is not None
        assert published_body["weights"] == patched.json()["weights"]

        for response in (
            admin.patch(
                f"{API}/tenants/{tenant}/gradebook/policies/{policy['id']}",
                json={"absent_as_zero": True},
                headers=write_headers(admin_csrf),
            ),
            admin.post(
                f"{API}/tenants/{tenant}/gradebook/policies/{policy['id']}/publish",
                headers=write_headers(admin_csrf),
            ),
        ):
            assert response.status_code == 409, response.text
            assert response.json()["code"] == "policy_published"

        second = create_policy(admin, admin_csrf, tenant)
        assert second.status_code == 201, second.text
        assert second.json()["version"] == 2
        second_publish = admin.post(
            f"{API}/tenants/{tenant}/gradebook/policies/{second.json()['id']}/publish",
            headers=write_headers(admin_csrf),
        )
        assert second_publish.status_code == 409
        assert second_publish.json()["code"] == "policy_published"
        with engine.connect() as conn:
            assert (
                conn.execute(
                    text(
                        "SELECT count(*) FROM grading_policies "
                        "WHERE tenant_id = :tenant AND status = 'published'"
                    ),
                    {"tenant": tenant},
                ).scalar_one()
                == 1
            )


def test_entries_totals_and_states_are_distinct(scenario) -> None:
    app, ids, emails, engine = scenario
    tenant = ids["north"]
    with ExitStack() as stack:
        admin = stack.enter_context(TestClient(app, base_url=ORIGIN))
        teacher = stack.enter_context(TestClient(app, base_url=ORIGIN))
        teacher2 = stack.enter_context(TestClient(app, base_url=ORIGIN))
        admin_csrf = login(admin, emails["admin"], tenant)
        csrf = login(teacher, emails["teacher"], tenant)
        csrf2 = login(teacher2, emails["teacher2"], tenant)
        policy = published_policy(admin, admin_csrf, tenant)
        one, two, three, four = (ids[f"student_{index}"] for index in range(1, 5))

        first = create_entry(
            teacher,
            csrf,
            tenant,
            policy_id=policy["id"],
            student_id=one,
            points="8.00",
            label="Examen",
        )
        assert first.status_code == 201, first.text
        assert set(first.json()) == ENTRY_FIELDS
        assert first.json()["points"] == "8.00"
        assert first.json()["max_points"] == "10.00"
        tasks = create_entry(
            teacher,
            csrf,
            tenant,
            policy_id=policy["id"],
            student_id=one,
            category="tasks",
            points="7.00",
            label="Tarea",
        )
        assert tasks.status_code == 201, tasks.text
        assert (
            create_entry(
                teacher,
                csrf,
                tenant,
                policy_id=policy["id"],
                student_id=two,
                points="8.00",
                label="Examen",
            ).status_code
            == 201
        )
        assert (
            create_entry(
                teacher,
                csrf,
                tenant,
                policy_id=policy["id"],
                student_id=two,
                category="tasks",
                status="pending",
                points=None,
                label="Tarea pendiente",
            ).status_code
            == 201
        )
        assert (
            create_entry(
                teacher,
                csrf,
                tenant,
                policy_id=policy["id"],
                student_id=three,
                status="absent",
                points=None,
                label="Examen ausente",
            ).status_code
            == 201
        )
        assert (
            create_entry(
                teacher,
                csrf,
                tenant,
                policy_id=policy["id"],
                student_id=three,
                category="tasks",
                points="7.00",
                label="Tarea",
            ).status_code
            == 201
        )
        assert (
            create_entry(
                teacher,
                csrf,
                tenant,
                policy_id=policy["id"],
                student_id=four,
                points="0.00",
                label="Examen cero",
            ).status_code
            == 201
        )
        assert (
            create_entry(
                teacher,
                csrf,
                tenant,
                policy_id=policy["id"],
                student_id=four,
                category="tasks",
                points="0.00",
                label="Tarea cero",
            ).status_code
            == 201
        )

        gradebook = teacher.get(
            f"{API}/tenants/{tenant}/gradebook", params={"period": "2026-T1"}
        )
        assert gradebook.status_code == 200, gradebook.text
        body = gradebook.json()
        assert body["period"] == "2026-T1"
        assert body["policy"]["id"] == policy["id"]
        assert len(body["entries"]) == 8
        assert all(set(entry) == ENTRY_FIELDS for entry in body["entries"])
        totals = {row["student_id"]: row for row in body["totals"]}
        assert totals[str(one)]["weighted"] == "7.40"
        assert totals[str(one)]["final"] == "7.40"
        assert totals[str(one)]["pending"] == []
        assert totals[str(one)]["absent"] == []
        assert totals[str(one)]["confirmed"] == 2
        assert totals[str(two)]["weighted"] is None
        assert totals[str(two)]["final"] is None
        assert totals[str(two)]["pending"] == ["Tarea pendiente"]
        assert totals[str(two)]["absent"] == []
        assert totals[str(three)]["weighted"] is None
        assert totals[str(three)]["final"] is None
        assert totals[str(three)]["pending"] == []
        assert totals[str(three)]["absent"] == ["Examen ausente"]
        assert totals[str(four)]["weighted"] == "0.00"
        assert totals[str(four)]["final"] == "0.00"

        entries_by_label = {entry["label"]: entry for entry in body["entries"]}
        assert entries_by_label["Tarea pendiente"]["points"] is None
        assert entries_by_label["Tarea pendiente"]["status"] == "pending"
        assert entries_by_label["Examen ausente"]["points"] is None
        assert entries_by_label["Examen ausente"]["status"] == "absent"
        assert entries_by_label["Examen cero"]["points"] == "0.00"
        assert entries_by_label["Examen cero"]["status"] == "confirmed"

        before = counts(engine)
        invalid = [
            {"points": "11.00", "label": "Excede el máximo"},
            {"points": "-1.00", "label": "Negativo"},
            {"max_points": "0.00", "label": "Máximo cero"},
            {"status": "confirmed", "points": None, "label": "Sin puntos"},
            {"status": "pending", "points": "1.00", "label": "Pendiente con puntos"},
            {"status": "absent", "points": "1.00", "label": "Ausente con puntos"},
            {"status": "draft", "points": None, "label": "Estado inválido"},
            {"source": "automatic", "label": "Fuente inválida"},
            {"source": "recovery", "label": "Recuperación sin original"},
            {"category": "unknown", "points": "1.00", "label": "Categoría"},
            {"period_label": "2026-X", "points": "1.00", "label": "Período"},
            {"points": "1.00", "label": "  "},
        ]
        for overrides in invalid:
            response = create_entry(
                teacher,
                csrf,
                tenant,
                policy_id=policy["id"],
                student_id=one,
                **overrides,
            )
            assert response.status_code == 422, (overrides, response.text)
            assert response.json()["code"] == "invalid_entry"
        assert (
            create_entry(
                teacher,
                csrf,
                tenant,
                policy_id=policy["id"],
                student_id=ids["student_south"],
                points="1.00",
                label="Otra institución",
            ).status_code
            == 422
        )
        assert (
            create_entry(
                teacher,
                csrf,
                tenant,
                policy_id=str(uuid4()),
                student_id=one,
                points="1.00",
                label="Política inexistente",
            ).status_code
            == 422
        )
        recovery = create_entry(
            teacher,
            csrf,
            tenant,
            policy_id=policy["id"],
            student_id=one,
            source="recovery",
            supersedes_id=first.json()["id"],
            points="9.00",
            label="Recuperación",
        )
        assert recovery.status_code == 201, recovery.text
        assert (
            create_entry(
                teacher,
                csrf,
                tenant,
                policy_id=policy["id"],
                student_id=one,
                source="recovery",
                supersedes_id=str(uuid4()),
                points="9.00",
                label="Recuperación ajena",
            ).status_code
            == 422
        )
        assert (
            create_entry(
                teacher2,
                csrf2,
                tenant,
                policy_id=policy["id"],
                student_id=one,
                points="1.00",
                label="Grupo ajeno",
            ).status_code
            == 404
        )
        assert (
            create_entry(
                admin,
                admin_csrf,
                tenant,
                policy_id=policy["id"],
                student_id=one,
                category="tasks",
                points="1.00",
                label="Administrador",
            ).status_code
            == 201
        )
        after_entries, after_audit = counts(engine)
        assert after_entries == before[0] + 2

        with engine.connect() as conn:
            audit = conn.execute(
                text(
                    "SELECT actor_user_id, action, target_type, result, metadata "
                    "FROM audit_events WHERE tenant_id = :tenant "
                    "AND action = 'gradebook.entry.create' "
                    "ORDER BY created_at, id"
                ),
                {"tenant": tenant},
            ).all()
        assert len(audit) == after_entries
        for row in audit:
            assert row.target_type == "gradebook_entry"
            assert row.result == "success"
            assert row.actor_user_id in (ids["teacher"], ids["admin"])
            assert "external_id" not in row.metadata
        successful = [row for row in audit if row.actor_user_id == ids["teacher"]]
        assert {row.metadata["status"] for row in successful} == {
            "confirmed",
            "pending",
            "absent",
        }

        filtered = teacher.get(
            f"{API}/tenants/{tenant}/gradebook",
            params={"period": "2026-T1", "student": str(one)},
        )
        assert filtered.status_code == 200, filtered.text
        assert [row["student_id"] for row in filtered.json()["totals"]] == [str(one)]
        grouped = admin.get(
            f"{API}/tenants/{tenant}/gradebook",
            params={"period": "2026-T1", "group": str(ids["group_teacher"])},
        )
        assert grouped.status_code == 200, grouped.text
        assert (
            teacher2.get(
                f"{API}/tenants/{tenant}/gradebook",
                params={"period": "2026-T1", "group": str(ids["group_teacher"])},
            ).status_code
            == 404
        )
        assert (
            teacher.get(
                f"{API}/tenants/{tenant}/gradebook",
                params={"period": "2026-T1", "group": str(ids["group_teacher2"])},
            ).status_code
            == 404
        )
        assert teacher.get(f"{API}/tenants/{tenant}/gradebook").status_code == 422
        assert teacher.get(
            f"{API}/tenants/{tenant}/gradebook", params={"period": "2026-EMPTY"}
        ).json() == {
            "period": "2026-EMPTY",
            "policy": None,
            "entries": [],
            "totals": [],
        }


def test_recovery_precedence_keeps_both_rows(scenario) -> None:
    app, ids, emails, engine = scenario
    tenant = ids["north"]
    with ExitStack() as stack:
        admin = stack.enter_context(TestClient(app, base_url=ORIGIN))
        teacher = stack.enter_context(TestClient(app, base_url=ORIGIN))
        admin_csrf = login(admin, emails["admin"], tenant)
        csrf = login(teacher, emails["teacher"], tenant)
        one = ids["student_1"]
        original_policy = published_policy(
            admin, admin_csrf, tenant, period="2026-R", precedence="original"
        )
        recovery_policy = published_policy(
            admin, admin_csrf, tenant, period="2026-RR", precedence="recovery"
        )

        def seed(period, policy_id) -> str:
            original = create_entry(
                teacher,
                csrf,
                tenant,
                policy_id=policy_id,
                student_id=one,
                period_label=period,
                points="5.00",
                label="Original",
            )
            assert original.status_code == 201, original.text
            assert (
                create_entry(
                    teacher,
                    csrf,
                    tenant,
                    policy_id=policy_id,
                    student_id=one,
                    period_label=period,
                    category="tasks",
                    points="10.00",
                    label="Tarea",
                ).status_code
                == 201
            )
            recovered = create_entry(
                teacher,
                csrf,
                tenant,
                policy_id=policy_id,
                student_id=one,
                period_label=period,
                source="recovery",
                supersedes_id=original.json()["id"],
                points="9.00",
                label="Recuperación",
            )
            assert recovered.status_code == 201, recovered.text
            return original.json()["id"]

        seed("2026-R", original_policy["id"])
        seed("2026-RR", recovery_policy["id"])

        original_view = teacher.get(
            f"{API}/tenants/{tenant}/gradebook", params={"period": "2026-R"}
        ).json()
        assert len(original_view["entries"]) == 3
        total = original_view["totals"][0]
        assert total["weighted"] == "8.00"
        assert total["final"] == "8.00"
        original_entry = next(
            entry for entry in original_view["entries"] if entry["label"] == "Original"
        )
        assert original_entry["points"] == "5.00"

        recovery_view = teacher.get(
            f"{API}/tenants/{tenant}/gradebook", params={"period": "2026-RR"}
        ).json()
        assert len(recovery_view["entries"]) == 3
        recovered_total = recovery_view["totals"][0]
        assert recovered_total["weighted"] == "9.60"
        assert recovered_total["final"] == "9.60"
        assert {entry["source"] for entry in recovery_view["entries"]} == {
            "evaluation",
            "recovery",
        }
        with engine.connect() as conn:
            assert (
                conn.execute(
                    text(
                        "SELECT count(*) FROM gradebook_entries "
                        "WHERE tenant_id = :tenant AND period_label = '2026-RR'"
                    ),
                    {"tenant": tenant},
                ).scalar_one()
                == 3
            )


def test_export_is_filtered_ordered_and_formula_safe(scenario) -> None:
    app, ids, emails, engine = scenario
    tenant = ids["north"]
    with ExitStack() as stack:
        admin = stack.enter_context(TestClient(app, base_url=ORIGIN))
        teacher = stack.enter_context(TestClient(app, base_url=ORIGIN))
        teacher2 = stack.enter_context(TestClient(app, base_url=ORIGIN))
        admin_csrf = login(admin, emails["admin"], tenant)
        csrf = login(teacher, emails["teacher"], tenant)
        login(teacher2, emails["teacher2"], tenant)
        policy = published_policy(admin, admin_csrf, tenant, period="2026-CSV")
        one, two = ids["student_1"], ids["student_2"]
        for student, category, label, points, status in (
            (one, "exam", "Examen", "8.00", "confirmed"),
            (one, "tasks", "Tarea", "8.00", "confirmed"),
            (two, "exam", "Examen", None, "absent"),
            (two, "tasks", "Tarea", "0.00", "confirmed"),
        ):
            response = create_entry(
                teacher,
                csrf,
                tenant,
                policy_id=policy["id"],
                student_id=student,
                period_label="2026-CSV",
                category=category,
                label=label,
                points=points,
                status=status,
            )
            assert response.status_code == 201, response.text

        with engine.begin() as conn:
            conn.execute(
                text(
                    "UPDATE students SET external_id = '-00124', "
                    "first_name = '=cmd' WHERE id = :id"
                ),
                {"id": one},
            )
            conn.execute(
                text("UPDATE students SET last_name = 'Zeta' WHERE id = :id"),
                {"id": two},
            )

        response = teacher.get(
            f"{API}/tenants/{tenant}/gradebook/export",
            params={"period": "2026-CSV", "group": str(ids["group_teacher"])},
        )
        assert response.status_code == 200, response.text
        assert response.headers["content-type"].startswith("text/csv")
        assert "attachment" in response.headers["content-disposition"]
        lines = response.text.split("\r\n")
        assert lines[0] == (
            "external_id,first,last,period,category,label,points,max,status,weighted"
        )
        assert lines[1] == (
            "'-00124,'=cmd,Lopez,2026-CSV,exam,Examen,8.00,10.00,confirmed,8.00"
        )
        assert lines[2] == (
            "'-00124,'=cmd,Lopez,2026-CSV,tasks,Tarea,8.00,10.00,confirmed,8.00"
        )
        assert lines[3] == ("00124,Beto,Zeta,2026-CSV,exam,Examen,,10.00,absent,")
        assert lines[4] == (
            "00124,Beto,Zeta,2026-CSV,tasks,Tarea,0.00,10.00,confirmed,"
        )
        assert lines[5] == ""

        assert (
            teacher.get(
                f"{API}/tenants/{tenant}/gradebook/export",
                params={"period": "2026-CSV"},
            ).status_code
            == 200
        )
        assert (
            teacher.get(
                f"{API}/tenants/{tenant}/gradebook/export",
                params={"period": "2026-CSV", "group": str(ids["group_teacher2"])},
            ).status_code
            == 404
        )
        assert (
            teacher2.get(
                f"{API}/tenants/{tenant}/gradebook/export",
                params={"period": "2026-CSV", "group": str(ids["group_teacher"])},
            ).status_code
            == 404
        )
        assert (
            admin.get(
                f"{API}/tenants/{tenant}/gradebook/export",
                params={"period": "2026-CSV", "group": str(ids["group_teacher"])},
            ).status_code
            == 200
        )
        assert (
            teacher.get(f"{API}/tenants/{tenant}/gradebook/export").status_code == 422
        )
