from hashlib import sha256
from os import environ
from pathlib import Path
from uuid import uuid4

import pytest
from alembic import command
from alembic.config import Config
from sqlalchemy import create_engine, inspect, text
from sqlalchemy.exc import IntegrityError

_BASE = "0009_assessments"
_REVISION = "0010_attempts"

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
)

_NEW_TABLES = (
    "enrollment_pins",
    "access_sessions",
    "attempts",
    "attempt_items",
    "answers",
    "idempotency_records",
)

_PIN_NORTH = b"\x01" * 32
_PIN_SOUTH = b"\x02" * 32
_ACCESS_NORTH = b"\x03" * 32
_FRESH_4 = b"\x04" * 32
_FRESH_5 = b"\x05" * 32
_FRESH_6 = b"\x06" * 32
_FRESH_7 = b"\x07" * 32
_FRESH_8 = b"\x08" * 32
_FRESH_9 = b"\x09" * 32


def test_student_access_and_attempt_tables_are_scoped_and_reversible() -> None:
    url = environ.get("TEST_DATABASE_URL")
    if not url:
        pytest.skip("Set TEST_DATABASE_URL to a disposable PostgreSQL database")

    engine = create_engine(url, hide_parameters=True)
    schema = f"attempts_test_{uuid4().hex}"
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
            "question_north_two",
            "question_north_three",
            "question_south",
            "question_version_north",
            "question_version_north_two",
            "question_version_north_three",
            "question_version_south",
            "assessment_north",
            "assessment_south",
            "version_north",
            "version_south",
            "item_north_one",
            "item_north_two",
            "item_south",
            "assignment_north",
            "pin_north",
            "pin_south",
            "access_north",
            "attempt_one",
            "attempt_item_one",
            "attempt_item_two",
            "answer_one",
            "idempotency_one",
        )
    }

    with engine.connect() as conn:
        with conn.begin():
            conn.exec_driver_sql(f"CREATE SCHEMA {schema}")
            conn.exec_driver_sql(f"SET search_path TO {schema}")
        try:
            config.attributes["connection"] = conn
            command.upgrade(config, _BASE)

            def digest() -> str:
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
            for question, version, tenant, subject, owner in (
                (
                    "question_north",
                    "question_version_north",
                    "north",
                    "math_north",
                    "owner",
                ),
                (
                    "question_north_two",
                    "question_version_north_two",
                    "north",
                    "math_north",
                    "owner",
                ),
                (
                    "question_north_three",
                    "question_version_north_three",
                    "north",
                    "math_north",
                    "owner",
                ),
                (
                    "question_south",
                    "question_version_south",
                    "south",
                    "math_south",
                    "south_owner",
                ),
            ):
                conn.execute(
                    text(
                        "INSERT INTO questions "
                        "(id, tenant_id, subject_id, owner_user_id) "
                        "VALUES (:question, :tenant, :subject, :owner)"
                    ),
                    {
                        "question": ids[question],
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
                        "version": ids[version],
                        "tenant": ids[tenant],
                        "question": ids[question],
                    },
                )
            for assessment, tenant, subject, owner, version in (
                (
                    "assessment_north",
                    "north",
                    "math_north",
                    "owner",
                    "version_north",
                ),
                (
                    "assessment_south",
                    "south",
                    "math_south",
                    "south_owner",
                    "version_south",
                ),
            ):
                conn.execute(
                    text("""
                        INSERT INTO assessments
                            (id, tenant_id, subject_id, owner_user_id, name)
                        VALUES (:id, :tenant, :subject, :owner, 'Synthetic')
                    """),
                    {
                        "id": ids[assessment],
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
                        VALUES (:id, :tenant, :assessment, 1, 'draft', '{}',
                                '{}')
                    """),
                    {
                        "id": ids[version],
                        "tenant": ids[tenant],
                        "assessment": ids[assessment],
                    },
                )
            for item, version, question_version, tenant, position in (
                (
                    "item_north_one",
                    "version_north",
                    "question_version_north",
                    "north",
                    0,
                ),
                (
                    "item_north_two",
                    "version_north",
                    "question_version_north_two",
                    "north",
                    1,
                ),
                (
                    "item_south",
                    "version_south",
                    "question_version_south",
                    "south",
                    0,
                ),
            ):
                conn.execute(
                    text("""
                        INSERT INTO version_items
                            (id, tenant_id, exam_version_id, question_version_id,
                             position, max_points)
                        VALUES (:id, :tenant, :version, :question_version,
                                :position, 5)
                    """),
                    {
                        "id": ids[item],
                        "tenant": ids[tenant],
                        "version": ids[version],
                        "question_version": ids[question_version],
                        "position": position,
                    },
                )
            conn.execute(
                text("""
                    INSERT INTO assignments
                        (id, tenant_id, group_id, exam_version_id, code,
                         starts_at, ends_at, duration_seconds, max_attempts,
                         policy)
                    VALUES
                        (:assignment, :north, :group, :version, 'CODE1234',
                         now() - interval '5 minutes',
                         now() + interval '2 hours', 3600, 3,
                         '{"order": "fixed", "feedback": "score"}')
                """),
                {
                    "assignment": ids["assignment_north"],
                    "north": ids["north"],
                    "group": ids["group_north"],
                    "version": ids["version_north"],
                },
            )
            conn.commit()
            preserved = digest()

            command.upgrade(config, _REVISION)
            tables = set(inspect(conn).get_table_names())
            assert set(_NEW_TABLES) <= tables
            assert digest() == preserved
            for table in _NEW_TABLES:
                assert (
                    conn.exec_driver_sql(f"SELECT count(*) FROM {table}").scalar_one()
                    == 0
                )
            assert (
                conn.execute(
                    text(
                        "SELECT count(*) FROM pg_constraint "
                        "WHERE conname = 'uq_enrollments_tenant_id'"
                    )
                ).scalar_one()
                == 1
            )
            assert (
                conn.execute(
                    text(
                        "SELECT count(*) FROM pg_constraint "
                        "WHERE conname = 'uq_assignments_tenant_id'"
                    )
                ).scalar_one()
                == 1
            )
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
                "ix_attempts_tenant_assignment_status",
                "ix_attempts_tenant_student",
                "ix_access_sessions_tenant_expires",
                "ix_idempotency_records_created_at",
            } <= indexes

            def reject(sql, args, state, constraint=None) -> None:
                with pytest.raises(IntegrityError) as failure, conn.begin_nested():
                    conn.execute(sql, args)
                assert failure.value.orig.sqlstate == state
                if constraint is not None:
                    assert failure.value.orig.diag.constraint_name == constraint

            insert_pin = text("""
                INSERT INTO enrollment_pins
                    (id, tenant_id, enrollment_id, pin_digest)
                VALUES (:id, :tenant, :enrollment, :digest)
            """)
            insert_session = text("""
                INSERT INTO access_sessions
                    (id, tenant_id, assignment_id, enrollment_id, student_id,
                     token_digest, expires_at)
                VALUES
                    (:id, :tenant, :assignment, :enrollment, :student,
                     :digest, now() + interval '30 minutes')
            """)
            insert_attempt = text("""
                INSERT INTO attempts
                    (id, tenant_id, assignment_id, enrollment_id, student_id,
                     attempt_no, status, started_at, deadline_at, last_seen_at)
                VALUES
                    (:id, :tenant, :assignment, :enrollment, :student,
                     :attempt_no, :status, now(),
                     now() + interval '1 hour', now())
            """)
            insert_attempt_item = text("""
                INSERT INTO attempt_items
                    (id, tenant_id, attempt_id, question_version_id, position,
                     max_points)
                VALUES
                    (:id, :tenant, :attempt, :question_version, :position,
                     :max_points)
            """)
            insert_answer = text("""
                INSERT INTO answers
                    (id, tenant_id, attempt_item_id, response, revision,
                     server_received_at, updated_at)
                VALUES
                    (:id, :tenant, :item, CAST(:response AS jsonb), :revision,
                     now(), now())
            """)
            insert_idempotency = text("""
                INSERT INTO idempotency_records
                    (id, tenant_id, scope, key, request_hash, response,
                     expires_at)
                VALUES
                    (:id, :tenant, :scope, :key, :request_hash,
                     CAST(:response AS jsonb), now() + interval '1 day')
            """)

            pin = {
                "id": ids["pin_north"],
                "tenant": ids["north"],
                "enrollment": ids["enrollment_north"],
                "digest": _PIN_NORTH,
            }
            session = {
                "id": ids["access_north"],
                "tenant": ids["north"],
                "assignment": ids["assignment_north"],
                "enrollment": ids["enrollment_north"],
                "student": ids["student_north"],
                "digest": _ACCESS_NORTH,
            }
            attempt = {
                "id": ids["attempt_one"],
                "tenant": ids["north"],
                "assignment": ids["assignment_north"],
                "enrollment": ids["enrollment_north"],
                "student": ids["student_north"],
                "attempt_no": 1,
                "status": "active",
            }
            attempt_item = {
                "id": ids["attempt_item_one"],
                "tenant": ids["north"],
                "attempt": ids["attempt_one"],
                "question_version": ids["question_version_north"],
                "position": 0,
                "max_points": 5,
            }
            answer = {
                "id": ids["answer_one"],
                "tenant": ids["north"],
                "item": ids["attempt_item_one"],
                "response": '{"value": true}',
                "revision": 1,
            }
            idempotency = {
                "id": ids["idempotency_one"],
                "tenant": ids["north"],
                "scope": "submit",
                "key": "key-12345678",
                "request_hash": "a" * 64,
                "response": '{"status": "submitted"}',
            }

            conn.execute(insert_pin, pin)
            conn.execute(
                insert_pin,
                {
                    "id": ids["pin_south"],
                    "tenant": ids["south"],
                    "enrollment": ids["enrollment_south"],
                    "digest": _PIN_SOUTH,
                },
            )
            conn.execute(insert_session, session)
            conn.execute(insert_attempt, attempt)
            conn.execute(insert_attempt_item, attempt_item)
            conn.execute(
                insert_attempt_item,
                attempt_item
                | {
                    "id": ids["attempt_item_two"],
                    "question_version": ids["question_version_north_two"],
                    "position": 1,
                },
            )
            conn.execute(insert_answer, answer)
            conn.execute(insert_idempotency, idempotency)

            pin_fk = "fk_enrollment_pins_enrollment_in_tenant"
            reject(
                insert_pin,
                pin
                | {
                    "id": uuid4(),
                    "tenant": ids["south"],
                    "digest": _FRESH_4,
                },
                "23503",
                pin_fk,
            )
            reject(
                text(
                    "UPDATE enrollment_pins SET enrollment_id = :enrollment "
                    "WHERE id = :id"
                ),
                {"enrollment": ids["enrollment_south"], "id": ids["pin_north"]},
                "23503",
                pin_fk,
            )
            reject(
                insert_pin,
                pin | {"id": uuid4(), "digest": _FRESH_5},
                "23505",
                "uq_enrollment_pins_tenant_enrollment",
            )
            reject(
                insert_pin,
                {
                    "id": uuid4(),
                    "tenant": ids["south"],
                    "enrollment": ids["enrollment_south"],
                    "digest": _PIN_NORTH,
                },
                "23505",
                "uq_enrollment_pins_digest",
            )
            reject(
                insert_pin,
                pin | {"id": uuid4(), "digest": b"\x01" * 31},
                "23514",
                "ck_enrollment_pins_digest_length",
            )

            session_assignment_fk = "fk_access_sessions_assignment_in_tenant"
            reject(
                insert_session,
                session
                | {
                    "id": uuid4(),
                    "tenant": ids["south"],
                    "digest": _FRESH_4,
                },
                "23503",
                session_assignment_fk,
            )
            reject(
                insert_session,
                session | {"id": uuid4(), "assignment": uuid4(), "digest": _FRESH_5},
                "23503",
                session_assignment_fk,
            )
            reject(
                insert_session,
                session
                | {
                    "id": uuid4(),
                    "enrollment": ids["enrollment_south"],
                    "digest": _FRESH_6,
                },
                "23503",
                "fk_access_sessions_enrollment_in_tenant",
            )
            reject(
                insert_session,
                session
                | {
                    "id": uuid4(),
                    "student": ids["student_south"],
                    "digest": _FRESH_7,
                },
                "23503",
                "fk_access_sessions_student_in_tenant",
            )
            reject(
                insert_session,
                session | {"id": uuid4()},
                "23505",
                "uq_access_sessions_token_digest",
            )
            reject(
                insert_session,
                session | {"id": uuid4(), "digest": b"\x03" * 33},
                "23514",
                "ck_access_sessions_token_length",
            )

            attempts_assignment_fk = "fk_attempts_assignment_in_tenant"
            reject(
                insert_attempt,
                attempt | {"id": uuid4(), "attempt_no": 2, "tenant": ids["south"]},
                "23503",
                attempts_assignment_fk,
            )
            reject(
                insert_attempt,
                attempt | {"id": uuid4(), "attempt_no": 2, "assignment": uuid4()},
                "23503",
                attempts_assignment_fk,
            )
            reject(
                insert_attempt,
                attempt
                | {
                    "id": uuid4(),
                    "attempt_no": 2,
                    "enrollment": ids["enrollment_south"],
                },
                "23503",
                "fk_attempts_enrollment_in_tenant",
            )
            reject(
                insert_attempt,
                attempt
                | {
                    "id": uuid4(),
                    "attempt_no": 2,
                    "student": ids["student_south"],
                },
                "23503",
                "fk_attempts_student_in_tenant",
            )
            reject(
                insert_attempt,
                attempt | {"id": uuid4()},
                "23505",
                "uq_attempts_tenant_assignment_student_attempt",
            )
            reject(
                insert_attempt,
                attempt | {"id": uuid4(), "attempt_no": 0},
                "23514",
                "ck_attempts_attempt_no",
            )
            reject(
                insert_attempt,
                attempt | {"id": uuid4(), "attempt_no": 3, "status": "paused"},
                "23514",
                "ck_attempts_status",
            )
            reject(
                text("""
                    INSERT INTO attempts
                        (id, tenant_id, assignment_id, enrollment_id,
                         student_id, attempt_no, status, started_at,
                         deadline_at, last_seen_at)
                    VALUES
                        (gen_random_uuid(), :tenant, :assignment, :enrollment,
                         :student, 4, 'active', now(), now(), now())
                """),
                {
                    "tenant": ids["north"],
                    "assignment": ids["assignment_north"],
                    "enrollment": ids["enrollment_north"],
                    "student": ids["student_north"],
                },
                "23514",
                "ck_attempts_deadline",
            )

            attempt_item_fk = "fk_attempt_items_attempt_in_tenant"
            reject(
                insert_attempt_item,
                attempt_item | {"id": uuid4(), "attempt": uuid4(), "position": 2},
                "23503",
                attempt_item_fk,
            )
            reject(
                insert_attempt_item,
                attempt_item | {"id": uuid4(), "tenant": ids["south"], "position": 2},
                "23503",
                attempt_item_fk,
            )
            reject(
                insert_attempt_item,
                attempt_item
                | {
                    "id": uuid4(),
                    "question_version": ids["question_version_south"],
                    "position": 2,
                },
                "23503",
                "fk_attempt_items_question_version_in_tenant",
            )
            reject(
                insert_attempt_item,
                attempt_item
                | {
                    "id": uuid4(),
                    "question_version": ids["question_version_north_three"],
                    "position": 0,
                },
                "23505",
                "uq_attempt_items_tenant_attempt_position",
            )
            reject(
                insert_attempt_item,
                attempt_item
                | {
                    "id": uuid4(),
                    "question_version": ids["question_version_north"],
                    "position": 2,
                },
                "23505",
                "uq_attempt_items_tenant_attempt_question",
            )
            reject(
                insert_attempt_item,
                attempt_item | {"id": uuid4(), "position": -1},
                "23514",
                "ck_attempt_items_position",
            )
            reject(
                insert_attempt_item,
                attempt_item | {"id": uuid4(), "position": 2, "max_points": 0},
                "23514",
                "ck_attempt_items_max_points",
            )

            answers_fk = "fk_answers_attempt_item_in_tenant"
            reject(
                insert_answer,
                answer | {"id": uuid4(), "item": uuid4()},
                "23503",
                answers_fk,
            )
            reject(
                insert_answer,
                answer
                | {
                    "id": uuid4(),
                    "tenant": ids["south"],
                    "item": ids["attempt_item_two"],
                },
                "23503",
                answers_fk,
            )
            reject(
                insert_answer,
                answer | {"id": uuid4()},
                "23505",
                "uq_answers_attempt_item",
            )
            reject(
                insert_answer,
                answer | {"id": uuid4(), "revision": 0},
                "23514",
                "ck_answers_revision",
            )
            reject(
                insert_answer,
                answer | {"id": uuid4(), "response": '"plain text"'},
                "23514",
                "ck_answers_response_type",
            )

            reject(
                insert_idempotency,
                idempotency | {"id": uuid4()},
                "23505",
                "uq_idempotency_records_tenant_scope_key",
            )
            reject(
                insert_idempotency,
                idempotency | {"id": uuid4(), "key": "short"},
                "23514",
                "ck_idempotency_records_key_length",
            )
            reject(
                insert_idempotency,
                idempotency | {"id": uuid4(), "request_hash": "not-a-digest"},
                "23514",
                "ck_idempotency_records_request_hash",
            )
            reject(
                insert_idempotency,
                idempotency | {"id": uuid4(), "scope": "", "key": "key-87654321"},
                "23514",
                "ck_idempotency_records_scope_length",
            )

            assert (
                conn.execute(text("SELECT count(*) FROM enrollment_pins")).scalar_one()
                == 2
            )
            assert (
                conn.execute(text("SELECT count(*) FROM attempt_items")).scalar_one()
                == 2
            )
            assert conn.execute(text("SELECT count(*) FROM answers")).scalar_one() == 1
            conn.commit()

            command.downgrade(config, _BASE)
            tables = set(inspect(conn).get_table_names())
            assert set(_NEW_TABLES).isdisjoint(tables)
            assert digest() == preserved
            assert (
                conn.execute(text("SELECT count(*) FROM enrollments")).scalar_one() == 2
            )
            assert (
                conn.execute(text("SELECT count(*) FROM assignments")).scalar_one() == 1
            )
            assert (
                conn.execute(
                    text(
                        "SELECT count(*) FROM pg_constraint "
                        "WHERE conname = 'uq_enrollments_tenant_id'"
                    )
                ).scalar_one()
                == 0
            )
            assert (
                conn.execute(
                    text(
                        "SELECT count(*) FROM pg_constraint "
                        "WHERE conname = 'uq_assignments_tenant_id'"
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
            assert digest() == preserved
        finally:
            conn.rollback()
            with conn.begin():
                conn.exec_driver_sql(f"DROP SCHEMA {schema} CASCADE")
    engine.dispose()
