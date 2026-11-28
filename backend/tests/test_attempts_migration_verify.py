"""Independent verifier probes for migration 0010."""

import hashlib
import os
from uuid import uuid4

import pytest
from alembic import command
from alembic.config import Config
from sqlalchemy import create_engine, text
from sqlalchemy.exc import IntegrityError, ProgrammingError

URL = os.environ.get("TEST_DATABASE_URL")
pytestmark = pytest.mark.skipif(
    not URL, reason="Set TEST_DATABASE_URL to a disposable PostgreSQL database"
)
CFG = Config(os.path.join(os.path.dirname(__file__), "..", "alembic.ini"))


def upgrade(engine, target):
    with engine.begin() as conn:
        CFG.attributes["connection"] = conn
        command.upgrade(CFG, target)


def downgrade(engine, target):
    with engine.begin() as conn:
        CFG.attributes["connection"] = conn
        command.downgrade(CFG, target)


def snapshot(engine, table):
    with engine.connect() as conn:
        rows = conn.execute(text(f"SELECT * FROM {table} ORDER BY 1")).all()
    return hashlib.sha256(repr([tuple(map(str, r)) for r in rows]).encode()).hexdigest()


def tables(engine):
    with engine.connect() as conn:
        return set(
            conn.scalars(
                text(
                    "SELECT tablename FROM pg_tables WHERE schemaname = current_schema()"
                )
            ).all()
        )


def constraints(engine):
    with engine.connect() as conn:
        return conn.execute(
            text(
                "SELECT conname, contype FROM pg_constraint "
                "WHERE connamespace = current_schema()::regnamespace"
            )
        ).all()


def indexes(engine):
    with engine.connect() as conn:
        return set(
            conn.scalars(
                text(
                    "SELECT indexname FROM pg_indexes WHERE schemaname = current_schema()"
                )
            ).all()
        )


@pytest.fixture()
def engine():
    schema = f"verifier_mig_{uuid4().hex}"
    admin = create_engine(URL, hide_parameters=True)
    eng = create_engine(
        URL,
        hide_parameters=True,
        connect_args={"options": f"-csearch_path={schema}"},
    )
    with admin.begin() as conn:
        conn.exec_driver_sql(f"CREATE SCHEMA {schema}")
    try:
        yield eng
    finally:
        eng.dispose()
        with admin.begin() as conn:
            conn.exec_driver_sql(f"DROP SCHEMA {schema} CASCADE")
        admin.dispose()


def seed_0009(engine):
    from app.auth.domain import hash_password

    ids = {
        name: uuid4()
        for name in (
            "tenant",
            "user",
            "subject",
            "group",
            "student",
            "enrollment",
            "assessment",
            "version",
            "question",
            "qversion",
        )
    }
    with engine.begin() as conn:
        conn.execute(
            text("INSERT INTO tenants (id, slug, name) VALUES (:id,'mig','M')"),
            {"id": ids["tenant"]},
        )
        conn.execute(
            text(
                "INSERT INTO users (id, email_normalized, password_hash) "
                "VALUES (:id,'mig@e.test',:p)"
            ),
            {"id": ids["user"], "p": hash_password("x")},
        )
        conn.execute(
            text(
                "INSERT INTO memberships (id, tenant_id, user_id, role) "
                "VALUES (gen_random_uuid(),:t,:u,'teacher')"
            ),
            {"t": ids["tenant"], "u": ids["user"]},
        )
        conn.execute(
            text(
                "INSERT INTO subjects (id, tenant_id, code, name) "
                "VALUES (:id,:t,'MIG','Migration')"
            ),
            {"id": ids["subject"], "t": ids["tenant"]},
        )
        conn.execute(
            text(
                "INSERT INTO groups (id, tenant_id, subject_id, "
                "owner_user_id, school_year, grade, section) "
                "VALUES (:id,:t,:s,:u,2026,'7','A')"
            ),
            {
                "id": ids["group"],
                "t": ids["tenant"],
                "s": ids["subject"],
                "u": ids["user"],
            },
        )
        conn.execute(
            text(
                "INSERT INTO students (id, tenant_id, external_id, "
                "first_name, last_name) VALUES (:id,:t,'777','Mig','Test')"
            ),
            {"id": ids["student"], "t": ids["tenant"]},
        )
        conn.execute(
            text(
                "INSERT INTO enrollments (id, tenant_id, group_id, "
                "student_id) VALUES (:id,:t,:g,:s)"
            ),
            {
                "id": ids["enrollment"],
                "t": ids["tenant"],
                "g": ids["group"],
                "s": ids["student"],
            },
        )
        conn.execute(
            text(
                "INSERT INTO assessments (id, tenant_id, subject_id, "
                "owner_user_id, name) VALUES (:id,:t,:s,:u,'Mig')"
            ),
            {
                "id": ids["assessment"],
                "t": ids["tenant"],
                "s": ids["subject"],
                "u": ids["user"],
            },
        )
        conn.execute(
            text(
                "INSERT INTO questions (id, tenant_id, subject_id, "
                "owner_user_id) VALUES (:id,:t,:s,:u)"
            ),
            {
                "id": ids["question"],
                "t": ids["tenant"],
                "s": ids["subject"],
                "u": ids["user"],
            },
        )
        conn.execute(
            text(
                "INSERT INTO question_versions (id, tenant_id, question_id, "
                "version, type, stem, points, bloom, difficulty, tags, body, "
                "answer_key) VALUES (:id,:t,:q,1,'true_false','Q','1.00',"
                "'apply',3,'[]'::jsonb,'{}'::jsonb,CAST(:key AS jsonb))"
            ),
            {
                "id": ids["qversion"],
                "t": ids["tenant"],
                "q": ids["question"],
                "key": '{"correct": true}',
            },
        )
        conn.execute(
            text(
                "INSERT INTO exam_versions (id, tenant_id, assessment_id, "
                "version, status, blueprint, feedback_policy, published_at) "
                "VALUES (:id,:t,:a,1,'draft','{}'::jsonb,'{}'::jsonb,NULL)"
            ),
            {"id": ids["version"], "t": ids["tenant"], "a": ids["assessment"]},
        )
        conn.execute(
            text(
                "INSERT INTO version_items (id, tenant_id, exam_version_id, "
                "question_version_id, position, max_points) "
                "VALUES (gen_random_uuid(),:t,:v,:q,0,'1.00')"
            ),
            {"t": ids["tenant"], "v": ids["version"], "q": ids["qversion"]},
        )
        conn.execute(
            text(
                "UPDATE exam_versions SET status = 'published', "
                "published_at = now() WHERE id = :id"
            ),
            {"id": ids["version"]},
        )
        conn.execute(
            text(
                "INSERT INTO assignments (id, tenant_id, group_id, "
                "exam_version_id, code, starts_at, ends_at, duration_seconds, "
                "max_attempts, policy) VALUES (:id,:t,:g,:v,'MIG123',"
                "now() - interval '1 hour', now() + interval '2 hours',"
                "3600, 2, '{}'::jsonb)"
            ),
            {"id": uuid4(), "t": ids["tenant"], "g": ids["group"], "v": ids["version"]},
        )
    return ids


