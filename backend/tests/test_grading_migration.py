from hashlib import sha256
from os import environ
from pathlib import Path
from uuid import uuid4

import pytest
from alembic import command
from alembic.config import Config
from sqlalchemy import create_engine, inspect, text
from sqlalchemy.exc import IntegrityError

_BASE = "0010_attempts"
_REVISION = "0011_grading"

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
)

_UNCHANGED_TABLES = tuple(table for table in _BASE_TABLES if table != "attempts")

_NEW_TABLES = ("grade_revisions", "audit_events")
_NEW_ATTEMPT_COLUMNS = {"earned_points", "max_points", "score", "graded_at"}


def test_grading_tables_constraints_and_audit_are_reversible() -> None:
    url = environ.get("TEST_DATABASE_URL")
    if not url:
        pytest.skip("Set TEST_DATABASE_URL to a disposable PostgreSQL database")

    engine = create_engine(url, hide_parameters=True)
    schema = f"grading_test_{uuid4().hex}"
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
            "enrollment_north",
            "enrollment_south",
            "question_north",
            "question_south",
            "version_north",
            "version_south",
            "assessment_north",
            "assessment_south",
            "exam_north",
            "exam_south",
            "item_north",
            "item_south",
            "assignment_north",
            "assignment_south",
            "attempt_north",
            "attempt_south",
            "attempt_item_north",
            "attempt_item_south",
            "answer_north",
            "answer_south",
            "revision_objective",
            "revision_pending",
            "revision_confirmed",
            "audit_north",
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
                    "VALUES (:enrollment_north, :north, :group_north, "
                    ":student_north), (:enrollment_south, :south, :group_south, "
                    ":student_south)"
                ),
                ids,
            )
            for suffix, tenant, owner, subject in (
                ("north", "north", "owner", "math_north"),
                ("south", "south", "south_owner", "math_south"),
            ):
                conn.execute(
                    text(
                        "INSERT INTO questions "
                        "(id, tenant_id, subject_id, owner_user_id) VALUES "
                        "(:question, :tenant, :subject, :owner)"
                    ),
                    {
                        "question": ids[f"question_{suffix}"],
                        "tenant": ids[tenant],
                        "subject": ids[subject],
                        "owner": ids[owner],
                    },
                )
                conn.execute(
                    text("""
                        INSERT INTO question_versions
                            (id, tenant_id, question_id, version, type, stem,
                             body, answer_key, points, bloom, difficulty, tags)
                        VALUES
                            (:version, :tenant, :question, 1, 'true_false',
                             'Synthetic', '{}', '{"correct": true}', 5,
                             'apply', 2, '[]')
                    """),
                    {
                        "version": ids[f"version_{suffix}"],
                        "tenant": ids[tenant],
                        "question": ids[f"question_{suffix}"],
                    },
                )
                conn.execute(
                    text("""
                        INSERT INTO assessments
                            (id, tenant_id, subject_id, owner_user_id, name)
                        VALUES (:id, :tenant, :subject, :owner, 'Synthetic')
                    """),
                    {
                        "id": ids[f"assessment_{suffix}"],
                        "tenant": ids[tenant],
                        "subject": ids[subject],
                        "owner": ids[owner],
                    },
                )
                conn.execute(
                    text("""
                        INSERT INTO exam_versions
                            (id, tenant_id, assessment_id, version, status,
                             blueprint, feedback_policy)
                        VALUES (:id, :tenant, :assessment, 1, 'draft', '{}', '{}')
                    """),
                    {
                        "id": ids[f"exam_{suffix}"],
                        "tenant": ids[tenant],
                        "assessment": ids[f"assessment_{suffix}"],
                    },
                )
                conn.execute(
                    text("""
                        INSERT INTO version_items
                            (id, tenant_id, exam_version_id, question_version_id,
                             position, max_points)
                        VALUES (:id, :tenant, :exam, :question_version, 0, 5)
                    """),
                    {
                        "id": ids[f"item_{suffix}"],
                        "tenant": ids[tenant],
                        "exam": ids[f"exam_{suffix}"],
                        "question_version": ids[f"version_{suffix}"],
                    },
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
                        "id": ids[f"assignment_{suffix}"],
                        "tenant": ids[tenant],
                        "group": ids[f"group_{suffix}"],
                        "exam": ids[f"exam_{suffix}"],
                        "code": f"CODE{uuid4().hex[:4].upper()}",
                    },
                )
                conn.execute(
                    text("""
                        INSERT INTO attempts
                            (id, tenant_id, assignment_id, enrollment_id,
                             student_id, attempt_no, status, started_at,
                             deadline_at, submitted_at, last_seen_at)
                        VALUES
                            (:id, :tenant, :assignment, :enrollment, :student,
                             1, 'submitted', now() - interval '30 minutes',
                             now(), now(), now())
                    """),
                    {
                        "id": ids[f"attempt_{suffix}"],
                        "tenant": ids[tenant],
                        "assignment": ids[f"assignment_{suffix}"],
                        "enrollment": ids[f"enrollment_{suffix}"],
                        "student": ids[f"student_{suffix}"],
                    },
                )
                conn.execute(
                    text("""
                        INSERT INTO attempt_items
                            (id, tenant_id, attempt_id, question_version_id,
                             position, max_points)
                        VALUES
                            (:id, :tenant, :attempt, :question_version, 0, 5)
                    """),
                    {
                        "id": ids[f"attempt_item_{suffix}"],
                        "tenant": ids[tenant],
                        "attempt": ids[f"attempt_{suffix}"],
                        "question_version": ids[f"version_{suffix}"],
                    },
                )
                conn.execute(
                    text("""
                        INSERT INTO answers
                            (id, tenant_id, attempt_item_id, response, revision,
                             server_received_at, updated_at)
                        VALUES
                            (:id, :tenant, :item, '{"value": true}', 1, now(),
                             now())
                    """),
                    {
                        "id": ids[f"answer_{suffix}"],
                        "tenant": ids[tenant],
                        "item": ids[f"attempt_item_{suffix}"],
                    },
                )
            conn.commit()
            preserved = digest(_BASE_TABLES)
            preserved_unchanged = digest(_UNCHANGED_TABLES)

            command.upgrade(config, _REVISION)
            tables = set(inspect(conn).get_table_names())
            assert set(_NEW_TABLES) <= tables
            assert digest(_UNCHANGED_TABLES) == preserved_unchanged
            columns = {
                column["name"] for column in inspect(conn).get_columns("attempts")
            }
            assert _NEW_ATTEMPT_COLUMNS <= columns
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
                "ix_grade_revisions_tenant_answer",
                "ix_audit_events_tenant_created_at",
                "ix_audit_events_tenant_target",
            } <= indexes
            assert (
                conn.execute(
                    text(
                        "SELECT count(*) FROM pg_constraint "
                        "WHERE conname = 'uq_answers_tenant_id'"
                    )
                ).scalar_one()
                == 1
            )

            def reject(sql, args, state, constraint=None) -> None:
                with pytest.raises(IntegrityError) as failure, conn.begin_nested():
                    conn.execute(sql, args)
                assert failure.value.orig.sqlstate == state
                if constraint is not None:
                    assert failure.value.orig.diag.constraint_name == constraint

            insert_revision = text("""
                INSERT INTO grade_revisions
                    (id, tenant_id, answer_id, points, source, rationale,
                     reviewer_id, status)
                VALUES
                    (:id, :tenant, :answer, :points, :source, :rationale,
                     :reviewer, :status)
            """)
            objective = {
                "id": ids["revision_objective"],
                "tenant": ids["north"],
                "answer": ids["answer_north"],
                "points": 5,
                "source": "objective",
                "rationale": None,
                "reviewer": None,
                "status": "confirmed",
            }
            pending = {
                "id": ids["revision_pending"],
                "tenant": ids["north"],
                "answer": ids["answer_north"],
                "points": None,
                "source": "manual",
                "rationale": "Revisión pendiente sintética",
                "reviewer": ids["owner"],
                "status": "pending",
            }
            confirmed = {
                "id": ids["revision_confirmed"],
                "tenant": ids["north"],
                "answer": ids["answer_north"],
                "points": 4.5,
                "source": "manual",
                "rationale": "Corrección sintética",
                "reviewer": ids["owner"],
                "status": "confirmed",
            }
            conn.execute(insert_revision, objective)
            conn.execute(insert_revision, pending)
            conn.execute(insert_revision, confirmed)
            reject(
                insert_revision,
                confirmed | {"id": uuid4(), "source": "automatic"},
                "23514",
                "ck_grade_revisions_source",
            )
            reject(
                insert_revision,
                confirmed | {"id": uuid4(), "status": "draft"},
                "23514",
                "ck_grade_revisions_status",
            )
            reject(
                insert_revision,
                confirmed | {"id": uuid4(), "points": -1},
                "23514",
                "ck_grade_revisions_points",
            )
            reject(
                insert_revision,
                pending | {"id": uuid4(), "points": 1},
                "23514",
                "ck_grade_revisions_pending_points",
            )
            reject(
                insert_revision,
                confirmed | {"id": uuid4(), "points": None},
                "23514",
                "ck_grade_revisions_confirmed_points",
            )
            reject(
                insert_revision,
                confirmed | {"id": uuid4(), "rationale": None},
                "23514",
                "ck_grade_revisions_manual_rationale",
            )
            reject(
                insert_revision,
                confirmed | {"id": uuid4(), "rationale": "   "},
                "23514",
                "ck_grade_revisions_manual_rationale",
            )
            reject(
                insert_revision,
                confirmed
                | {
                    "id": uuid4(),
                    "tenant": ids["south"],
                    "answer": ids["answer_north"],
                },
                "23503",
                "fk_grade_revisions_answer_in_tenant",
            )
            reject(
                insert_revision,
                confirmed | {"id": uuid4(), "answer": uuid4()},
                "23503",
                "fk_grade_revisions_answer_in_tenant",
            )
            reject(
                text("UPDATE grade_revisions SET points = 0 WHERE id = :id"),
                {"id": ids["revision_objective"]},
                "23514",
            )
            reject(
                text("DELETE FROM grade_revisions WHERE id = :id"),
                {"id": ids["revision_objective"]},
                "23514",
            )

            insert_audit = text("""
                INSERT INTO audit_events
                    (id, tenant_id, actor_user_id, action, target_type,
                     target_id, result, correlation_id, metadata)
                VALUES
                    (:id, :tenant, :actor, :action, :target_type, :target_id,
                     :result, :correlation, CAST(:metadata AS jsonb))
            """)
            audit = {
                "id": ids["audit_north"],
                "tenant": ids["north"],
                "actor": ids["owner"],
                "action": "attempt.grade",
                "target_type": "attempt",
                "target_id": ids["attempt_north"],
                "result": "success",
                "correlation": uuid4(),
                "metadata": '{"status": "graded"}',
            }
            conn.execute(insert_audit, audit)
            reject(
                insert_audit,
                audit | {"id": uuid4(), "metadata": '["array"]'},
                "23514",
                "ck_audit_events_metadata",
            )
            reject(
                insert_audit,
                audit | {"id": uuid4(), "action": ""},
                "23514",
                "ck_audit_events_action",
            )
            reject(
                insert_audit,
                audit | {"id": uuid4(), "target_type": "  "},
                "23514",
                "ck_audit_events_target_type",
            )
            reject(
                insert_audit,
                audit | {"id": uuid4(), "result": ""},
                "23514",
                "ck_audit_events_result",
            )
            reject(
                text("UPDATE audit_events SET result = 'denied' WHERE id = :id"),
                {"id": ids["audit_north"]},
                "23514",
            )
            reject(
                text("DELETE FROM audit_events WHERE id = :id"),
                {"id": ids["audit_north"]},
                "23514",
            )

            update_totals = text("""
                UPDATE attempts
                SET earned_points = :earned, max_points = :max_points,
                    score = :score
                WHERE id = :id
            """)
            valid = {
                "id": ids["attempt_north"],
                "earned": 27,
                "max_points": 36,
                "score": 7.5,
            }
            savepoint = conn.begin_nested()
            conn.execute(update_totals, valid)
            savepoint.rollback()
            reject(
                update_totals,
                valid | {"id": ids["attempt_south"], "earned": -1},
                "23514",
                "ck_attempts_earned_non_negative",
            )
            reject(
                update_totals,
                valid
                | {
                    "id": ids["attempt_south"],
                    "earned": 0,
                    "max_points": 0,
                    "score": None,
                },
                "23514",
                "ck_attempts_total_max_positive",
            )
            reject(
                update_totals,
                valid | {"id": ids["attempt_south"], "score": 11},
                "23514",
                "ck_attempts_score_range",
            )
            reject(
                update_totals,
                valid | {"id": ids["attempt_south"], "max_points": None},
                "23514",
                "ck_attempts_totals_paired",
            )
            reject(
                update_totals,
                valid
                | {
                    "id": ids["attempt_south"],
                    "earned": 40,
                    "max_points": 36,
                    "score": None,
                },
                "23514",
                "ck_attempts_earned_within_max",
            )
            reject(
                update_totals,
                valid | {"id": ids["attempt_south"], "score": 9.9},
                "23514",
                "ck_attempts_score_formula",
            )

            savepoint = conn.begin_nested()
            conn.execute(
                update_totals,
                valid | {"id": ids["attempt_south"], "score": None},
            )
            savepoint.rollback()
            conn.commit()

            command.downgrade(config, _BASE)
            tables = set(inspect(conn).get_table_names())
            assert set(_NEW_TABLES).isdisjoint(tables)
            columns = {
                column["name"] for column in inspect(conn).get_columns("attempts")
            }
            assert _NEW_ATTEMPT_COLUMNS.isdisjoint(columns)
            assert digest(_BASE_TABLES) == preserved
            assert (
                conn.execute(
                    text(
                        "SELECT count(*) FROM pg_constraint "
                        "WHERE conname = 'uq_answers_tenant_id'"
                    )
                ).scalar_one()
                == 0
            )
            assert (
                conn.scalar(
                    text("SELECT to_regprocedure('reject_append_only_change()')")
                )
                is None
            )

            command.upgrade(config, _REVISION)
            for table in _NEW_TABLES:
                assert (
                    conn.exec_driver_sql(f"SELECT count(*) FROM {table}").scalar_one()
                    == 0
                )
            assert digest(_UNCHANGED_TABLES) == preserved_unchanged
        finally:
            conn.rollback()
            with conn.begin():
                conn.exec_driver_sql(f"DROP SCHEMA {schema} CASCADE")
    engine.dispose()
