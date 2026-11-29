from datetime import datetime, timezone
from hashlib import sha256
from os import environ
from pathlib import Path
from uuid import uuid4

import pytest
from alembic import command
from alembic.config import Config
from sqlalchemy import create_engine, inspect, text
from sqlalchemy.exc import IntegrityError

_BASE = "0014_hybrid"
_REVISION = "0015_analytics"

_BASE_TABLES = (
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
    "ai_jobs",
    "ai_candidates",
    "library_items",
    "ai_quota_usage",
    "print_variants",
    "print_variant_items",
    "paper_sheets",
    "paper_entries",
)

_NEW_TABLES = ("grading_policies", "gradebook_entries", "review_drafts")


def test_analytics_tables_constraints_and_reversibility() -> None:
    url = environ.get("TEST_DATABASE_URL")
    if not url:
        pytest.skip("Set TEST_DATABASE_URL to a disposable PostgreSQL database")

    engine = create_engine(url, hide_parameters=True)
    schema = f"analytics_test_{uuid4().hex}"
    config = Config(str(Path(__file__).resolve().parents[1] / "alembic.ini"))
    ids = {
        name: uuid4()
        for name in (
            "north",
            "south",
            "owner",
            "south_owner",
            "math_north",
            "math_south",
            "group_north",
            "group_south",
            "student_north",
            "student_south",
            "question_north",
            "version_north",
            "assessment_north",
            "exam_north",
            "item_north",
            "assignment_north",
            "assignment_south",
            "draft_policy",
            "published_policy",
            "second_draft",
            "entry_confirmed",
            "entry_pending",
            "entry_absent",
            "entry_recovery",
            "review_draft",
        )
    }

    with engine.connect() as conn:
        with conn.begin():
            conn.exec_driver_sql(f"CREATE SCHEMA {schema}")
            conn.exec_driver_sql(f"SET search_path TO {schema}")
        try:
            config.attributes["connection"] = conn
            command.upgrade(config, _BASE)

            def digest(tables: tuple[str, ...]) -> str:
                rows = [
                    conn.exec_driver_sql(
                        f"SELECT to_jsonb(t)::text FROM {table} AS t ORDER BY 1"
                    )
                    .scalars()
                    .all()
                    for table in tables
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
                    "INSERT INTO groups "
                    "(id, tenant_id, subject_id, owner_user_id, school_year, "
                    "grade, section) VALUES "
                    "(:group_north, :north, :math_north, :owner, 2026, '7', 'A'), "
                    "(:group_south, :south, :math_south, :south_owner, 2026, "
                    "'7', 'A')"
                ),
                ids,
            )
            conn.execute(
                text(
                    "INSERT INTO students "
                    "(id, tenant_id, external_id, first_name, last_name) VALUES "
                    "(:student_north, :north, '00123', 'Ana', 'Lopez'), "
                    "(:student_south, :south, '00123', 'Carla', 'Sur')"
                ),
                ids,
            )
            conn.execute(
                text(
                    "INSERT INTO enrollments (id, tenant_id, group_id, student_id) "
                    "VALUES (gen_random_uuid(), :north, :group_north, "
                    ":student_north), (gen_random_uuid(), :south, :group_south, "
                    ":student_south)"
                ),
                ids,
            )
            conn.execute(
                text("""
                    INSERT INTO questions
                        (id, tenant_id, subject_id, owner_user_id)
                    VALUES (:question_north, :north, :math_north, :owner)
                """),
                ids,
            )
            conn.execute(
                text("""
                    INSERT INTO question_versions
                        (id, tenant_id, question_id, version, type, stem, body,
                         answer_key, points, bloom, difficulty, tags)
                    VALUES (:version_north, :north, :question_north, 1,
                            'true_false', 'Synthetic', '{}', '{"correct": true}',
                            5, 'apply', 2, '[]')
                """),
                ids,
            )
            conn.execute(
                text("""
                    INSERT INTO assessments
                        (id, tenant_id, subject_id, owner_user_id, name)
                    VALUES (:assessment_north, :north, :math_north, :owner,
                            'Synthetic')
                """),
                ids,
            )
            conn.execute(
                text("""
                    INSERT INTO exam_versions
                        (id, tenant_id, assessment_id, version, status, blueprint,
                         feedback_policy)
                    VALUES (:exam_north, :north, :assessment_north, 1, 'draft',
                            '{}', '{}')
                """),
                ids,
            )
            conn.execute(
                text("""
                    INSERT INTO version_items
                        (id, tenant_id, exam_version_id, question_version_id,
                         position, max_points)
                    VALUES (:item_north, :north, :exam_north, :version_north, 0, 5)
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
                        (:id, :tenant, :group, :exam, :code,
                         now() - interval '5 minutes',
                         now() + interval '2 hours', 3600, 3,
                         '{"order": "fixed", "feedback": "score"}')
                """),
                {
                    "id": ids["assignment_north"],
                    "tenant": ids["north"],
                    "group": ids["group_north"],
                    "exam": ids["exam_north"],
                    "code": f"CODE{uuid4().hex[:4].upper()}",
                },
            )
            conn.commit()
            preserved = digest(_BASE_TABLES)

            command.upgrade(config, _REVISION)
            tables = set(inspect(conn).get_table_names())
            assert set(_NEW_TABLES) <= tables
            indexes = set(
                conn.execute(
                    text(
                        "SELECT indexname FROM pg_indexes "
                        "WHERE schemaname = current_schema()"
                    )
                )
                .scalars()
                .all()
            )
            assert {
                "uq_grading_policies_published_period",
                "ix_gradebook_entries_tenant_period_student",
                "ix_review_drafts_tenant_assignment",
            } <= indexes

            def reject(sql, args, state, constraint=None) -> None:
                with pytest.raises(IntegrityError) as failure, conn.begin_nested():
                    conn.execute(sql, args)
                assert failure.value.orig.sqlstate == state
                if constraint is not None:
                    assert failure.value.orig.diag.constraint_name == constraint

            insert_policy = text("""
                INSERT INTO grading_policies
                    (id, tenant_id, period_label, version, status, weights,
                     absent_as_zero, recovery_precedence, created_by,
                     published_at)
                VALUES
                    (:id, :tenant, :period, :version, :status,
                     CAST(:weights AS jsonb), :absent, :precedence, :creator,
                     :published_at)
            """)
            draft = {
                "id": ids["draft_policy"],
                "tenant": ids["north"],
                "period": "2026-T1",
                "version": 1,
                "status": "draft",
                "weights": (
                    '[{"category": "exam", "weight": 40}, '
                    '{"category": "tasks", "weight": 60}]'
                ),
                "absent": False,
                "precedence": "original",
                "creator": ids["owner"],
                "published_at": None,
            }
            conn.execute(insert_policy, draft)
            conn.execute(
                insert_policy,
                draft
                | {
                    "id": ids["published_policy"],
                    "version": 2,
                    "status": "published",
                    "published_at": datetime.now(timezone.utc),
                },
            )
            reject(
                insert_policy,
                draft | {"id": uuid4(), "version": 3, "weights": "[]"},
                "23514",
                "ck_grading_policies_weights_min",
            )
            reject(
                insert_policy,
                draft | {"id": uuid4(), "version": 3, "weights": "{}"},
                "23514",
                "ck_grading_policies_weights_type",
            )
            reject(
                insert_policy,
                draft | {"id": uuid4(), "version": 3, "weights": "[1, 2]"},
                "23514",
                "ck_grading_policies_weights_objects",
            )
            reject(
                insert_policy,
                draft | {"id": uuid4(), "version": 3, "status": "archived"},
                "23514",
                "ck_grading_policies_status",
            )
            reject(
                insert_policy,
                draft | {"id": uuid4(), "version": 3, "precedence": "both"},
                "23514",
                "ck_grading_policies_recovery_precedence",
            )
            reject(
                insert_policy,
                draft
                | {
                    "id": uuid4(),
                    "version": 3,
                    "published_at": datetime.now(timezone.utc),
                },
                "23514",
                "ck_grading_policies_published_at",
            )
            reject(
                insert_policy,
                draft | {"id": uuid4(), "version": 0},
                "23514",
                "ck_grading_policies_version",
            )
            reject(
                insert_policy,
                draft | {"id": uuid4(), "version": 1},
                "23505",
                "uq_grading_policies_tenant_period_version",
            )
            reject(
                insert_policy,
                draft
                | {
                    "id": uuid4(),
                    "version": 4,
                    "status": "published",
                    "published_at": datetime.now(timezone.utc),
                    "weights": (
                        '[{"category": "exam", "weight": 30}, '
                        '{"category": "tasks", "weight": 30}]'
                    ),
                },
                "23514",
                "ck_grading_policies_weight_total",
            )
            reject(
                insert_policy,
                draft
                | {
                    "id": uuid4(),
                    "version": 5,
                    "status": "published",
                    "published_at": datetime.now(timezone.utc),
                },
                "23505",
                "uq_grading_policies_published_period",
            )
            assert (
                conn.execute(
                    text(
                        "SELECT count(*) FROM grading_policies "
                        "WHERE status = 'published'"
                    )
                ).scalar_one()
                == 1
            )

            insert_entry = text("""
                INSERT INTO gradebook_entries
                    (id, tenant_id, policy_id, student_id, period_label,
                     category, source, assignment_id, attempt_id, label, points,
                     max_points, status, supersedes_id, created_by)
                VALUES
                    (:id, :tenant, :policy, :student, :period, :category,
                     :source, :assignment, NULL, :label, :points, :max,
                     :status, :supersedes, :creator)
            """)
            confirmed = {
                "id": ids["entry_confirmed"],
                "tenant": ids["north"],
                "policy": ids["published_policy"],
                "student": ids["student_north"],
                "period": "2026-T1",
                "category": "exam",
                "source": "evaluation",
                "assignment": ids["assignment_north"],
                "label": "Examen uno",
                "points": 8,
                "max": 10,
                "status": "confirmed",
                "supersedes": None,
                "creator": ids["owner"],
            }
            conn.execute(insert_entry, confirmed)
            conn.execute(
                insert_entry,
                confirmed
                | {"id": ids["entry_pending"], "status": "pending"}
                | {"points": None, "label": "Tarea pendiente"},
            )
            conn.execute(
                insert_entry,
                confirmed
                | {"id": ids["entry_absent"], "status": "absent"}
                | {"points": None, "label": "Tarea ausente"},
            )
            conn.execute(
                insert_entry,
                confirmed
                | {
                    "id": ids["entry_recovery"],
                    "source": "recovery",
                    "supersedes": ids["entry_confirmed"],
                    "points": 9,
                    "label": "Recuperación",
                },
            )
            reject(
                insert_entry,
                confirmed | {"id": uuid4(), "points": 11},
                "23514",
                "ck_gradebook_entries_points_within_max",
            )
            reject(
                insert_entry,
                confirmed | {"id": uuid4(), "points": -1},
                "23514",
                "ck_gradebook_entries_points",
            )
            reject(
                insert_entry,
                confirmed | {"id": uuid4(), "max": 0},
                "23514",
                "ck_gradebook_entries_max_points",
            )
            reject(
                insert_entry,
                confirmed | {"id": uuid4(), "points": None},
                "23514",
                "ck_gradebook_entries_status_points",
            )
            reject(
                insert_entry,
                confirmed | {"id": uuid4(), "status": "pending", "points": 1},
                "23514",
                "ck_gradebook_entries_status_points",
            )
            reject(
                insert_entry,
                confirmed | {"id": uuid4(), "source": "automatic"},
                "23514",
                "ck_gradebook_entries_source",
            )
            reject(
                insert_entry,
                confirmed | {"id": uuid4(), "status": "draft"},
                "23514",
                "ck_gradebook_entries_status",
            )
            reject(
                insert_entry,
                confirmed | {"id": uuid4(), "source": "recovery"},
                "23514",
                "ck_gradebook_entries_recovery",
            )
            reject(
                insert_entry,
                confirmed | {"id": uuid4(), "category": "  "},
                "23514",
                "ck_gradebook_entries_category",
            )
            reject(
                insert_entry,
                confirmed | {"id": uuid4(), "label": "  "},
                "23514",
                "ck_gradebook_entries_label",
            )
            reject(
                insert_entry,
                confirmed | {"id": uuid4(), "student": uuid4()},
                "23503",
                "fk_gradebook_entries_student_in_tenant",
            )
            reject(
                insert_entry,
                confirmed | {"id": uuid4(), "policy": uuid4()},
                "23503",
                "fk_gradebook_entries_policy_in_tenant",
            )
            reject(
                insert_entry,
                confirmed | {"id": uuid4(), "assignment": uuid4()},
                "23503",
                "fk_gradebook_entries_assignment_in_tenant",
            )
            reject(
                insert_entry,
                confirmed
                | {
                    "id": uuid4(),
                    "tenant": ids["south"],
                    "student": ids["student_south"],
                    "assignment": None,
                },
                "23503",
                "fk_gradebook_entries_policy_in_tenant",
            )
            reject(
                insert_entry,
                confirmed | {"id": uuid4(), "supersedes": uuid4()},
                "23503",
                "fk_gradebook_entries_supersedes_in_tenant",
            )

            insert_draft = text("""
                INSERT INTO review_drafts
                    (id, tenant_id, assignment_id, assessment_id, variant_id,
                     created_by, item_count, selection_hash)
                VALUES
                    (:id, :tenant, :assignment, :assessment, NULL, :creator,
                     :item_count, :selection_hash)
            """)
            review = {
                "id": ids["review_draft"],
                "tenant": ids["north"],
                "assignment": ids["assignment_north"],
                "assessment": ids["assessment_north"],
                "creator": ids["owner"],
                "item_count": 2,
                "selection_hash": "a" * 64,
            }
            conn.execute(insert_draft, review)
            reject(
                insert_draft,
                review | {"id": uuid4(), "assessment": uuid4()},
                "23505",
                "uq_review_drafts_tenant_assignment_selection",
            )
            reject(
                insert_draft,
                review | {"id": uuid4(), "selection_hash": "b" * 64},
                "23505",
                "uq_review_drafts_tenant_assignment_assessment",
            )
            reject(
                insert_draft,
                review | {"id": uuid4(), "selection_hash": "a" * 63},
                "23514",
                "ck_review_drafts_selection_hash",
            )
            reject(
                insert_draft,
                review | {"id": uuid4(), "selection_hash": "Z" * 64},
                "23514",
                "ck_review_drafts_selection_hash",
            )
            reject(
                insert_draft,
                review | {"id": uuid4(), "item_count": 0},
                "23514",
                "ck_review_drafts_item_count",
            )
            reject(
                insert_draft,
                review | {"id": uuid4(), "assignment": uuid4()},
                "23503",
                "fk_review_drafts_assignment_in_tenant",
            )
            reject(
                insert_draft,
                review
                | {
                    "id": uuid4(),
                    "assessment": uuid4(),
                    "selection_hash": "d" * 64,
                },
                "23503",
                "fk_review_drafts_assessment_in_tenant",
            )
            reject(
                insert_draft,
                review
                | {
                    "id": uuid4(),
                    "tenant": ids["south"],
                    "assignment": ids["assignment_north"],
                    "selection_hash": "c" * 64,
                },
                "23503",
                "fk_review_drafts_assignment_in_tenant",
            )
            conn.commit()

            command.downgrade(config, _BASE)
            tables = set(inspect(conn).get_table_names())
            assert set(_NEW_TABLES).isdisjoint(tables)
            assert digest(_BASE_TABLES) == preserved
            assert (
                conn.scalar(
                    text("SELECT to_regprocedure('grading_policy_weight_total(jsonb)')")
                )
                is None
            )
            assert (
                conn.execute(
                    text(
                        "SELECT count(*) FROM pg_constraint WHERE conname LIKE '%gradebook%'"
                    )
                ).scalar_one()
                == 0
            )

            command.upgrade(config, _REVISION)
            for table in _NEW_TABLES:
                assert (
                    conn.exec_driver_sql(f"SELECT count(*) FROM {table}").scalar_one()
                    == 0
                )
            assert digest(_BASE_TABLES) == preserved
        finally:
            conn.rollback()
            with conn.begin():
                conn.exec_driver_sql(f"DROP SCHEMA {schema} CASCADE")
    engine.dispose()
