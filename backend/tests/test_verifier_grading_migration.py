"""Independent verifier probes for migration 0011 upgrade/downgrade/re-upgrade."""

from datetime import datetime, timedelta, timezone
from os import environ
from pathlib import Path
from uuid import uuid4

import pytest
from alembic import command
from alembic.config import Config
from sqlalchemy import create_engine, text
from sqlalchemy.exc import DBAPIError

BASE = "0010_attempts"
HEAD = "0011_grading"


@pytest.fixture
def db():
    url = environ.get("TEST_DATABASE_URL")
    if not url:
        pytest.skip("TEST_DATABASE_URL not set")
    schema = f"vprobe_mig_{uuid4().hex}"
    admin = create_engine(url, hide_parameters=True)
    engine = create_engine(
        url, hide_parameters=True, connect_args={"options": f"-csearch_path={schema}"}
    )
    with admin.begin() as conn:
        conn.exec_driver_sql(f"CREATE SCHEMA {schema}")
    config = Config(str(Path(__file__).resolve().parents[1] / "alembic.ini"))
    yield engine, config
    engine.dispose()
    with admin.begin() as conn:
        conn.exec_driver_sql(f"DROP SCHEMA {schema} CASCADE")
    admin.dispose()


def migrate(engine, config, target):
    with engine.begin() as conn:
        config.attributes["connection"] = conn
        command.upgrade(config, target)


def downgrade(engine, config, target):
    with engine.begin() as conn:
        config.attributes["connection"] = conn
        command.downgrade(config, target)


IDS = {}


