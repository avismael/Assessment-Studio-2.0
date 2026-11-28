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

_BASE = "0008_questions"
_REVISION = "0009_assessments"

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
)


def test_assessments_versions_and_assignments_are_scoped_and_reversible() -> None:
    url = environ.get("TEST_DATABASE_URL")
    if not url:
        pytest.skip("Set TEST_DATABASE_URL to a disposable PostgreSQL database")

    engine = create_engine(url, hide_parameters=True)
    schema = f"assessments_test_{uuid4().hex}"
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
            "question_north",
            "question_north_two",
            "question_north_three",
            "question_version_north",
            "question_version_north_two",
            "question_version_north_three",
            "question_south",
            "question_version_south",
            "assessment_north",
            "assessment_south",
            "version_draft",
            "version_south",
            "item_one",
            "item_two",
            "assignment",
        )
    }

    insert_question = text(
        "INSERT INTO questions (id, tenant_id, subject_id, owner_user_id) "
        "VALUES (:question, :tenant, :subject, :owner)"
    )
    insert_question_version = text("""
        INSERT INTO question_versions
            (id, tenant_id, question_id, version, type, stem, body, answer_key,
             points, bloom, difficulty, tags)
        VALUES
            (:id, :tenant, :question, 1, 'true_false', 'Synthetic',
             '{}', '{"correct": true}', 5, 'apply', 2, '[]')
    """)
    insert_assessment = text("""
        INSERT INTO assessments (id, tenant_id, subject_id, owner_user_id, name)
        VALUES (:id, :tenant, :subject, :owner, :name)
    """)
    insert_version = text("""
        INSERT INTO exam_versions
            (id, tenant_id, assessment_id, version, status, blueprint,
             feedback_policy, published_at)
        VALUES
            (:id, :tenant, :assessment, :version, :status,
             CAST(:blueprint AS jsonb), CAST(:feedback AS jsonb), :published_at)
    """)
    insert_item = text("""
        INSERT INTO version_items
            (id, tenant_id, exam_version_id, question_version_id, position,
             max_points)
        VALUES
            (:id, :tenant, :version, :question_version, :position, :max_points)
    """)
    insert_assignment = text("""
        INSERT INTO assignments
            (id, tenant_id, group_id, exam_version_id, code, starts_at, ends_at,
             duration_seconds, max_attempts, policy)
        VALUES
            (:id, :tenant, :group, :version, :code,
             now() + interval '1 day', now() + interval '2 day',
             :duration, :attempts, CAST(:policy AS jsonb))
    """)

    north_question = {
        "id": ids["question_version_north"],
        "tenant": ids["north"],
        "question": ids["question_north"],
    }
    south_question = {
        "id": ids["question_version_south"],
        "tenant": ids["south"],
        "question": ids["question_south"],
    }
    north_assessment = {
        "id": ids["assessment_north"],
        "tenant": ids["north"],
        "subject": ids["math_north"],
        "owner": ids["owner"],
        "name": "Synthetic assessment",
    }
    south_assessment = {
        "id": ids["assessment_south"],
        "tenant": ids["south"],
        "subject": ids["math_south"],
        "owner": ids["south_owner"],
        "name": "Synthetic south assessment",
    }
    draft = {
        "id": ids["version_draft"],
        "tenant": ids["north"],
        "assessment": ids["assessment_north"],
        "version": 1,
        "status": "draft",
        "blueprint": '{"instructions": "Read carefully"}',
        "feedback": '{"show_score": true, "show_keys": false}',
        "published_at": None,
    }
    item = {
        "id": ids["item_one"],
        "tenant": ids["north"],
        "version": ids["version_draft"],
        "question_version": ids["question_version_north"],
        "position": 0,
        "max_points": 5,
    }
    group_id = uuid4()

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
                insert_question,
                {
                    "question": ids["question_north"],
                    "tenant": ids["north"],
                    "subject": ids["math_north"],
                    "owner": ids["owner"],
                },
            )
            conn.execute(
                insert_question,
                {
                    "question": ids["question_north_two"],
                    "tenant": ids["north"],
                    "subject": ids["math_north"],
                    "owner": ids["owner"],
                },
            )
            conn.execute(
                insert_question,
                {
                    "question": ids["question_north_three"],
                    "tenant": ids["north"],
                    "subject": ids["math_north"],
                    "owner": ids["owner"],
                },
            )
            conn.execute(
                insert_question,
                {
                    "question": ids["question_south"],
                    "tenant": ids["south"],
                    "subject": ids["math_south"],
                    "owner": ids["south_owner"],
                },
            )
            conn.execute(insert_question_version, north_question)
            conn.execute(
                insert_question_version,
                {
                    "id": ids["question_version_north_two"],
                    "tenant": ids["north"],
                    "question": ids["question_north_two"],
                },
            )
            conn.execute(
                insert_question_version,
                {
                    "id": ids["question_version_north_three"],
                    "tenant": ids["north"],
                    "question": ids["question_north_three"],
                },
            )
            conn.execute(insert_question_version, south_question)
            conn.execute(
                text(
                    "INSERT INTO groups "
                    "(id, tenant_id, subject_id, owner_user_id, school_year, "
                    "grade, section) VALUES "
                    "(:group, :north, :math_north, :owner, 2026, '7', 'A')"
                ),
                {
                    "group": group_id,
                    "north": ids["north"],
                    "math_north": ids["math_north"],
                    "owner": ids["owner"],
                },
            )
            conn.commit()
            preserved = base_digest()

            command.upgrade(config, _REVISION)
            tables = inspect(conn).get_table_names()
            assert {
                "assessments",
                "exam_versions",
                "version_items",
                "assignments",
            } <= set(tables)
            assert base_digest() == preserved
            for table in ("assessments", "exam_versions", "version_items"):
                assert (
                    conn.exec_driver_sql(f"SELECT count(*) FROM {table}").scalar_one()
                    == 0
                )
            assert (
                conn.exec_driver_sql("SELECT count(*) FROM assignments").scalar_one()
                == 0
            )

            def reject(sql, args, state, constraint=None) -> None:
                with pytest.raises(IntegrityError) as failure, conn.begin_nested():
                    conn.execute(sql, args)
                assert failure.value.orig.sqlstate == state
                if constraint is not None:
                    assert failure.value.orig.diag.constraint_name == constraint

            conn.execute(insert_assessment, north_assessment)
            conn.execute(insert_assessment, south_assessment)
            conn.execute(insert_version, draft)
            conn.execute(insert_item, item)
            conn.execute(
                insert_item,
                item
                | {
                    "id": ids["item_two"],
                    "question_version": ids["question_version_north_two"],
                    "position": 1,
                },
            )
            conn.execute(
                insert_version,
                draft
                | {
                    "id": ids["version_south"],
                    "tenant": ids["south"],
                    "assessment": ids["assessment_south"],
                },
            )
            conn.execute(
                insert_assignment,
                {
                    "id": ids["assignment"],
                    "tenant": ids["north"],
                    "group": group_id,
                    "version": ids["version_draft"],
                    "code": "CODE1234",
                    "duration": 3600,
                    "attempts": 2,
                    "policy": '{"order": "fixed", "feedback": "score"}',
                },
            )

            assessment_fk = "fk_assessments_subject_in_tenant"
            reject(
                insert_assessment,
                north_assessment | {"id": uuid4(), "subject": ids["math_south"]},
                "23503",
                assessment_fk,
            )
            reject(
                text("UPDATE assessments SET subject_id = :subject WHERE id = :id"),
                {"subject": ids["math_south"], "id": ids["assessment_north"]},
                "23503",
                assessment_fk,
            )
            version_fk = "fk_exam_versions_assessment_in_tenant"
            reject(
                insert_version,
                draft | {"id": uuid4(), "assessment": uuid4(), "version": 3},
                "23503",
                version_fk,
            )
            reject(
                text(
                    "INSERT INTO exam_versions "
                    "(id, tenant_id, assessment_id, version, status, blueprint, "
                    "feedback_policy) VALUES "
                    "(gen_random_uuid(), :south, :assessment, 2, 'draft', '{}', '{}')"
                ),
                {"south": ids["south"], "assessment": ids["assessment_north"]},
                "23503",
                version_fk,
            )
            item_version_fk = "fk_version_items_exam_version_in_tenant"
            reject(
                insert_item,
                item
                | {
                    "id": uuid4(),
                    "version": uuid4(),
                    "position": 2,
                },
                "23503",
                item_version_fk,
            )
            reject(
                insert_item,
                item
                | {
                    "id": uuid4(),
                    "tenant": ids["south"],
                    "position": 2,
                },
                "23503",
                item_version_fk,
            )
            question_fk = "fk_version_items_question_version_in_tenant"
            reject(
                insert_item,
                item
                | {
                    "id": uuid4(),
                    "question_version": ids["question_version_south"],
                    "position": 2,
                },
                "23503",
                question_fk,
            )
            reject(
                insert_item,
                item
                | {
                    "id": uuid4(),
                    "question_version": ids["question_version_north_three"],
                    "position": 0,
                },
                "23505",
                "uq_version_items_tenant_exam_version_position",
            )
            reject(
                insert_item,
                item
                | {
                    "id": uuid4(),
                    "question_version": ids["question_version_north_two"],
                    "position": 2,
                },
                "23505",
                "uq_version_items_tenant_exam_version_question",
            )
            reject(
                insert_version,
                draft | {"id": uuid4(), "version": 1},
                "23505",
                "uq_exam_versions_tenant_assessment_version",
            )
            assignment_group_fk = "fk_assignments_group_in_tenant"
            reject(
                insert_assignment,
                {
                    "id": uuid4(),
                    "tenant": ids["south"],
                    "group": group_id,
                    "version": ids["version_south"],
                    "code": "OTHER123",
                    "duration": 3600,
                    "attempts": 1,
                    "policy": '{"order": "fixed", "feedback": "score"}',
                },
                "23503",
                assignment_group_fk,
            )
            assignment_version_fk = "fk_assignments_exam_version_in_tenant"
            reject(
                insert_assignment,
                {
                    "id": uuid4(),
                    "tenant": ids["north"],
                    "group": group_id,
                    "version": ids["version_south"],
                    "code": "OTHER123",
                    "duration": 3600,
                    "attempts": 1,
                    "policy": '{"order": "fixed", "feedback": "score"}',
                },
                "23503",
                assignment_version_fk,
            )
            reject(
                insert_assignment,
                {
                    "id": uuid4(),
                    "tenant": ids["north"],
                    "group": group_id,
                    "version": ids["version_draft"],
                    "code": "CODE1234",
                    "duration": 3600,
                    "attempts": 1,
                    "policy": '{"order": "fixed", "feedback": "score"}',
                },
                "23505",
                "uq_assignments_tenant_code",
            )

            for change, constraint in (
                ({"version": 0}, "ck_exam_versions_version"),
                ({"status": "archived"}, "ck_exam_versions_status"),
                ({"blueprint": "[]"}, "ck_exam_versions_blueprint"),
                ({"feedback": "[]"}, "ck_exam_versions_feedback_policy"),
            ):
                reject(
                    insert_version,
                    draft | {"id": uuid4(), "version": 2} | change,
                    "23514",
                    constraint,
                )
            published_at_executed = {
                "published_at": datetime.now(timezone.utc),
                "id": uuid4(),
                "version": 5,
            }
            reject(
                insert_version,
                draft | published_at_executed,
                "23514",
                "ck_exam_versions_published_at",
            )
            reject(
                insert_version,
                draft
                | {
                    "id": uuid4(),
                    "version": 6,
                    "status": "published",
                    "published_at": None,
                },
                "23514",
                "ck_exam_versions_published_at",
            )
            for change, constraint in (
                ({"position": -1}, "ck_version_items_position"),
                ({"max_points": 0}, "ck_version_items_max_points"),
                ({"max_points": "100.01"}, "ck_version_items_max_points"),
            ):
                reject(
                    insert_item,
                    item | {"id": uuid4(), "position": 2} | change,
                    "23514",
                    constraint,
                )
            for change, constraint in (
                ({"duration": 59}, "ck_assignments_duration"),
                ({"duration": 86401}, "ck_assignments_duration"),
                ({"attempts": 0}, "ck_assignments_max_attempts"),
                ({"attempts": 11}, "ck_assignments_max_attempts"),
                ({"code": "abc"}, "ck_assignments_code"),
                ({"code": "CODE-1234"}, "ck_assignments_code"),
                ({"policy": "[]"}, "ck_assignments_policy"),
            ):
                reject(
                    insert_assignment,
                    {
                        "id": uuid4(),
                        "tenant": ids["north"],
                        "group": group_id,
                        "version": ids["version_draft"],
                        "code": "CODE9999",
                        "duration": 3600,
                        "attempts": 1,
                        "policy": '{"order": "fixed", "feedback": "score"}',
                    }
                    | change,
                    "23514",
                    constraint,
                )
            reject(
                text(
                    "INSERT INTO assignments "
                    "(id, tenant_id, group_id, exam_version_id, code, starts_at, "
                    "ends_at, duration_seconds, max_attempts, policy) VALUES "
                    "(gen_random_uuid(), :tenant, :group, :version, 'CODE9999', "
                    "now(), now(), 3600, 1, '{}')"
                ),
                {
                    "tenant": ids["north"],
                    "group": group_id,
                    "version": ids["version_draft"],
                },
                "23514",
                "ck_assignments_window",
            )

            before_publish = conn.execute(
                text(
                    "SELECT to_jsonb(v)::text FROM exam_versions AS v "
                    "WHERE id = :version"
                ),
                {"version": ids["version_draft"]},
            ).scalar_one()
            conn.execute(
                text(
                    "UPDATE exam_versions "
                    "SET status = 'published', published_at = now() "
                    "WHERE id = :version"
                ),
                {"version": ids["version_draft"]},
            )
            published = conn.execute(
                text(
                    "SELECT to_jsonb(v)::text FROM exam_versions AS v "
                    "WHERE id = :version"
                ),
                {"version": ids["version_draft"]},
            ).scalar_one()
            assert published != before_publish

            reject(
                text("UPDATE exam_versions SET blueprint = '{}' WHERE id = :version"),
                {"version": ids["version_draft"]},
                "23514",
            )
            reject(
                text("UPDATE exam_versions SET status = 'draft' WHERE id = :version"),
                {"version": ids["version_draft"]},
                "23514",
            )
            reject(
                text("DELETE FROM exam_versions WHERE id = :version"),
                {"version": ids["version_draft"]},
                "23514",
            )
            reject(
                insert_item,
                item | {"id": uuid4(), "position": 2, "tenant": ids["north"]},
                "23514",
            )
            reject(
                text("UPDATE version_items SET max_points = 1 WHERE id = :id"),
                {"id": ids["item_one"]},
                "23514",
            )
            reject(
                text("DELETE FROM version_items WHERE id = :id"),
                {"id": ids["item_one"]},
                "23514",
            )
            assert (
                conn.execute(
                    text(
                        "SELECT to_jsonb(v)::text FROM exam_versions AS v "
                        "WHERE id = :version"
                    ),
                    {"version": ids["version_draft"]},
                ).scalar_one()
                == published
            )
            assert (
                conn.execute(text("SELECT count(*) FROM version_items")).scalar_one()
                == 2
            )
            conn.commit()

            command.downgrade(config, _BASE)
            tables = inspect(conn).get_table_names()
            assert {
                "assessments",
                "exam_versions",
                "version_items",
                "assignments",
            }.isdisjoint(tables)
            assert base_digest() == preserved
            assert (
                conn.execute(
                    text("SELECT count(*) FROM question_versions")
                ).scalar_one()
                == 4
            )

            command.upgrade(config, _REVISION)
            for table in ("assessments", "exam_versions", "version_items"):
                assert (
                    conn.exec_driver_sql(f"SELECT count(*) FROM {table}").scalar_one()
                    == 0
                )
            assert (
                conn.exec_driver_sql("SELECT count(*) FROM assignments").scalar_one()
                == 0
            )
            assert base_digest() == preserved
        finally:
            conn.rollback()
            with conn.begin():
                conn.exec_driver_sql(f"DROP SCHEMA {schema} CASCADE")
    engine.dispose()
