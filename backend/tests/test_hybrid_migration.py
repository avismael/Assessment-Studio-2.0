from hashlib import sha256
from os import environ
from pathlib import Path
from uuid import uuid4

import pytest
from alembic import command
from alembic.config import Config
from sqlalchemy import create_engine, inspect, text
from sqlalchemy.exc import IntegrityError

_BASE = "0013_ai_library"
_REVISION = "0014_hybrid"

_PRESERVED_TABLES = (
    "tenants",
    "users",
    "memberships",
    "subjects",
    "groups",
    "students",
    "enrollments",
    "questions",
    "question_versions",
    "assessments",
    "exam_versions",
    "version_items",
    "assignments",
    "attempts",
    "attempt_items",
    "answers",
    "idempotency_records",
    "grade_revisions",
    "audit_events",
    "ai_jobs",
    "ai_candidates",
    "library_items",
    "ai_quota_usage",
)

_HYBRID_TABLES = (
    "print_variants",
    "print_variant_items",
    "paper_sheets",
    "paper_entries",
)


def test_hybrid_schema_is_scoped_constrained_and_reversible() -> None:
    url = environ.get("TEST_DATABASE_URL")
    if not url:
        pytest.skip("Set TEST_DATABASE_URL to a disposable PostgreSQL database")

    engine = create_engine(url, hide_parameters=True)
    schema = f"hybrid_migration_{uuid4().hex}"
    config = Config(str(Path(__file__).resolve().parents[1] / "alembic.ini"))
    ids = {
        name: uuid4()
        for name in (
            "north",
            "south",
            "owner",
            "south_owner",
            "math",
            "math_south",
            "group",
            "group_south",
            "student",
            "student_two",
            "student_south",
            "enrollment",
            "assignment",
            "question",
            "question_two",
            "question_south",
            "question_version",
            "question_version_two",
            "question_version_south",
            "assessment",
            "exam_version",
            "version_item_one",
            "version_item_two",
            "attempt",
            "variant",
            "variant_two",
            "variant_item_one",
            "variant_item_two",
            "sheet",
            "sheet_two",
            "paper_entry",
        )
    }

    try:
        with engine.connect() as conn:
            with conn.begin():
                conn.exec_driver_sql(f"CREATE SCHEMA {schema}")
                conn.exec_driver_sql(f"SET search_path TO {schema}")
            try:
                config.attributes["connection"] = conn
                command.upgrade(config, _BASE)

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
                        "(:south_owner, 'south@example.test')"
                    ),
                    ids,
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
                        "(:group, :north, :math, :owner, 2026, '7', 'A'), "
                        "(:group_south, :south, :math_south, :south_owner, "
                        "2026, '7', 'A')"
                    ),
                    ids,
                )
                conn.execute(
                    text(
                        "INSERT INTO students "
                        "(id, tenant_id, external_id, first_name, last_name) "
                        "VALUES "
                        "(:student, :north, '00123', 'Ana', 'Lopez'), "
                        "(:student_two, :north, '00124', 'Beto', 'Ruiz'), "
                        "(:student_south, :south, '00123', 'Sofia', 'Sur')"
                    ),
                    ids,
                )
                conn.execute(
                    text(
                        "INSERT INTO enrollments (id, tenant_id, group_id, "
                        "student_id) VALUES "
                        "(:enrollment, :north, :group, :student), "
                        "(gen_random_uuid(), :north, :group, :student_two), "
                        "(gen_random_uuid(), :south, :group_south, "
                        ":student_south)"
                    ),
                    ids,
                )
                conn.execute(
                    text(
                        "INSERT INTO questions "
                        "(id, tenant_id, subject_id, owner_user_id) VALUES "
                        "(:question, :north, :math, :owner), "
                        "(:question_two, :north, :math, :owner), "
                        "(:question_south, :south, :math_south, :south_owner)"
                    ),
                    ids,
                )
                for key, question in (
                    ("question_version", "question"),
                    ("question_version_two", "question_two"),
                    ("question_version_south", "question_south"),
                ):
                    conn.execute(
                        text("""
                            INSERT INTO question_versions
                                (id, tenant_id, question_id, version, type, stem,
                                 body, answer_key, points, bloom, difficulty,
                                 tags)
                            VALUES
                                (:id, :tenant, :question, 1, 'single_choice',
                                 'Synthetic', :body, :answer_key, 5, 'apply', 2,
                                 '[]')
                        """),
                        {
                            "id": ids[key],
                            "tenant": ids["north"]
                            if question != "question_south"
                            else ids["south"],
                            "question": ids[question],
                            "body": (
                                '{"options": [{"id": "a", "text": "One"}, '
                                '{"id": "b", "text": "Two"}]}'
                            ),
                            "answer_key": '{"correct": "a"}',
                        },
                    )
                conn.execute(
                    text(
                        "INSERT INTO assessments "
                        "(id, tenant_id, subject_id, owner_user_id, name) "
                        "VALUES (:assessment, :north, :math, :owner, 'Exam')"
                    ),
                    ids,
                )
                conn.execute(
                    text("""
                        INSERT INTO exam_versions
                            (id, tenant_id, assessment_id, version, status,
                             blueprint, feedback_policy, published_at)
                        VALUES
                            (:exam_version, :north, :assessment, 1, 'draft',
                             '{}', '{}', NULL)
                    """),
                    ids,
                )
                conn.execute(
                    text("""
                        INSERT INTO version_items
                            (id, tenant_id, exam_version_id,
                             question_version_id, position, max_points)
                        VALUES
                            (:version_item_one, :north, :exam_version,
                             :question_version, 0, 5),
                            (:version_item_two, :north, :exam_version,
                             :question_version_two, 1, 5)
                    """),
                    ids,
                )
                conn.execute(
                    text("""
                        UPDATE exam_versions
                        SET status = 'published', published_at = now()
                        WHERE id = :exam_version
                    """),
                    ids,
                )
                conn.execute(
                    text("""
                        INSERT INTO assignments
                            (id, tenant_id, group_id, exam_version_id, code,
                             starts_at, ends_at, duration_seconds, max_attempts,
                             policy)
                        VALUES
                            (:assignment, :north, :group, :exam_version,
                             'HYBRID01', now() - interval '1 hour',
                             now() + interval '2 hours', 3600, 2, '{}')
                    """),
                    ids,
                )
                conn.execute(
                    text("""
                        INSERT INTO attempts
                            (id, tenant_id, assignment_id, enrollment_id,
                             student_id, attempt_no, status, started_at,
                             deadline_at, last_seen_at)
                        VALUES
                            (:attempt, :north, :assignment, :enrollment,
                             :student, 1, 'submitted',
                             now() - interval '10 minutes',
                             now() + interval '50 minutes',
                             now() - interval '10 minutes')
                    """),
                    ids,
                )
                conn.commit()

                preserved = {
                    table: sha256(
                        repr(
                            conn.exec_driver_sql(
                                f"SELECT to_jsonb(t)::text FROM {table} AS t ORDER BY 1"
                            )
                            .scalars()
                            .all()
                        ).encode()
                    ).hexdigest()
                    for table in _PRESERVED_TABLES
                }

                command.upgrade(config, _REVISION)
                tables = set(inspect(conn).get_table_names())
                assert tables >= set(_HYBRID_TABLES)

                conn.execute(
                    text("""
                        INSERT INTO print_variants
                            (id, tenant_id, exam_version_id, label, seed,
                             created_by)
                        VALUES
                            (:variant, :north, :exam_version, 'A', 42, :owner),
                            (:variant_two, :north, :exam_version, 'B', 43,
                             :owner)
                    """),
                    ids,
                )
                conn.execute(
                    text("""
                        INSERT INTO print_variant_items
                            (id, tenant_id, variant_id, position,
                             question_version_id, max_points, option_order)
                        VALUES
                            (:variant_item_one, :north, :variant, 0,
                             :question_version, 5,
                             '["b", "a"]'::jsonb),
                            (:variant_item_two, :north, :variant, 1,
                             :question_version_two, 5, NULL)
                    """),
                    ids,
                )
                conn.execute(
                    text("""
                        INSERT INTO paper_sheets
                            (id, tenant_id, assignment_id, variant_id, code,
                             student_id, created_by)
                        VALUES
                            (:sheet, :north, :assignment, :variant,
                             'ABCDEFGH23', :student, :owner),
                            (:sheet_two, :north, :assignment, :variant,
                             'ABCDEFGH24', :student_two, :owner)
                    """),
                    ids,
                )
                conn.execute(
                    text("""
                        INSERT INTO paper_entries
                            (id, tenant_id, sheet_id, attempt_id, entered_by,
                             idempotency_key, request_hash, result)
                        VALUES
                            (:paper_entry, :north, :sheet, :attempt, :owner,
                             'entry-key-0001', :request_hash,
                             '{"status": "graded"}'::jsonb)
                    """),
                    {**ids, "request_hash": "a" * 64},
                )
                conn.commit()
                conn.execute(
                    text("""
                        INSERT INTO paper_entries
                            (id, tenant_id, sheet_id, attempt_id, entered_by,
                             idempotency_key, request_hash, result)
                        VALUES
                            (gen_random_uuid(), :north, :sheet_two, :attempt,
                             :owner, 'entry-key-0001', :request_hash,
                             '{"status": "graded"}'::jsonb)
                    """),
                    {**ids, "request_hash": "a" * 64},
                )
                conn.commit()
                same_key = conn.execute(
                    text("""
                        SELECT count(*) FROM paper_entries
                        WHERE tenant_id = :north
                          AND idempotency_key = 'entry-key-0001'
                    """),
                    ids,
                ).scalar_one()
                assert same_key == 2

                with pytest.raises(IntegrityError):
                    conn.execute(
                        text("""
                            INSERT INTO print_variants
                                (id, tenant_id, exam_version_id, label, seed,
                                 created_by)
                            VALUES
                                (gen_random_uuid(), :north, :exam_version,
                                 'A', 44, :owner)
                        """),
                        ids,
                    )
                conn.rollback()

                with pytest.raises(IntegrityError):
                    conn.execute(
                        text("""
                            INSERT INTO print_variant_items
                                (id, tenant_id, variant_id, position,
                                 question_version_id, max_points)
                            VALUES
                                (gen_random_uuid(), :north, :variant, 0,
                                 :question_version_two, 5)
                        """),
                        ids,
                    )
                conn.rollback()

                with pytest.raises(IntegrityError):
                    conn.execute(
                        text("""
                            INSERT INTO print_variant_items
                                (id, tenant_id, variant_id, position,
                                 question_version_id, max_points, option_order)
                            VALUES
                                (gen_random_uuid(), :north, :variant, 2,
                                 :question_version, 5, '{"a": 1}'::jsonb)
                        """),
                        ids,
                    )
                conn.rollback()

                with pytest.raises(IntegrityError):
                    conn.execute(
                        text("""
                            INSERT INTO paper_sheets
                                (id, tenant_id, assignment_id, variant_id, code,
                                 created_by)
                            VALUES
                                (gen_random_uuid(), :north, :assignment,
                                 :variant, 'ABCDEFGH23', :owner)
                        """),
                        ids,
                    )
                conn.rollback()

                with pytest.raises(IntegrityError):
                    conn.execute(
                        text("""
                            INSERT INTO paper_sheets
                                (id, tenant_id, assignment_id, variant_id, code,
                                 created_by)
                            VALUES
                                (gen_random_uuid(), :north, :assignment,
                                 :variant, 'ABCDEFGHIO', :owner)
                        """),
                        ids,
                    )
                conn.rollback()

                with pytest.raises(IntegrityError):
                    conn.execute(
                        text("""
                            INSERT INTO paper_sheets
                                (id, tenant_id, assignment_id, variant_id, code,
                                 student_id, created_by)
                            VALUES
                                (gen_random_uuid(), :north, :assignment,
                                 :variant, 'ABCDEFGH25', :student, :owner)
                        """),
                        ids,
                    )
                conn.rollback()

                with pytest.raises(IntegrityError):
                    conn.execute(
                        text("""
                            INSERT INTO paper_entries
                                (id, tenant_id, sheet_id, attempt_id,
                                 entered_by, idempotency_key, request_hash,
                                 result)
                            VALUES
                                (gen_random_uuid(), :north, :sheet, :attempt,
                                 :owner, 'entry-key-0001', :request_hash,
                                 '{}'::jsonb)
                        """),
                        {**ids, "request_hash": "b" * 64},
                    )
                conn.rollback()

                with pytest.raises(IntegrityError):
                    conn.execute(
                        text("""
                            INSERT INTO paper_entries
                                (id, tenant_id, sheet_id, attempt_id,
                                 entered_by, idempotency_key, request_hash,
                                 result)
                            VALUES
                                (gen_random_uuid(), :north, :sheet, :attempt,
                                 :owner, 'entry-key-0002', 'short', '{}')
                        """),
                        ids,
                    )
                conn.rollback()

                conn.execute(
                    text(
                        "INSERT INTO print_variant_items "
                        "(id, tenant_id, variant_id, position, "
                        "question_version_id, max_points, option_order) VALUES "
                        "(gen_random_uuid(), :north, :variant_two, 0, "
                        ":question_version, 5, NULL)"
                    ),
                    ids,
                )
                conn.commit()
                cross_tenant = conn.execute(
                    text("""
                        SELECT count(*) FROM print_variant_items
                        WHERE tenant_id = :south
                    """),
                    ids,
                ).scalar_one()
                assert cross_tenant == 0

                command.downgrade(config, _BASE)
                tables = set(inspect(conn).get_table_names())
                assert not (tables & set(_HYBRID_TABLES))
                for table, digest in preserved.items():
                    current = sha256(
                        repr(
                            conn.exec_driver_sql(
                                f"SELECT to_jsonb(t)::text FROM {table} AS t ORDER BY 1"
                            )
                            .scalars()
                            .all()
                        ).encode()
                    ).hexdigest()
                    assert current == digest, table

                command.upgrade(config, _REVISION)
                assert set(inspect(conn).get_table_names()) >= set(_HYBRID_TABLES)
                assert (
                    conn.execute(
                        text("SELECT count(*) FROM print_variants")
                    ).scalar_one()
                    == 0
                )
            finally:
                conn.rollback()
                conn.exec_driver_sql(f"DROP SCHEMA {schema} CASCADE")
                conn.commit()
    finally:
        engine.dispose()


def test_hybrid_revision_chained_to_ai_library() -> None:
    path = Path(__file__).resolve().parents[1] / "migrations" / "versions"
    text_value = (path / "0014_hybrid.py").read_text()
    assert 'revision = "0014_hybrid"' in text_value
    assert 'down_revision = "0013_ai_library"' in text_value
