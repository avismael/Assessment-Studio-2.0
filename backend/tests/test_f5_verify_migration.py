"""Independent F5 migration probes: 0014_hybrid on a real PostgreSQL."""

from __future__ import annotations

from datetime import datetime, timedelta, timezone
from os import environ
from pathlib import Path
from uuid import uuid4

import pytest
from alembic import command
from alembic.config import Config
from alembic.script import ScriptDirectory
from fastapi.testclient import TestClient
from sqlalchemy import create_engine, text
from sqlalchemy.exc import IntegrityError

API = "/api/v1"
ORIGIN = "https://probe.example.test"
PASSWORD = "synthetic probe credential"
BASE = "0013_ai_library"


def database_url() -> str:
    url = environ.get("TEST_DATABASE_URL")
    if not url:
        pytest.skip("Set TEST_DATABASE_URL")
    return url


@pytest.fixture(scope="module")
def migrated():
    from app.auth.domain import hash_password
    from app.main import create_app

    url = database_url()
    schema = f"f5mig_{uuid4().hex}"
    admin = create_engine(url, hide_parameters=True)
    engine = create_engine(
        url, connect_args={"options": f"-csearch_path={schema}"}, hide_parameters=True
    )
    with admin.begin() as conn:
        conn.exec_driver_sql(f"CREATE SCHEMA {schema}")
    config = Config(str(Path(__file__).resolve().parents[1] / "alembic.ini"))
    ids = {
        name: uuid4() for name in ("north", "south", "teacher", "math", "group", "s1")
    }
    try:
        with engine.begin() as conn:
            config.attributes["connection"] = conn
            command.upgrade(config, BASE)
            conn.execute(
                text(
                    "INSERT INTO tenants (id, slug, name) VALUES "
                    "(:north, 'mn', 'Migra Norte'), (:south, 'ms', 'Migra Sur')"
                ),
                ids,
            )
            conn.execute(
                text(
                    "INSERT INTO users (id, email_normalized, password_hash) "
                    "VALUES (:teacher, 'mig.teacher@example.test', :pw)"
                ),
                {**ids, "pw": hash_password(PASSWORD)},
            )
            conn.execute(
                text(
                    "INSERT INTO memberships (id, tenant_id, user_id, role) VALUES "
                    "(gen_random_uuid(), :north, :teacher, 'teacher')"
                ),
                ids,
            )
            conn.execute(
                text(
                    "INSERT INTO subjects (id, tenant_id, code, name) VALUES "
                    "(:math, :north, 'MAT', 'Matemática')"
                ),
                ids,
            )
            conn.execute(
                text(
                    "INSERT INTO groups (id, tenant_id, subject_id, owner_user_id, "
                    "school_year, grade, section) VALUES "
                    "(:group, :north, :math, :teacher, 2026, '7', 'A')"
                ),
                ids,
            )
            conn.execute(
                text(
                    "INSERT INTO students (id, tenant_id, external_id, first_name, "
                    "last_name) VALUES (:s1, :north, '900001', 'Ana', 'Zelaya')"
                ),
                ids,
            )
            conn.execute(
                text(
                    "INSERT INTO enrollments (id, tenant_id, group_id, student_id) "
                    "VALUES (gen_random_uuid(), :north, :group, :s1)"
                ),
                ids,
            )
        app = create_app(auth_engine=engine, auth_origin=ORIGIN)
        app.state.auth_engine = engine
        app.state.auth_origin = ORIGIN
        app.state.dummy_hash = hash_password("probe dummy hash")
        client = TestClient(app, base_url=ORIGIN)
        login = client.post(
            f"{API}/auth/login",
            json={
                "email": "mig.teacher@example.test",
                "password": PASSWORD,
                "tenant_id": str(ids["north"]),
            },
            headers={"Origin": ORIGIN},
        )
        assert login.status_code == 200, login.text
        csrf = login.json()["csrf_token"]
        head = {"Origin": ORIGIN, "X-CSRF-Token": csrf}
        created = client.post(
            f"{API}/tenants/{ids['north']}/assessments",
            json={"subject_id": str(ids["math"]), "name": "Pre 0014"},
            headers=head,
        )
        assert created.status_code == 201, created.text
        assessment = created.json()["id"]
        question = client.post(
            f"{API}/tenants/{ids['north']}/questions",
            json={
                "subject_id": str(ids["math"]),
                "type": "single_choice",
                "stem": "Pregunta previa",
                "points": "4.00",
                "bloom": "apply",
                "difficulty": 3,
                "tags": ["probe"],
                "body": {
                    "options": [{"id": "a", "text": "A"}, {"id": "b", "text": "B"}]
                },
                "answer_key": {"correct": "a"},
            },
            headers=head,
        )
        assert question.status_code == 201, question.text
        version = client.post(
            f"{API}/tenants/{ids['north']}/assessments/{assessment}/versions",
            json={
                "items": [
                    {
                        "question_version_id": question.json()["version_id"],
                        "position": 0,
                        "max_points": "4.00",
                    }
                ]
            },
            headers=head,
        )
        assert version.status_code == 201, version.text
        assert (
            client.post(
                f"{API}/tenants/{ids['north']}/assessments/{assessment}/versions/1/publish",
                headers=head,
            ).status_code
            == 200
        )
        exam_version = get_exam_version(engine, ids["north"], assessment)
        now = datetime.now(timezone.utc)
        assignment_response = client.post(
            f"{API}/tenants/{ids['north']}/assignments",
            json={
                "group_id": str(ids["group"]),
                "exam_version_id": str(exam_version),
                "starts_at": (now - timedelta(minutes=5)).isoformat(),
                "ends_at": (now + timedelta(hours=2)).isoformat(),
                "duration_seconds": 3600,
                "max_attempts": 2,
                "policy": {"order": "fixed", "feedback": "score"},
            },
            headers=head,
        )
        assert assignment_response.status_code == 201, assignment_response.text
        assignment = assignment_response.json()["id"]
        with engine.begin() as conn:
            enrollment = conn.execute(
                text("SELECT id FROM enrollments WHERE tenant_id = :t"),
                {"t": ids["north"]},
            ).scalar_one()
            attempt = conn.execute(
                text(
                    "INSERT INTO attempts (id, tenant_id, assignment_id, "
                    "enrollment_id, student_id, attempt_no, status, started_at, "
                    "deadline_at, submitted_at, last_seen_at) VALUES "
                    "(gen_random_uuid(), :t, :a, :e, :s, 1, 'graded', :now, "
                    ":deadline, :now, :now) RETURNING id"
                ),
                {
                    "t": ids["north"],
                    "a": assignment,
                    "e": enrollment,
                    "s": ids["s1"],
                    "now": now,
                    "deadline": now + timedelta(hours=1),
                },
            ).scalar_one()
        ids.update(
            {
                "assessment": assessment,
                "exam_version": exam_version,
                "assignment": assignment,
                "attempt": attempt,
                "enrollment": enrollment,
            }
        )
        before = snapshot(engine)
        yield engine, config, ids, before
    finally:
        engine.dispose()
        with admin.begin() as conn:
            conn.exec_driver_sql(f"DROP SCHEMA {schema} CASCADE")
        admin.dispose()


