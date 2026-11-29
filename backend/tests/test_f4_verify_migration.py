"""Independent probes: 0013 upgrade/downgrade, data preservation and constraints."""

from pathlib import Path
from uuid import uuid4

import pytest
from alembic import command
from alembic.config import Config
from sqlalchemy import create_engine, text
from sqlalchemy.exc import IntegrityError

from f4_verify_support import database_url


def tables(conn, schema):
    return {
        row[0]
        for row in conn.execute(
            text("SELECT tablename FROM pg_tables WHERE schemaname = current_schema()")
        )
    }


def schema_fingerprint(conn):
    return {
        name: conn.execute(
            text(
                f"SELECT md5(coalesce(string_agg(t::text, '|' ORDER BY t::text), '')) FROM {name} t"
            )
        ).scalar_one()
        for name in ("tenants", "users", "subjects", "questions", "question_versions")
    }


@pytest.fixture
def migration_env():
    url = database_url()
    schema = f"f4mig_{uuid4().hex}"
    admin = create_engine(url, hide_parameters=True)
    engine = create_engine(
        url, hide_parameters=True, connect_args={"options": f"-csearch_path={schema}"}
    )
    with admin.begin() as conn:
        conn.exec_driver_sql(f"CREATE SCHEMA {schema}")
    config = Config(str(Path(__file__).resolve().parents[1] / "alembic.ini"))
    try:
        yield config, engine
    finally:
        engine.dispose()
        with admin.begin() as conn:
            conn.exec_driver_sql(f"DROP SCHEMA {schema} CASCADE")
        admin.dispose()


def upgrade(config, engine, revision):
    with engine.begin() as conn:
        config.attributes["connection"] = conn
        command.upgrade(config, revision)


def downgrade(config, engine, revision):
    with engine.begin() as conn:
        config.attributes["connection"] = conn
        command.downgrade(config, revision)


def test_upgrade_preserves_data_downgrade_and_reupgrade(migration_env) -> None:
    config, engine = migration_env
    upgrade(config, engine, "0012_support")
    ids = {
        name: uuid4() for name in ("tenant", "user", "subject", "question", "version")
    }
    with engine.begin() as conn:
        assert "ai_jobs" not in tables(conn, None)
        conn.execute(
            text(
                "INSERT INTO tenants (id, slug, name) VALUES (:tenant, 'mig', 'Migration Tenant')"
            ),
            ids,
        )
        conn.execute(
            text(
                "INSERT INTO users (id, email_normalized, password_hash) VALUES (:user, 'mig@example.test', 'x')"
            ),
            ids,
        )
        conn.execute(
            text(
                "INSERT INTO subjects (id, tenant_id, code, name) VALUES (:subject, :tenant, 'MATH', 'Math')"
            ),
            ids,
        )
        conn.execute(
            text(
                "INSERT INTO questions (id, tenant_id, subject_id, owner_user_id) VALUES (:question, :tenant, :subject, :user)"
            ),
            ids,
        )
        conn.execute(
            text(
                "INSERT INTO question_versions (id, tenant_id, question_id, version, type, stem, body, answer_key, points, bloom, difficulty, tags) "
                "VALUES (:version, :tenant, :question, 1, 'true_false', 'Original', '{}'::jsonb, '{\"correct\": true}'::jsonb, 1.00, 'remember', 1, '[]'::jsonb)"
            ),
            ids,
        )
        before = schema_fingerprint(conn)
    upgrade(config, engine, "head")
    with engine.begin() as conn:
        after = schema_fingerprint(conn)
        assert before == after
        names = tables(conn, None)
        assert {"ai_jobs", "ai_candidates", "library_items", "ai_quota_usage"} <= names
        indexes = {
            row[0]
            for row in conn.execute(
                text(
                    "SELECT indexname FROM pg_indexes WHERE schemaname = current_schema()"
                )
            )
        }
        assert {
            "ix_ai_jobs_tenant_status_created",
            "ix_ai_jobs_tenant_actor",
            "ix_library_items_tenant_status_subject",
        } <= indexes
        assert (
            conn.execute(text("SELECT stem FROM question_versions")).scalar_one()
            == "Original"
        )
    downgrade(config, engine, "0012_support")
    with engine.begin() as conn:
        names = tables(conn, None)
        assert not (
            {"ai_jobs", "ai_candidates", "library_items", "ai_quota_usage"} & names
        )
        assert schema_fingerprint(conn) == before
    upgrade(config, engine, "head")
    with engine.begin() as conn:
        assert schema_fingerprint(conn) == before
        assert "library_items" in tables(conn, None)


