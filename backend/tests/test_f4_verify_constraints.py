"""Structural probe: every 0013 check constraint exists and rejects its case."""

from pathlib import Path
from uuid import uuid4

import pytest
from alembic import command
from alembic.config import Config
from sqlalchemy import create_engine, text
from sqlalchemy.exc import IntegrityError

from f4_verify_support import database_url

EXPECTED = {
    "ai_jobs": {
        "ck_ai_jobs_kind",
        "ck_ai_jobs_status",
        "ck_ai_jobs_attempts",
        "ck_ai_jobs_latency",
        "ck_ai_jobs_tokens",
        "ck_ai_jobs_cost",
        "ck_ai_jobs_request",
        "ck_ai_jobs_result",
        "ck_ai_jobs_error_code",
        "fk_ai_jobs_tenant",
        "fk_ai_jobs_actor",
        "uq_ai_jobs_tenant_id",
    },
    "ai_candidates": {
        "ck_ai_candidates_position",
        "ck_ai_candidates_status",
        "ck_ai_candidates_payload",
        "ck_ai_candidates_rationale",
        "ck_ai_candidates_accepted_question",
        "ck_ai_candidates_accepted_version",
        "ck_ai_candidates_decided_by",
        "ck_ai_candidates_decided_at",
        "fk_ai_candidates_tenant",
        "fk_ai_candidates_job_in_tenant",
        "fk_ai_candidates_question_in_tenant",
        "fk_ai_candidates_version_in_tenant",
        "fk_ai_candidates_decided_by",
        "uq_ai_candidates_tenant_job_position",
    },
    "library_items": {
        "ck_library_items_type",
        "ck_library_items_bloom",
        "ck_library_items_points",
        "ck_library_items_difficulty",
        "ck_library_items_body",
        "ck_library_items_answer_key",
        "ck_library_items_tags",
        "ck_library_items_license",
        "ck_library_items_alt_text",
        "ck_library_items_source",
        "ck_library_items_status",
        "ck_library_items_review_note",
        "ck_library_items_reviewed_by",
        "ck_library_items_reviewed_at",
        "fk_library_items_tenant",
        "fk_library_items_subject_in_tenant",
        "fk_library_items_created_by",
        "fk_library_items_reviewed_by",
    },
    "ai_quota_usage": {
        "pk_ai_quota_usage",
        "fk_ai_quota_usage_tenant",
        "ck_ai_quota_usage_jobs",
    },
}


@pytest.fixture
def seeded():
    url = database_url()
    schema = f"f4con_{uuid4().hex}"
    admin = create_engine(url, hide_parameters=True)
    engine = create_engine(
        url, hide_parameters=True, connect_args={"options": f"-csearch_path={schema}"}
    )
    with admin.begin() as conn:
        conn.exec_driver_sql(f"CREATE SCHEMA {schema}")
    config = Config(str(Path(__file__).resolve().parents[1] / "alembic.ini"))
    ids = {n: uuid4() for n in ("tenant", "user", "subject", "job")}
    with engine.begin() as conn:
        config.attributes["connection"] = conn
        command.upgrade(config, "head")
        conn.execute(
            text("INSERT INTO tenants (id, slug, name) VALUES (:tenant, 'k', 'K')"), ids
        )
        conn.execute(
            text(
                "INSERT INTO users (id, email_normalized, password_hash) VALUES (:user, 'k@example.test', 'x')"
            ),
            ids,
        )
        conn.execute(
            text(
                "INSERT INTO subjects (id, tenant_id, code, name) VALUES (:subject, :tenant, 'M', 'M')"
            ),
            ids,
        )
        conn.execute(
            text(
                "INSERT INTO ai_jobs (id, tenant_id, kind, actor_user_id, request, correlation_id) VALUES (:job, :tenant, 'generate_items', :user, '{}'::jsonb, gen_random_uuid())"
            ),
            ids,
        )
    try:
        yield engine, ids
    finally:
        engine.dispose()
        with admin.begin() as conn:
            conn.exec_driver_sql(f"DROP SCHEMA {schema} CASCADE")
        admin.dispose()