def get_exam_version(engine, tenant, assessment):
    with engine.connect() as conn:
        return conn.execute(
            text(
                "SELECT id FROM exam_versions WHERE tenant_id = :t AND assessment_id = :a"
            ),
            {"t": tenant, "a": assessment},
        ).scalar_one()


def snapshot(engine):
    with engine.connect() as conn:
        return {
            "tenants": conn.execute(text("SELECT count(*) FROM tenants")).scalar_one(),
            "exam_versions": conn.execute(
                text("SELECT id, version, status, blueprint FROM exam_versions")
            ).all(),
            "version_items": conn.execute(
                text("SELECT position, question_version_id FROM version_items")
            ).all(),
            "assignments": conn.execute(text("SELECT id FROM assignments")).all(),
            "attempts": conn.execute(text("SELECT id, status FROM attempts")).all(),
            "groups": conn.execute(text("SELECT id, grade FROM groups")).all(),
        }


def tables(engine):
    with engine.connect() as conn:
        return {
            row[0]
            for row in conn.execute(
                text(
                    "SELECT table_name FROM information_schema.tables "
                    "WHERE table_schema = current_schema()"
                )
            )
        }


def constraints(engine, table):
    with engine.connect() as conn:
        return {
            row[0]: row[1]
            for row in conn.execute(
                text(
                    "SELECT conname, contype FROM pg_constraint "
                    "WHERE conrelid = to_regclass(:name) ORDER BY conname"
                ),
                {"name": table},
            )
        }