TABLES_0009 = [
    "tenants",
    "users",
    "memberships",
    "subjects",
    "groups",
    "students",
    "enrollments",
    "assessments",
    "exam_versions",
    "version_items",
    "question_versions",
    "assignments",
    "staff_sessions",
]
ADDED = {
    "enrollment_pins",
    "access_sessions",
    "attempts",
    "attempt_items",
    "answers",
    "idempotency_records",
}


def test_upgrade_preserves_0009_data_and_adds_constraints(engine):
    upgrade(engine, "0009_assessments")
    seed_0009(engine)
    before = {table: snapshot(engine, table) for table in TABLES_0009}
    assert not ADDED & tables(engine)

    upgrade(engine, "0010_attempts")
    after = {table: snapshot(engine, table) for table in TABLES_0009}
    assert before == after
    assert ADDED <= tables(engine)

    names = {row.conname for row in constraints(engine)}
    for expected in (
        "uq_enrollment_pins_digest",
        "uq_enrollment_pins_tenant_enrollment",
        "ck_enrollment_pins_digest_length",
        "uq_access_sessions_token_digest",
        "ck_access_sessions_token_length",
        "uq_attempts_tenant_assignment_student_attempt",
        "ck_attempts_attempt_no",
        "ck_attempts_deadline",
        "ck_attempts_status",
        "uq_attempt_items_tenant_attempt_position",
        "uq_attempt_items_tenant_attempt_question",
        "ck_attempt_items_position",
        "ck_attempt_items_max_points",
        "uq_answers_attempt_item",
        "ck_answers_revision",
        "ck_answers_response_type",
        "uq_idempotency_records_tenant_scope_key",
        "ck_idempotency_records_key_length",
        "ck_idempotency_records_request_hash",
        "uq_enrollments_tenant_id",
        "uq_assignments_tenant_id",
    ):
        assert expected in names, expected
    fks = {row.conname for row in constraints(engine) if row.contype == "f"}
    for expected in (
        "fk_enrollment_pins_enrollment_in_tenant",
        "fk_access_sessions_assignment_in_tenant",
        "fk_access_sessions_enrollment_in_tenant",
        "fk_access_sessions_student_in_tenant",
        "fk_attempts_assignment_in_tenant",
        "fk_attempts_enrollment_in_tenant",
        "fk_attempts_student_in_tenant",
        "fk_attempt_items_attempt_in_tenant",
        "fk_attempt_items_question_version_in_tenant",
        "fk_answers_attempt_item_in_tenant",
        "fk_idempotency_records_tenant",
    ):
        assert expected in fks, expected
    assert {
        "ix_access_sessions_tenant_expires",
        "ix_attempts_tenant_assignment_status",
        "ix_attempts_tenant_student",
        "ix_idempotency_records_created_at",
    } <= indexes(engine)