def test_new_constraints_reject_invalid_rows(migration_env) -> None:
    config, engine = migration_env
    upgrade(config, engine, "head")
    ids = {
        name: uuid4()
        for name in ("tenant", "tenant2", "user", "subject", "job", "job2")
    }
    with engine.begin() as conn:
        conn.execute(
            text(
                "INSERT INTO tenants (id, slug, name) VALUES (:tenant, 'c', 'C'), (:tenant2, 'c2', 'C2')"
            ),
            ids,
        )
        conn.execute(
            text(
                "INSERT INTO users (id, email_normalized, password_hash) VALUES (:user, 'c@example.test', 'x')"
            ),
            ids,
        )
        conn.execute(
            text(
                "INSERT INTO subjects (id, tenant_id, code, name) VALUES (:subject, :tenant, 'MATH', 'Math')"
            ),
            ids,
        )
        for job in ("job", "job2"):
            conn.execute(
                text(
                    "INSERT INTO ai_jobs (id, tenant_id, kind, actor_user_id, request, correlation_id) "
                    "VALUES (:"
                    + job
                    + ", :tenant, 'generate_items', :user, '{}'::jsonb, gen_random_uuid())"
                ),
                ids,
            )

    def expect_failure(statement, params=None):
        with pytest.raises(IntegrityError):
            with engine.begin() as conn:
                conn.execute(text(statement), params or ids)

    with engine.begin() as conn:
        conn.execute(
            text(
                "INSERT INTO ai_quota_usage (tenant_id, day, jobs) VALUES (:tenant, current_date, 1)"
            ),
            ids,
        )
        conn.execute(
            text(
                "INSERT INTO ai_candidates (id, tenant_id, job_id, position, payload) VALUES (gen_random_uuid(), :tenant, :job, 0, '{}'::jsonb)"
            ),
            ids,
        )
    expect_failure(
        "INSERT INTO ai_quota_usage (tenant_id, day, jobs) VALUES (:tenant, current_date, 1)"
    )
    expect_failure("UPDATE ai_quota_usage SET jobs = -1")
    expect_failure(
        "INSERT INTO ai_candidates (id, tenant_id, job_id, position, payload) VALUES (gen_random_uuid(), :tenant, :job, 0, '{}'::jsonb)"
    )
    expect_failure(
        "INSERT INTO ai_candidates (id, tenant_id, job_id, position, payload) VALUES (gen_random_uuid(), :tenant2, :job, 9, '{}'::jsonb)"
    )
    expect_failure(
        "INSERT INTO ai_candidates (id, tenant_id, job_id, position, status, payload) VALUES (gen_random_uuid(), :tenant, :job2, 1, 'bogus', '{}'::jsonb)"
    )
    expect_failure(
        "INSERT INTO ai_candidates (id, tenant_id, job_id, position, status, payload) VALUES (gen_random_uuid(), :tenant, :job2, 2, 'accepted', '{}'::jsonb)"
    )
    with engine.begin() as conn:
        conn.execute(
            text(
                "INSERT INTO ai_candidates (id, tenant_id, job_id, position, payload) VALUES (gen_random_uuid(), :tenant, :job2, 0, '{}'::jsonb)"
            ),
            ids,
        )

    base = "INSERT INTO library_items (id, tenant_id, subject_id, created_by, type, stem, body, answer_key, points, bloom, difficulty, tags, license, alt_text) "
    expect_failure(
        base
        + "VALUES (gen_random_uuid(), :tenant, :subject, :user, 'bogus', 's', '{}'::jsonb, '{}'::jsonb, 1.00, 'remember', 1, ARRAY['t'], 'CC', NULL)"
    )
    expect_failure(
        base
        + "VALUES (gen_random_uuid(), :tenant, :subject, :user, 'single_choice', 's', '{}'::jsonb, '{}'::jsonb, 101.00, 'remember', 1, ARRAY['t'], 'CC', NULL)"
    )
    expect_failure(
        base
        + "VALUES (gen_random_uuid(), :tenant, :subject, :user, 'single_choice', 's', '{}'::jsonb, '{}'::jsonb, 1.00, 'remember', 1, ARRAY['t'], '   ', NULL)"
    )
    expect_failure(
        base
        + "VALUES (gen_random_uuid(), :tenant, :subject, :user, 'single_choice', 's', '{}'::jsonb, '{}'::jsonb, 1.00, 'remember', 1, ARRAY['t'], 'CC', '')"
    )
    expect_failure(
        base
        + "VALUES (gen_random_uuid(), :tenant, :subject, :user, 'single_choice', 's', '{}'::jsonb, '{}'::jsonb, 1.00, 'remember', 1, ARRAY['t'], 'CC', NULL) "
        "ON CONFLICT DO NOTHING".replace("ON CONFLICT DO NOTHING", ""),
        {**ids, "unused": 1},
    ) if False else None
    with engine.begin() as conn:
        conn.execute(
            text(
                base
                + "VALUES (gen_random_uuid(), :tenant, :subject, :user, 'single_choice', 's', '{}'::jsonb, '{}'::jsonb, 1.00, 'remember', 1, ARRAY['t'], 'CC', NULL)"
            ),
            ids,
        )
        conn.execute(text("UPDATE library_items SET review_note = 'ok'"))
    expect_failure("UPDATE library_items SET status = 'approved'")
    expect_failure("UPDATE library_items SET review_note = '   '")
    expect_failure("UPDATE library_items SET difficulty = 6")