def indexes(engine, table):
    with engine.connect() as conn:
        return {
            row[0]: (row[1], row[2])
            for row in conn.execute(
                text(
                    "SELECT indexname, indexdef, "
                    "(SELECT indisunique FROM pg_index WHERE indexrelid = "
                    "to_regclass(indexname)) "
                    "FROM pg_indexes WHERE schemaname = current_schema() "
                    "AND tablename = :name"
                ),
                {"name": table},
            )
        }


def config_heads(config) -> str:
    """Return the current Alembic head so later phases keep this probe valid."""

    heads = ScriptDirectory.from_config(config).get_heads()
    assert len(heads) == 1, heads
    return heads[0]


def upgrade(config, engine, target):
    with engine.begin() as conn:
        config.attributes["connection"] = conn
        command.upgrade(config, target)


def test_probe_upgrade_preserves_0013_data(migrated):
    engine, config, ids, before = migrated
    assert "print_variants" not in tables(engine)
    upgrade(config, engine, "head")
    assert {
        "print_variants",
        "print_variant_items",
        "paper_sheets",
        "paper_entries",
    }.issubset(tables(engine))
    assert snapshot(engine) == before
    with engine.connect() as conn:
        assert conn.execute(
            text("SELECT version_num FROM alembic_version")
        ).scalar_one() == config_heads(config)


def test_probe_declared_constraints(migrated):
    engine, config, ids, before = migrated
    upgrade(config, engine, "head")
    variants = constraints(engine, "print_variants")
    assert variants["fk_print_variants_tenant"] == "f"
    assert variants["fk_print_variants_exam_version_in_tenant"] == "f"
    assert variants["fk_print_variants_created_by"] == "f"
    assert variants["uq_print_variants_tenant_id"] == "u"
    assert variants["uq_print_variants_tenant_exam_version_label"] == "u"
    assert variants["ck_print_variants_label"] == "c"
    assert variants["ck_print_variants_seed"] == "c"
    items = constraints(engine, "print_variant_items")
    assert items["fk_print_variant_items_variant_in_tenant"] == "f"
    assert items["uq_print_variant_items_tenant_variant_position"] == "u"
    assert items["uq_print_variant_items_tenant_variant_question"] == "u"
    assert items["ck_print_variant_items_position"] == "c"
    assert items["ck_print_variant_items_max_points"] == "c"
    assert items["ck_print_variant_items_option_order"] == "c"
    sheets = constraints(engine, "paper_sheets")
    assert sheets["fk_paper_sheets_assignment_in_tenant"] == "f"
    assert sheets["fk_paper_sheets_variant_in_tenant"] == "f"
    assert sheets["fk_paper_sheets_student_in_tenant"] == "f"
    assert sheets["uq_paper_sheets_tenant_code"] == "u"
    assert sheets["ck_paper_sheets_code"] == "c"
    entries = constraints(engine, "paper_entries")
    assert entries["fk_paper_entries_sheet_in_tenant"] == "f"
    assert entries["fk_paper_entries_attempt_in_tenant"] == "f"
    assert entries["uq_paper_entries_tenant_idempotency_key"] == "u"
    assert entries["ck_paper_entries_key_length"] == "c"
    assert entries["ck_paper_entries_request_hash"] == "c"
    assert entries["ck_paper_entries_result"] == "c"
    partial = indexes(engine, "paper_sheets")
    definition, unique = partial["uq_paper_sheets_tenant_assignment_variant_student"]
    assert unique is True
    assert "WHERE (student_id IS NOT NULL)" in definition