def test_all_named_constraints_exist(seeded) -> None:
    engine, _ = seeded
    with engine.connect() as conn:
        for table, expected in EXPECTED.items():
            found = {
                row[0]
                for row in conn.execute(
                    text(
                        "SELECT conname FROM pg_constraint WHERE conrelid = CAST(:t AS regclass)"
                    ),
                    {"t": table},
                )
            }
            missing = expected - found
            assert not missing, (table, missing)


def test_every_check_rejects_bad_values(seeded) -> None:
    engine, ids = seeded
    cases = [
        "UPDATE ai_jobs SET kind = 'bogus'",
        "UPDATE ai_jobs SET status = 'bogus'",
        "UPDATE ai_jobs SET attempts = 0",
        "UPDATE ai_jobs SET latency_ms = -1",
        "UPDATE ai_jobs SET tokens = -1",
        "UPDATE ai_jobs SET cost_micros = -1",
        "UPDATE ai_jobs SET request = '[]'::jsonb",
        "UPDATE ai_jobs SET result = '[]'::jsonb",
        "UPDATE ai_jobs SET error_code = '   '",
        "INSERT INTO ai_candidates (id, tenant_id, job_id, position, payload) VALUES (gen_random_uuid(), :tenant, :job, -1, '{}'::jsonb)",
        "INSERT INTO ai_candidates (id, tenant_id, job_id, position, status, payload) VALUES (gen_random_uuid(), :tenant, :job, 0, 'bogus', '{}'::jsonb)",
        "INSERT INTO ai_candidates (id, tenant_id, job_id, position, payload) VALUES (gen_random_uuid(), :tenant, :job, 0, '[]'::jsonb)",
    ]
    for statement in cases:
        with pytest.raises(IntegrityError):
            with engine.begin() as conn:
                conn.execute(text(statement), ids)

    with engine.begin() as conn:
        conn.execute(
            text(
                "INSERT INTO ai_candidates (id, tenant_id, job_id, position, payload) VALUES (gen_random_uuid(), :tenant, :job, 0, '{}'::jsonb)"
            ),
            ids,
        )
        conn.execute(
            text(
                "INSERT INTO library_items (id, tenant_id, subject_id, created_by, type, stem, body, answer_key, points, bloom, difficulty, tags, license) "
                "VALUES (gen_random_uuid(), :tenant, :subject, :user, 'single_choice', 's', '{}'::jsonb, '{}'::jsonb, 1.00, 'remember', 1, ARRAY['t'], 'CC')"
            ),
            ids,
        )
    library_cases = [
        "UPDATE ai_candidates SET rationale = '   '",
        "UPDATE ai_candidates SET status = 'accepted'",
        "UPDATE library_items SET bloom = 'bogus'",
        "UPDATE library_items SET points = 0",
        "UPDATE library_items SET body = '[]'::jsonb",
        "UPDATE library_items SET answer_key = '[]'::jsonb",
        "UPDATE library_items SET tags = ARRAY['1','2','3','4','5','6','7','8','9','10','11']",
        "UPDATE library_items SET license = '   '",
        "UPDATE library_items SET alt_text = '   '",
        "UPDATE library_items SET source = '   '",
        "UPDATE library_items SET status = 'bogus'",
        "UPDATE library_items SET review_note = '   '",
        "UPDATE library_items SET status = 'approved'",
        "UPDATE library_items SET status = 'approved', reviewed_by = :user",
        "UPDATE library_items SET status = 'approved', reviewed_at = now()",
    ]
    for statement in library_cases:
        try:
            with engine.begin() as conn:
                conn.execute(text(statement), ids)
        except IntegrityError:
            continue
        raise AssertionError(f"constraint did not reject: {statement}")