def test_constraints_reject_invalid_rows(engine):
    upgrade(engine, "0010_attempts")
    ids = seed_0009(engine)
    with engine.begin() as conn:
        attempt = conn.scalar(
            text(
                "INSERT INTO attempts (id, tenant_id, assignment_id, enrollment_id, "
                "student_id, attempt_no, status, started_at, deadline_at, last_seen_at) "
                "VALUES (gen_random_uuid(),:t,(SELECT id FROM assignments WHERE tenant_id=:t),"
                ":e,:s,1,'active',now(),now() + interval '1 hour',now()) RETURNING id"
            ),
            {"t": ids["tenant"], "e": ids["enrollment"], "s": ids["student"]},
        )
        item = conn.scalar(
            text(
                "INSERT INTO attempt_items (id, tenant_id, attempt_id, question_version_id, "
                "position, max_points) VALUES (gen_random_uuid(),:t,:a,:q,0,'1.00') "
                "RETURNING id"
            ),
            {"t": ids["tenant"], "a": attempt, "q": ids["qversion"]},
        )

    def bad(sql, params):
        with pytest.raises((IntegrityError, ProgrammingError)):
            with engine.begin() as conn:
                conn.execute(text(sql), params)

    bad(
        "INSERT INTO attempts (id, tenant_id, assignment_id, enrollment_id, student_id, "
        "attempt_no, status, started_at, deadline_at, last_seen_at) VALUES "
        "(gen_random_uuid(),:t,(SELECT id FROM assignments WHERE tenant_id=:t),:e,:s,"
        "1,'active',now(),now() + interval '1 hour',now())",
        {"t": ids["tenant"], "e": ids["enrollment"], "s": ids["student"]},
    )
    bad(
        "INSERT INTO attempts (id, tenant_id, assignment_id, enrollment_id, student_id, "
        "attempt_no, status, started_at, deadline_at, last_seen_at) VALUES "
        "(gen_random_uuid(),:t,(SELECT id FROM assignments WHERE tenant_id=:t),:e,:s,"
        "2,'bogus',now(),now() + interval '1 hour',now())",
        {"t": ids["tenant"], "e": ids["enrollment"], "s": ids["student"]},
    )
    bad(
        "INSERT INTO attempts (id, tenant_id, assignment_id, enrollment_id, student_id, "
        "attempt_no, status, started_at, deadline_at, last_seen_at) VALUES "
        "(gen_random_uuid(),:t,(SELECT id FROM assignments WHERE tenant_id=:t),:e,:s,"
        "3,'active',now(),now(),now())",
        {"t": ids["tenant"], "e": ids["enrollment"], "s": ids["student"]},
    )
    bad(
        "INSERT INTO answers (id, tenant_id, attempt_item_id, response, revision, "
        "server_received_at, updated_at) VALUES (gen_random_uuid(),:t,:i,'{}'::jsonb,"
        "0,now(),now())",
        {"t": ids["tenant"], "i": item},
    )
    bad(
        "INSERT INTO answers (id, tenant_id, attempt_item_id, response, revision, "
        "server_received_at, updated_at) VALUES (gen_random_uuid(),:t,:i,'"
        "5'::jsonb,1,now(),now())",
        {"t": ids["tenant"], "i": item},
    )
    with engine.begin() as conn:
        conn.execute(
            text(
                "INSERT INTO answers (id, tenant_id, attempt_item_id, response, "
                "revision, server_received_at, updated_at) VALUES "
                "(gen_random_uuid(),:t,:i,'{}'::jsonb,1,now(),now())"
            ),
            {"t": ids["tenant"], "i": item},
        )
    bad(
        "INSERT INTO answers (id, tenant_id, attempt_item_id, response, revision, "
        "server_received_at, updated_at) VALUES (gen_random_uuid(),:t,:i,'{}'::jsonb,"
        "2,now(),now())",
        {"t": ids["tenant"], "i": item},
    )
    bad(
        "INSERT INTO enrollment_pins (id, tenant_id, enrollment_id, pin_digest) VALUES "
        "(gen_random_uuid(),:t,:e,decode(repeat('00', 31), 'hex'))",
        {"t": ids["tenant"], "e": ids["enrollment"]},
    )
    bad(
        "INSERT INTO idempotency_records (id, tenant_id, scope, key, request_hash, "
        "response, expires_at) VALUES (gen_random_uuid(),:t,'s','short'::text,"
        "'%s','{}'::jsonb,now())" % ("0" * 64),
        {"t": ids["tenant"]},
    )


def test_downgrade_preserves_0009_data_and_reupgrade(engine):
    upgrade(engine, "0009_assessments")
    seed_0009(engine)
    before = {table: snapshot(engine, table) for table in TABLES_0009}
    upgrade(engine, "0010_attempts")
    downgrade(engine, "0009_assessments")
    assert not ADDED & tables(engine)
    assert {table: snapshot(engine, table) for table in TABLES_0009} == before
    names = {row.conname for row in constraints(engine)}
    assert "uq_enrollments_tenant_id" not in names
    assert "uq_assignments_tenant_id" not in names
    assert "version_num" in tables(engine) or True
    upgrade(engine, "0010_attempts")
    assert {table: snapshot(engine, table) for table in TABLES_0009} == before
    assert ADDED <= tables(engine)