def seed_0010(engine):
    now = datetime.now(timezone.utc)
    ids = {
        k: uuid4()
        for k in (
            "tenant",
            "user",
            "subject",
            "group",
            "student",
            "enrollment",
            "question",
            "qversion",
            "assessment",
            "eversion",
            "vitem",
            "assignment",
            "attempt",
            "aitem",
            "answer",
        )
    }
    IDS.update(ids)
    with engine.begin() as conn:
        conn.execute(
            text("INSERT INTO tenants (id, slug, name) VALUES (:tenant,'t','T')"), ids
        )
        conn.execute(
            text(
                "INSERT INTO users (id,email_normalized,password_hash) "
                "VALUES (:user,'m@example.test','x')"
            ),
            ids,
        )
        conn.execute(
            text(
                "INSERT INTO subjects (id,tenant_id,code,name) "
                "VALUES (:subject,:tenant,'M','Math')"
            ),
            ids,
        )
        conn.execute(
            text(
                "INSERT INTO groups (id,tenant_id,subject_id,owner_user_id,"
                "school_year,grade,section) VALUES "
                "(:group,:tenant,:subject,:user,2026,'7','A')"
            ),
            ids,
        )
        conn.execute(
            text(
                "INSERT INTO students (id,tenant_id,external_id,first_name,last_name) "
                "VALUES (:student,:tenant,'00123','Ana','Lopez')"
            ),
            ids,
        )
        conn.execute(
            text(
                "INSERT INTO enrollments (id,tenant_id,group_id,student_id) "
                "VALUES (:enrollment,:tenant,:group,:student)"
            ),
            ids,
        )
        conn.execute(
            text(
                "INSERT INTO questions (id,tenant_id,subject_id,owner_user_id) "
                "VALUES (:question,:tenant,:subject,:user)"
            ),
            ids,
        )
        conn.execute(
            text(
                "INSERT INTO question_versions (id,tenant_id,question_id,version,type,stem,"
                "body,answer_key,points,bloom,difficulty,tags) VALUES "
                "(:qversion,:tenant,:question,1,'single_choice','Q','{}'::jsonb,"
                "'{\"correct\":\"a\"}'::jsonb,2.00,'apply',3,'[]'::jsonb)"
            ),
            ids,
        )
        conn.execute(
            text(
                "INSERT INTO assessments (id,tenant_id,subject_id,owner_user_id,name) "
                "VALUES (:assessment,:tenant,:subject,:user,'Exam')"
            ),
            ids,
        )
        conn.execute(
            text(
                "INSERT INTO exam_versions (id,tenant_id,assessment_id,version,status,"
                "blueprint,feedback_policy,published_at) VALUES "
                "(:eversion,:tenant,:assessment,1,'draft','{}'::jsonb,"
                "jsonb_build_object('show_score', true),NULL)"
            ),
            ids,
        )
        conn.execute(
            text(
                "INSERT INTO version_items (id,tenant_id,exam_version_id,question_version_id,"
                "position,max_points) VALUES (:vitem,:tenant,:eversion,:qversion,0,2.00)"
            ),
            ids,
        )
        conn.execute(
            text(
                "UPDATE exam_versions SET status='published', published_at=:now "
                "WHERE id=:eversion"
            ),
            {**ids, "now": now},
        )
        conn.execute(
            text(
                "INSERT INTO assignments (id,tenant_id,group_id,exam_version_id,code,starts_at,"
                "ends_at,duration_seconds,max_attempts,policy) VALUES "
                "(:assignment,:tenant,:group,:eversion,'ABC123',:starts,:ends,3600,2,"
                '\'{"order":"fixed","feedback":"score"}\'::jsonb)'
            ),
            {
                **ids,
                "starts": now - timedelta(hours=1),
                "ends": now + timedelta(hours=1),
            },
        )
        conn.execute(
            text(
                "INSERT INTO attempts (id,tenant_id,assignment_id,enrollment_id,student_id,"
                "attempt_no,status,started_at,deadline_at,submitted_at,last_seen_at) VALUES "
                "(:attempt,:tenant,:assignment,:enrollment,:student,1,'submitted',:started,"
                ":deadline,:submitted,:seen)"
            ),
            {
                **ids,
                "started": now - timedelta(minutes=30),
                "deadline": now + timedelta(minutes=30),
                "submitted": now,
                "seen": now,
            },
        )
        conn.execute(
            text(
                "INSERT INTO attempt_items (id,tenant_id,attempt_id,question_version_id,"
                "position,max_points) VALUES (:aitem,:tenant,:attempt,:qversion,0,2.00)"
            ),
            ids,
        )
        conn.execute(
            text(
                "INSERT INTO answers (id,tenant_id,attempt_item_id,response,revision,"
                "server_received_at,updated_at) VALUES "
                '(:answer,:tenant,:aitem,\'{"option_id":"a"}\'::jsonb,1,:now,:now)'
            ),
            {**ids, "now": now},
        )
    return ids


def snapshot_0010(engine, ids):
    with engine.connect() as conn:
        attempt = conn.execute(
            text(
                "SELECT status, attempt_no, started_at, deadline_at, submitted_at, "
                "last_seen_at, created_at FROM attempts WHERE id=:a"
            ),
            {"a": ids["attempt"]},
        ).one()
        answer = conn.execute(
            text(
                "SELECT response::text, revision, server_received_at, updated_at "
                "FROM answers WHERE id=:a"
            ),
            {"a": ids["answer"]},
        ).one()
        vi = conn.execute(
            text("SELECT position, max_points FROM version_items WHERE id=:i"),
            {"i": ids["vitem"]},
        ).one()
    return tuple(map(tuple, (attempt, answer, vi)))