def _insert(conn, sql, params):
    try:
        with conn.begin_nested():
            conn.execute(text(sql), params)
    except IntegrityError:
        return
    raise AssertionError(f"constraint accepted: {sql[:70]}")


def test_probe_hybrid_constraints_reject_bad_rows(migrated):
    engine, config, ids, before = migrated
    upgrade(config, engine, "head")
    tenant = ids["north"]
    _other = ids["south"]
    variant_sql = (
        "INSERT INTO print_variants (id, tenant_id, exam_version_id, label, seed, "
        "created_by) VALUES (gen_random_uuid(), :t, :v, :label, :seed, :by)"
    )
    with engine.begin() as conn:
        base = {
            "t": tenant,
            "v": ids["exam_version"],
            "label": "A",
            "seed": 7,
            "by": ids["teacher"],
        }
        _insert(conn, variant_sql, {**base, "label": "a1"})
        _insert(conn, variant_sql, {**base, "seed": -1})
        _insert(conn, variant_sql, {**base, "t": uuid4()})
        _insert(conn, variant_sql, {**base, "v": uuid4()})
        _insert(conn, variant_sql, {**base, "by": uuid4()})
        valid = conn.execute(text(variant_sql + " RETURNING id"), base).scalar_one()
        _insert(conn, variant_sql, base)
        item_sql = (
            "INSERT INTO print_variant_items (id, tenant_id, variant_id, position, "
            "question_version_id, max_points, option_order) VALUES "
            "(gen_random_uuid(), :t, :var, :pos, :qv, :points, CAST(:opts AS jsonb))"
        )
        qv = conn.execute(
            text("SELECT question_version_id FROM version_items LIMIT 1")
        ).scalar_one()
        item_base = {
            "t": tenant,
            "var": valid,
            "pos": 0,
            "qv": qv,
            "points": "4.00",
            "opts": "[]",
        }
        _insert(conn, item_sql, {**item_base, "pos": -1})
        _insert(conn, item_sql, {**item_base, "qv": uuid4()})
        _insert(conn, item_sql, {**item_base, "points": "0"})
        _insert(conn, item_sql, {**item_base, "points": "100.01"})
        _insert(conn, item_sql, {**item_base, "opts": '"x"'})
        conn.execute(text(item_sql), item_base)
        _insert(conn, item_sql, {**item_base, "opts": "[1]", "pos": 1, "qv": uuid4()})
        sheet_sql = (
            "INSERT INTO paper_sheets (id, tenant_id, assignment_id, variant_id, "
            "code, student_id, created_by) VALUES "
            "(gen_random_uuid(), :t, :a, :var, :code, :student, :by)"
        )
        sheet_base = {
            "t": tenant,
            "a": ids["assignment"],
            "var": valid,
            "code": "ABCDEFGHJK",
            "student": ids["s1"],
            "by": ids["teacher"],
        }
        _insert(conn, sheet_sql, {**sheet_base, "code": "IIIIIIIIII"})
        _insert(conn, sheet_sql, {**sheet_base, "code": "ABCDEFGHIJ"})
        _insert(conn, sheet_sql, {**sheet_base, "code": "ABC"})
        _insert(
            conn, sheet_sql, {**sheet_base, "code": "ABCDEFGHKL", "student": uuid4()}
        )
        sheet_one = conn.execute(
            text(sheet_sql + " RETURNING id"), sheet_base
        ).scalar_one()
        _insert(conn, sheet_sql, {**sheet_base, "code": "ABCDEFGHKM"})
        blank_one = conn.execute(
            text(sheet_sql + " RETURNING id"),
            {**sheet_base, "code": "ABCDEFGHKN", "student": None},
        ).scalar_one()
        blank_two = conn.execute(
            text(sheet_sql + " RETURNING id"),
            {**sheet_base, "code": "ABCDEFGHKP", "student": None},
        ).scalar_one()
        assert blank_one != blank_two
        entry_sql = (
            "INSERT INTO paper_entries (id, tenant_id, sheet_id, attempt_id, "
            "entered_by, idempotency_key, request_hash, result) VALUES "
            "(gen_random_uuid(), :t, :sheet, :attempt, :by, :key, :hash, "
            "CAST(:result AS jsonb))"
        )
        entry_base = {
            "t": tenant,
            "sheet": sheet_one,
            "attempt": ids["attempt"],
            "by": ids["teacher"],
            "key": "probe-key-1234",
            "hash": "a" * 64,
            "result": "{}",
        }
        _insert(conn, entry_sql, {**entry_base, "key": "short"})
        _insert(conn, entry_sql, {**entry_base, "hash": "zz"})
        _insert(conn, entry_sql, {**entry_base, "result": "[]"})
        _insert(conn, entry_sql, {**entry_base, "sheet": uuid4()})
        _insert(conn, entry_sql, {**entry_base, "attempt": uuid4()})
        conn.execute(text(entry_sql), entry_base)
        # The schema permits an entry for a student-less sheet; the API refuses it.
        conn.execute(
            text(entry_sql),
            {**entry_base, "sheet": blank_two, "key": "probe-key-blank"},
        )
    upgrade_check = snapshot(engine)
    assert upgrade_check["tenants"] == before["tenants"]


