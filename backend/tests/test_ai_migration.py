from hashlib import sha256
from os import environ
from pathlib import Path
from uuid import uuid4

import pytest
from alembic import command
from alembic.config import Config
from sqlalchemy import create_engine, inspect, text
from sqlalchemy.exc import IntegrityError

_BASE = "0012_support"
_REVISION = "0013_ai_library"

_PRESERVED_TABLES = (
    "tenants",
    "users",
    "memberships",
    "staff_sessions",
    "staff_login_limits",
    "subjects",
    "groups",
    "students",
    "enrollments",
    "curriculum_versions",
    "curriculum_units",
    "curriculum_objectives",
    "curriculum_indicators",
    "invitations",
    "questions",
    "question_versions",
    "assessments",
    "exam_versions",
    "version_items",
    "assignments",
    "enrollment_pins",
    "access_sessions",
    "attempts",
    "attempt_items",
    "answers",
    "idempotency_records",
    "grade_revisions",
    "audit_events",
    "attempt_events",
    "incidents",
    "attempt_messages",
    "attempt_commands",
    "assignment_sequences",
)

_NEW_TABLES = ("ai_jobs", "ai_candidates", "library_items", "ai_quota_usage")


def test_ai_and_library_tables_are_scoped_constrained_and_reversible() -> None:
    url = environ.get("TEST_DATABASE_URL")
    if not url:
        pytest.skip("Set TEST_DATABASE_URL to a disposable PostgreSQL database")

    engine = create_engine(url, hide_parameters=True)
    schema = f"ai_library_test_{uuid4().hex}"
    config = Config(str(Path(__file__).resolve().parents[1] / "alembic.ini"))
    ids = {
        name: uuid4()
        for name in (
            "north",
            "south",
            "owner",
            "reviewer",
            "south_owner",
            "math_north",
            "math_south",
            "job",
            "south_job",
            "question",
            "version",
            "candidate",
            "library",
        )
    }

    insert_job = text("""
        INSERT INTO ai_jobs
            (id, tenant_id, kind, status, actor_user_id, request, correlation_id)
        VALUES
            (:id, :tenant, :kind, :status, :actor, CAST(:request AS jsonb),
             :correlation)
    """)
    job = {
        "id": ids["job"],
        "tenant": ids["north"],
        "kind": "generate_items",
        "status": "succeeded",
        "actor": ids["owner"],
        "request": '{"topic": "Fracciones"}',
        "correlation": uuid4(),
    }
    insert_candidate = text("""
        INSERT INTO ai_candidates
            (id, tenant_id, job_id, position, payload, status, question_id,
             question_version_id, decided_by, decided_at, rationale)
        VALUES
            (:id, :tenant, :job, :position, CAST(:payload AS jsonb), :status,
             :question, :version, :decided_by, :decided_at, :rationale)
    """)
    candidate = {
        "id": ids["candidate"],
        "tenant": ids["north"],
        "job": ids["job"],
        "position": 0,
        "payload": '{"type": "true_false", "stem": "Sintético"}',
        "status": "proposed",
        "question": None,
        "version": None,
        "decided_by": None,
        "decided_at": None,
        "rationale": None,
    }
    insert_library = text("""
        INSERT INTO library_items
            (id, tenant_id, subject_id, created_by, type, stem, body, answer_key,
             points, bloom, difficulty, tags, license, alt_text, source, status,
             reviewed_by, reviewed_at, review_note)
        VALUES
            (:id, :tenant, :subject, :creator, :type, :stem, CAST(:body AS jsonb),
             CAST(:answer_key AS jsonb), :points, :bloom, :difficulty,
             CAST(:tags AS text[]), :license, :alt_text, :source, :status,
             :reviewed_by, :reviewed_at, :review_note)
    """)
    library = {
        "id": ids["library"],
        "tenant": ids["north"],
        "subject": ids["math_north"],
        "creator": ids["owner"],
        "type": "single_choice",
        "stem": "¿Cuál es la respuesta?",
        "body": (
            '{"options": [{"id": "a", "text": "Uno"}, {"id": "b", "text": "Dos"}]}'
        ),
        "answer_key": '{"correct": "a"}',
        "points": "2.50",
        "bloom": "apply",
        "difficulty": 3,
        "tags": ["algebra"],
        "license": "CC-BY-4.0",
        "alt_text": None,
        "source": "Sintético",
        "status": "draft",
        "reviewed_by": None,
        "reviewed_at": None,
        "review_note": None,
    }

    try:
        with engine.connect() as conn:
            with conn.begin():
                conn.exec_driver_sql(f"CREATE SCHEMA {schema}")
                conn.exec_driver_sql(f"SET search_path TO {schema}")
            try:
                config.attributes["connection"] = conn
                command.upgrade(config, _BASE)

                def base_digest() -> str:
                    rows = [
                        conn.exec_driver_sql(
                            f"SELECT to_jsonb(t)::text FROM {table} AS t ORDER BY 1"
                        )
                        .scalars()
                        .all()
                        for table in _PRESERVED_TABLES
                    ]
                    return sha256(repr(rows).encode()).hexdigest()

                conn.execute(
                    text(
                        "INSERT INTO tenants (id, slug, name) VALUES "
                        "(:north, 'north', 'Synthetic North'), "
                        "(:south, 'south', 'Synthetic South')"
                    ),
                    ids,
                )
                conn.execute(
                    text(
                        "INSERT INTO users (id, email_normalized) VALUES "
                        "(:owner, 'owner@example.test'), "
                        "(:reviewer, 'reviewer@example.test'), "
                        "(:south_owner, 'south@example.test')"
                    ),
                    ids,
                )
                conn.execute(
                    text(
                        "INSERT INTO subjects (id, tenant_id, code, name) VALUES "
                        "(:math_north, :north, 'MATH', 'Mathematics'), "
                        "(:math_south, :south, 'MATH', 'Mathematics')"
                    ),
                    ids,
                )
                conn.execute(
                    text(
                        "INSERT INTO questions (id, tenant_id, subject_id, "
                        "owner_user_id) VALUES (:question, :north, :math_north, "
                        ":owner)"
                    ),
                    ids,
                )
                conn.execute(
                    text(
                        "INSERT INTO question_versions (id, tenant_id, "
                        "question_id, version, type, stem, body, answer_key, "
                        "points, bloom, difficulty, tags) VALUES "
                        "(:version, :north, :question, 1, 'true_false', 'x', "
                        "'{}', '{}', 1, 'remember', 1, '[]')"
                    ),
                    ids,
                )
                conn.commit()
                preserved = base_digest()

                command.upgrade(config, _REVISION)
                tables = set(inspect(conn).get_table_names())
                assert set(_NEW_TABLES) <= tables
                assert base_digest() == preserved
                for table in _NEW_TABLES:
                    assert (
                        conn.exec_driver_sql(
                            f"SELECT count(*) FROM {table}"
                        ).scalar_one()
                        == 0
                    )

                indexes = {
                    row[0]
                    for row in conn.execute(
                        text(
                            "SELECT indexname FROM pg_indexes "
                            "WHERE schemaname = :schema"
                        ),
                        {"schema": schema},
                    )
                }
                assert {
                    "ix_ai_jobs_tenant_status_created",
                    "ix_ai_jobs_tenant_actor",
                    "ix_library_items_tenant_status_subject",
                } <= indexes

                def reject(sql, args, state, constraint) -> None:
                    with pytest.raises(IntegrityError) as failure, conn.begin_nested():
                        conn.execute(sql, args)
                    assert failure.value.orig.sqlstate == state
                    assert failure.value.orig.diag.constraint_name == constraint

                conn.execute(insert_job, job)
                reject(
                    insert_job,
                    job | {"id": uuid4(), "kind": "summarize"},
                    "23514",
                    "ck_ai_jobs_kind",
                )
                reject(
                    insert_job,
                    job | {"id": uuid4(), "status": "done"},
                    "23514",
                    "ck_ai_jobs_status",
                )
                reject(
                    insert_job,
                    job | {"id": uuid4(), "actor": uuid4()},
                    "23503",
                    "fk_ai_jobs_actor",
                )
                reject(
                    text("UPDATE ai_jobs SET attempts = 0 WHERE id = :id"),
                    {"id": ids["job"]},
                    "23514",
                    "ck_ai_jobs_attempts",
                )
                reject(
                    text("UPDATE ai_jobs SET request = '[1]' WHERE id = :id"),
                    {"id": ids["job"]},
                    "23514",
                    "ck_ai_jobs_request",
                )

                conn.execute(insert_candidate, candidate)
                reject(
                    insert_candidate,
                    candidate | {"id": uuid4()},
                    "23505",
                    "uq_ai_candidates_tenant_job_position",
                )
                reject(
                    insert_candidate,
                    candidate
                    | {
                        "id": uuid4(),
                        "position": 1,
                        "status": "decided",
                        "decided_by": ids["owner"],
                        "decided_at": "2026-11-29T00:00:00+00:00",
                    },
                    "23514",
                    "ck_ai_candidates_status",
                )
                reject(
                    insert_candidate,
                    candidate
                    | {
                        "id": uuid4(),
                        "position": 1,
                        "status": "accepted",
                        "question": ids["question"],
                        "decided_by": ids["owner"],
                        "decided_at": "2026-11-29T00:00:00+00:00",
                    },
                    "23514",
                    "ck_ai_candidates_accepted_version",
                )
                reject(
                    insert_candidate,
                    candidate
                    | {
                        "id": uuid4(),
                        "position": 1,
                        "status": "accepted",
                        "version": ids["version"],
                        "decided_by": ids["owner"],
                        "decided_at": "2026-11-29T00:00:00+00:00",
                    },
                    "23514",
                    "ck_ai_candidates_accepted_question",
                )
                reject(
                    insert_candidate,
                    candidate
                    | {
                        "id": uuid4(),
                        "position": 1,
                        "status": "proposed",
                        "decided_by": ids["owner"],
                    },
                    "23514",
                    "ck_ai_candidates_decided_by",
                )
                conn.execute(
                    insert_job,
                    job
                    | {
                        "id": ids["south_job"],
                        "tenant": ids["south"],
                        "actor": ids["south_owner"],
                    },
                )
                reject(
                    insert_candidate,
                    candidate | {"id": uuid4(), "position": 1, "job": ids["south_job"]},
                    "23503",
                    "fk_ai_candidates_job_in_tenant",
                )
                reject(
                    insert_candidate,
                    candidate
                    | {
                        "id": uuid4(),
                        "position": 1,
                        "status": "accepted",
                        "question": uuid4(),
                        "version": ids["version"],
                        "decided_by": ids["owner"],
                        "decided_at": "2026-11-29T00:00:00+00:00",
                    },
                    "23503",
                    "fk_ai_candidates_question_in_tenant",
                )
                conn.execute(
                    text(
                        "UPDATE ai_candidates SET status = 'accepted', "
                        "question_id = :question, question_version_id = :version, "
                        "decided_by = :actor, decided_at = now() "
                        "WHERE id = :candidate"
                    ),
                    {
                        "question": ids["question"],
                        "version": ids["version"],
                        "actor": ids["owner"],
                        "candidate": ids["candidate"],
                    },
                )

                conn.execute(insert_library, library)
                reject(
                    insert_library,
                    library | {"id": uuid4(), "points": "0"},
                    "23514",
                    "ck_library_items_points",
                )
                reject(
                    insert_library,
                    library | {"id": uuid4(), "status": "published"},
                    "23514",
                    "ck_library_items_status",
                )
                reject(
                    insert_library,
                    library | {"id": uuid4(), "license": "  "},
                    "23514",
                    "ck_library_items_license",
                )
                reject(
                    insert_library,
                    library | {"id": uuid4(), "subject": ids["math_south"]},
                    "23503",
                    "fk_library_items_subject_in_tenant",
                )
                reject(
                    insert_library,
                    library
                    | {
                        "id": uuid4(),
                        "status": "approved",
                        "reviewed_at": "2026-11-29T00:00:00+00:00",
                    },
                    "23514",
                    "ck_library_items_reviewed_by",
                )
                conn.execute(
                    insert_library,
                    library
                    | {
                        "id": uuid4(),
                        "status": "approved",
                        "reviewed_by": ids["reviewer"],
                        "reviewed_at": "2026-11-29T00:00:00+00:00",
                    },
                )

                conn.execute(
                    text(
                        "INSERT INTO ai_quota_usage (tenant_id, day, jobs) "
                        "VALUES (:tenant, DATE '2026-11-29', 1)"
                    ),
                    {"tenant": ids["north"]},
                )
                reject(
                    text(
                        "INSERT INTO ai_quota_usage (tenant_id, day, jobs) "
                        "VALUES (:tenant, DATE '2026-11-29', 2)"
                    ),
                    {"tenant": ids["north"]},
                    "23505",
                    "pk_ai_quota_usage",
                )
                reject(
                    text(
                        "INSERT INTO ai_quota_usage (tenant_id, day, jobs) "
                        "VALUES (:tenant, DATE '2026-11-30', -1)"
                    ),
                    {"tenant": ids["north"]},
                    "23514",
                    "ck_ai_quota_usage_jobs",
                )
                conn.commit()

                command.downgrade(config, _BASE)
                tables = set(inspect(conn).get_table_names())
                assert set(_NEW_TABLES).isdisjoint(tables)
                assert base_digest() == preserved

                command.upgrade(config, _REVISION)
                for table in _NEW_TABLES:
                    assert (
                        conn.exec_driver_sql(
                            f"SELECT count(*) FROM {table}"
                        ).scalar_one()
                        == 0
                    )
            finally:
                conn.rollback()
                with conn.begin():
                    conn.exec_driver_sql(f"DROP SCHEMA {schema} CASCADE")
    finally:
        engine.dispose()