def test_upgrade_preserves_0010_and_adds_guards(db):
    engine, config = db
    migrate(engine, config, BASE)
    ids = seed_0010(engine)
    before = snapshot_0010(engine, ids)
    migrate(engine, config, HEAD)
    assert snapshot_0010(engine, ids) == before
    with engine.connect() as conn:
        row = conn.execute(
            text(
                "SELECT status, earned_points, max_points, score, graded_at "
                "FROM attempts WHERE id=:a"
            ),
            {"a": ids["attempt"]},
        ).one()
    assert tuple(row) == ("submitted", None, None, None, None)
    with engine.connect() as conn:
        tables = set(
            conn.execute(
                text(
                    "SELECT table_name FROM information_schema.tables "
                    "WHERE table_schema = current_schema()"
                )
            ).scalars()
        )
        constraints = set(
            conn.execute(
                text(
                    "SELECT conname FROM pg_constraint WHERE conrelid IN "
                    "(SELECT oid FROM pg_class WHERE relnamespace = current_schema()::regnamespace)"
                )
            ).scalars()
        )
        indexes = set(
            conn.execute(
                text(
                    "SELECT indexname FROM pg_indexes WHERE schemaname = current_schema()"
                )
            ).scalars()
        )
        triggers = set(
            conn.execute(
                text(
                    "SELECT tgname FROM pg_trigger WHERE NOT tgisinternal AND tgrelid IN "
                    "(SELECT oid FROM pg_class WHERE relnamespace = "
                    "current_schema()::regnamespace)"
                )
            ).scalars()
        )
        functions = set(
            conn.execute(
                text(
                    "SELECT proname FROM pg_proc WHERE pronamespace = current_schema()::regnamespace"
                )
            ).scalars()
        )
    assert {"grade_revisions", "audit_events"} <= tables
    assert {
        "uq_answers_tenant_id",
        "fk_grade_revisions_answer_in_tenant",
        "fk_grade_revisions_tenant",
        "fk_grade_revisions_reviewer",
        "ck_grade_revisions_source",
        "ck_grade_revisions_status",
        "ck_grade_revisions_pending_points",
        "ck_grade_revisions_confirmed_points",
        "ck_grade_revisions_manual_rationale",
        "fk_audit_events_tenant",
        "fk_audit_events_actor",
        "ck_audit_events_metadata",
        "ck_attempts_earned_non_negative",
        "ck_attempts_total_max_positive",
        "ck_attempts_score_range",
        "ck_attempts_totals_paired",
        "ck_attempts_earned_within_max",
        "ck_attempts_score_formula",
    } <= constraints
    assert {
        "ix_grade_revisions_tenant_answer",
        "ix_audit_events_tenant_created_at",
        "ix_audit_events_tenant_target",
    } <= indexes
    assert {"grade_revisions_reject_change", "audit_events_reject_change"} <= triggers
    assert "reject_append_only_change" in functions


def test_append_only_and_checks_enforced_at_head(db):
    engine, config = db
    migrate(engine, config, BASE)
    ids = seed_0010(engine)
    migrate(engine, config, HEAD)
    with engine.begin() as conn:
        conn.execute(
            text(
                "INSERT INTO grade_revisions (id,tenant_id,answer_id,points,source,status) "
                "VALUES (gen_random_uuid(),:t,:a,2.00,'objective','confirmed')"
            ),
            {"t": ids["tenant"], "a": ids["answer"]},
        )
        conn.execute(
            text(
                "INSERT INTO audit_events (id,tenant_id,action,target_type,result,"
                "correlation_id,metadata) VALUES (gen_random_uuid(),:t,'attempt.grade',"
                "'attempt','success',gen_random_uuid(),'{}'::jsonb)"
            ),
            {"t": ids["tenant"]},
        )
        rev = conn.execute(text("SELECT id FROM grade_revisions")).scalar_one()
    for sql in (
        f"UPDATE grade_revisions SET points=0 WHERE id='{rev}'",
        f"DELETE FROM grade_revisions WHERE id='{rev}'",
        "UPDATE audit_events SET result='x'",
        "DELETE FROM audit_events",
    ):
        with engine.begin() as conn:
            with pytest.raises(DBAPIError):
                conn.exec_driver_sql(sql)
    bad = (
        "INSERT INTO grade_revisions (id,tenant_id,answer_id,points,source,status) "
        "VALUES (gen_random_uuid(),:t,:a,-1,'objective','confirmed')",
        "INSERT INTO grade_revisions (id,tenant_id,answer_id,points,source,status) "
        "VALUES (gen_random_uuid(),:t,:a,1.00,'manual','confirmed')",
        "INSERT INTO grade_revisions (id,tenant_id,answer_id,points,source,status) "
        "VALUES (gen_random_uuid(),:t,:a,NULL,'objective','pending')",
        "UPDATE attempts SET score=11 WHERE id=:a",
        "UPDATE attempts SET max_points=-1 WHERE id=:a",
        "UPDATE attempts SET earned_points=5.00, max_points=2.00 WHERE id=:a",
        "UPDATE attempts SET score=3.9, earned_points=1.00, max_points=2.00 WHERE id=:a",
    )
    for sql in bad:
        with engine.begin() as conn:
            with pytest.raises(DBAPIError):
                conn.exec_driver_sql(
                    sql,
                    {
                        "t": ids["tenant"],
                        "a": ids["answer"] if "answer_id" in sql else ids["attempt"],
                    },
                )
    # correct formula value is accepted
    with engine.begin() as conn:
        conn.execute(
            text(
                "UPDATE attempts SET earned_points=1.00, max_points=2.00, "
                "score=5.0 WHERE id=:a"
            ),
            {"a": ids["attempt"]},
        )