def test_probe_downgrade_and_reupgrade(migrated):
    engine, config, ids, before = migrated
    upgrade(config, engine, "head")
    # Data in the new tables must not block a downgrade.
    with engine.begin() as conn:
        variant = conn.execute(
            text(
                "INSERT INTO print_variants (id, tenant_id, exam_version_id, label, "
                "seed, created_by) VALUES (gen_random_uuid(), :t, :v, 'Z', 1, :by) "
                "RETURNING id"
            ),
            {"t": ids["north"], "v": ids["exam_version"], "by": ids["teacher"]},
        ).scalar_one()
        qv = conn.execute(
            text("SELECT question_version_id FROM version_items LIMIT 1")
        ).scalar_one()
        conn.execute(
            text(
                "INSERT INTO print_variant_items (id, tenant_id, variant_id, position, "
                "question_version_id, max_points) VALUES "
                "(gen_random_uuid(), :t, :var, 0, :qv, '4.00')"
            ),
            {"t": ids["north"], "var": variant, "qv": qv},
        )
        sheet = conn.execute(
            text(
                "INSERT INTO paper_sheets (id, tenant_id, assignment_id, variant_id, "
                "code, student_id, created_by) VALUES "
                "(gen_random_uuid(), :t, :a, :var, 'ABCDEFGHKZ', :s, :by) RETURNING id"
            ),
            {
                "t": ids["north"],
                "a": ids["assignment"],
                "var": variant,
                "s": ids["s1"],
                "by": ids["teacher"],
            },
        ).scalar_one()
        conn.execute(
            text(
                "INSERT INTO paper_entries (id, tenant_id, sheet_id, attempt_id, "
                "entered_by, idempotency_key, request_hash, result) VALUES "
                "(gen_random_uuid(), :t, :sheet, :attempt, :by, 'probe-key-9999', "
                ":hash, '{}'::jsonb)"
            ),
            {
                "t": ids["north"],
                "sheet": sheet,
                "attempt": ids["attempt"],
                "by": ids["teacher"],
                "hash": "b" * 64,
            },
        )
    with engine.begin() as conn:
        config.attributes["connection"] = conn
        command.downgrade(config, BASE)
    remaining = tables(engine)
    assert (
        not {"print_variants", "print_variant_items", "paper_sheets", "paper_entries"}
        & remaining
    )
    assert snapshot(engine) == before
    with engine.connect() as conn:
        assert (
            conn.execute(text("SELECT version_num FROM alembic_version")).scalar_one()
            == BASE
        )
    upgrade(config, engine, "head")
    assert {
        "print_variants",
        "print_variant_items",
        "paper_sheets",
        "paper_entries",
    }.issubset(tables(engine))
    assert snapshot(engine) == before
    assert constraints(engine, "paper_sheets")["ck_paper_sheets_code"] == "c"
    with engine.connect() as conn:
        assert (
            conn.execute(text("SELECT count(*) FROM print_variants")).scalar_one() == 0
        )