def test_downgrade_preserves_0010_and_reupgrade_works(db):
    engine, config = db
    migrate(engine, config, BASE)
    ids = seed_0010(engine)
    migrate(engine, config, HEAD)
    with engine.begin() as conn:
        conn.execute(
            text(
                "INSERT INTO grade_revisions (id,tenant_id,answer_id,points,source,status) "
                "VALUES (gen_random_uuid(),:t,:a,2.00,'objective','confirmed')"
            ),
            {"t": ids["tenant"], "a": ids["answer"]},
        )
        conn.execute(
            text(
                "UPDATE attempts SET earned_points=2.00,max_points=2.00,"
                "score=10.0,graded_at=now(),status='graded' WHERE id=:a"
            ),
            {"a": ids["attempt"]},
        )
    before = snapshot_0010(engine, ids)
    downgrade(engine, config, BASE)
    assert snapshot_0010(engine, ids) == before
    with engine.connect() as conn:
        tables = set(
            conn.execute(
                text(
                    "SELECT table_name FROM information_schema.tables "
                    "WHERE table_schema = current_schema()"
                )
            ).scalars()
        )
        cols = set(
            conn.execute(
                text(
                    "SELECT column_name FROM information_schema.columns "
                    "WHERE table_schema = current_schema() AND table_name='attempts'"
                )
            ).scalars()
        )
        constraints = set(
            conn.execute(
                text(
                    "SELECT conname FROM pg_constraint WHERE conrelid IN "
                    "(SELECT oid FROM pg_class WHERE relnamespace = current_schema()::regnamespace)"
                )
            ).scalars()
        )
        triggers = set(
            conn.execute(
                text(
                    "SELECT tgname FROM pg_trigger WHERE NOT tgisinternal AND tgrelid IN "
                    "(SELECT oid FROM pg_class WHERE relnamespace = "
                    "current_schema()::regnamespace)"
                )
            ).scalars()
        )
    assert not {"grade_revisions", "audit_events"} & tables
    assert not {"earned_points", "max_points", "score", "graded_at"} & cols
    assert "uq_answers_tenant_id" not in constraints
    assert (
        not {"grade_revisions_reject_change", "audit_events_reject_change"} & triggers
    )
    with engine.connect() as conn:
        funcs = set(
            conn.execute(
                text(
                    "SELECT proname FROM pg_proc WHERE pronamespace = "
                    "current_schema()::regnamespace"
                )
            ).scalars()
        )
    assert "reject_append_only_change" not in funcs
    migrate(engine, config, HEAD)
    assert snapshot_0010(engine, ids) == before
    with engine.connect() as conn:
        assert (
            conn.execute(text("SELECT count(*) FROM grade_revisions")).scalar_one() == 0
        )
        row = conn.execute(
            text("SELECT earned_points, score FROM attempts WHERE id=:a"),
            {"a": ids["attempt"]},
        ).one()
    assert tuple(row) == (None, None)
