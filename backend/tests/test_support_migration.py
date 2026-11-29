from hashlib import sha256
from os import environ
from pathlib import Path
from uuid import uuid4

import pytest
from alembic import command
from alembic.config import Config
from sqlalchemy import create_engine, inspect, text
from sqlalchemy.exc import IntegrityError

_BASE = "0011_grading"
_REVISION = "0012_support"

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
)

_UNCHANGED_TABLES = tuple(table for table in _BASE_TABLES if table != "attempts")
_NEW_TABLES = (
    "attempt_events",
    "incidents",
    "attempt_messages",
    "attempt_commands",
    "assignment_sequences",
)
_NEW_ATTEMPT_COLUMNS = {
    "paused_at",
    "paused_seconds",
    "extra_attempts",
    "last_sequence",
}


def _digest(conn, tables: tuple[str, ...]) -> str:
    rows = [
        conn.exec_driver_sql(f"SELECT to_jsonb(t)::text FROM {table} AS t ORDER BY 1")
        .scalars()
        .all()
        for table in tables
    ]
    return sha256(repr(rows).encode()).hexdigest()


def _attempt_digest(conn) -> str:
    rows = (
        conn.exec_driver_sql(
            """
            SELECT to_jsonb(t)::text FROM (
                SELECT id, tenant_id, assignment_id, enrollment_id, student_id,
                       attempt_no, status, started_at, deadline_at, submitted_at,
                       last_seen_at, created_at, earned_points, max_points,
                       score, graded_at
                FROM attempts
            ) AS t
            ORDER BY 1
            """
        )
        .scalars()
        .all()
    )
    return sha256(repr(rows).encode()).hexdigest()


def _reject(conn, sql: str, params: dict, code: str, constraint: str) -> None:
    savepoint = conn.begin_nested()
    try:
        conn.execute(text(sql), params)
    except IntegrityError as error:
        savepoint.rollback()
        assert error.orig.sqlstate == code, error.orig
        assert constraint in str(error.orig), error.orig
        return
    savepoint.rollback()
    raise AssertionError(f"expected {code} on {constraint}")


def test_support_migration_is_scoped_and_reversible() -> None:
    url = environ.get("TEST_DATABASE_URL")
    if not url:
        pytest.skip("Set TEST_DATABASE_URL to a disposable PostgreSQL database")

    engine = create_engine(url, hide_parameters=True)
    schema = f"support_migration_{uuid4().hex}"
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
            "event_one",
            "event_two",
            "message_one",
            "command_one",
            "incident_open",
            "incident_resolved",
        )
    }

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
                    "INSERT INTO enrollments "
                    "(id, tenant_id, group_id, student_id) VALUES "
                    "(:enrollment_north, :north, :group_north, :student_north), "
                    "(:enrollment_south, :south, :group_south, :student_south)"
                ),
                ids,
            )
            conn.execute(
                text(
                    "INSERT INTO questions "
                    "(id, tenant_id, subject_id, owner_user_id) VALUES "
                    "(:question_north, :north, :math_north, :owner), "
                    "(:question_south, :south, :math_south, :south_owner)"
                ),
                ids,
            )
            conn.execute(
                text(
                    "INSERT INTO question_versions "
                    "(id, tenant_id, question_id, version, type, stem, body, "
                    "answer_key, points, bloom, difficulty, tags) VALUES "
                    "(:version_north, :north, :question_north, 1, 'true_false', "
                    "'Synthetic', '{}', '{\"correct\": true}', 2.50, 'apply', 3, "
                    "'[]'), "
                    "(:version_south, :south, :question_south, 1, 'true_false', "
                    "'Synthetic', '{}', '{\"correct\": true}', 2.50, 'apply', 3, "
                    "'[]')"
                ),
                ids,
            )
            conn.execute(
                text(
                    "INSERT INTO assessments "
                    "(id, tenant_id, subject_id, owner_user_id, name) VALUES "
                    "(:assessment_north, :north, :math_north, :owner, 'Synthetic'), "
                    "(:assessment_south, :south, :math_south, :south_owner, "
                    "'Synthetic')"
                ),
                ids,
            )
            conn.execute(
                text(
                    "INSERT INTO exam_versions "
                    "(id, tenant_id, assessment_id, version, status, blueprint, "
                    "feedback_policy, published_at) VALUES "
                    "(:exam_north, :north, :assessment_north, 1, 'draft', "
                    "'{}', '{\"show_score\": true}', NULL), "
                    "(:exam_south, :south, :assessment_south, 1, 'draft', "
                    "'{}', '{\"show_score\": true}', NULL)"
                ),
                ids,
            )
            conn.execute(
                text(
                    "INSERT INTO version_items "
                    "(id, tenant_id, exam_version_id, question_version_id, "
                    "position, max_points) VALUES "
                    "(:item_north, :north, :exam_north, :version_north, 0, 2.00), "
                    "(:item_south, :south, :exam_south, :version_south, 0, 2.00)"
                ),
                ids,
            )
            conn.execute(
                text(
                    "UPDATE exam_versions SET status = 'published', "
                    "published_at = now()"
                )
            )
            conn.execute(
                text(
                    "INSERT INTO assignments "
                    "(id, tenant_id, group_id, exam_version_id, code, starts_at, "
                    "ends_at, duration_seconds, max_attempts, policy) VALUES "
                    "(:assignment_north, :north, :group_north, :exam_north, "
                    "'CODE1234', now() - interval '5 minutes', "
                    "now() + interval '2 hours', 3600, 2, "
                    '\'{"order": "fixed", "feedback": "score"}\'), '
                    "(:assignment_south, :south, :group_south, :exam_south, "
                    "'CODE1235', now() - interval '5 minutes', "
                    "now() + interval '2 hours', 3600, 2, "
                    '\'{"order": "fixed", "feedback": "score"}\')'
                ),
                ids,
            )
            conn.execute(
                text(
                    "INSERT INTO attempts "
                    "(id, tenant_id, assignment_id, enrollment_id, student_id, "
                    "attempt_no, status, started_at, deadline_at, last_seen_at) "
                    "VALUES "
                    "(:attempt_north, :north, :assignment_north, "
                    ":enrollment_north, :student_north, 1, 'active', "
                    "now() - interval '5 minutes', now() + interval '1 hour', "
                    "now()), "
                    "(:attempt_south, :south, :assignment_south, "
                    ":enrollment_south, :student_south, 1, 'active', "
                    "now() - interval '5 minutes', now() + interval '1 hour', "
                    "now())"
                ),
                ids,
            )
            conn.execute(
                text(
                    "INSERT INTO attempt_items "
                    "(id, tenant_id, attempt_id, question_version_id, position, "
                    "max_points) VALUES "
                    "(:attempt_item_north, :north, :attempt_north, "
                    ":version_north, 0, 2.00), "
                    "(:attempt_item_south, :south, :attempt_south, "
                    ":version_south, 0, 2.00)"
                ),
                ids,
            )
            conn.execute(
                text(
                    "INSERT INTO answers "
                    "(id, tenant_id, attempt_item_id, response, revision, "
                    "server_received_at, updated_at) VALUES "
                    "(:answer_north, :north, :attempt_item_north, "
                    "'{\"value\": true}', 1, now(), now()), "
                    "(:answer_south, :south, :attempt_item_south, "
                    "'{\"value\": true}', 1, now(), now())"
                ),
                ids,
            )
            conn.commit()

            preserved = _digest(conn, _BASE_TABLES)
            preserved_unchanged = _digest(conn, _UNCHANGED_TABLES)
            preserved_attempts = _attempt_digest(conn)

            command.upgrade(config, _REVISION)
            tables = set(inspect(conn).get_table_names())
            assert set(_NEW_TABLES) <= tables
            assert _digest(conn, _UNCHANGED_TABLES) == preserved_unchanged
            assert _attempt_digest(conn) == preserved_attempts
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
                "ix_attempt_events_tenant_attempt_received",
                "uq_incidents_open",
                "ix_incidents_tenant_attempt_state",
                "ix_attempt_messages_tenant_attempt_created",
                "ix_attempt_commands_tenant_attempt_created",
            } <= indexes

            event_sql = (
                "INSERT INTO attempt_events "
                "(id, tenant_id, attempt_id, event_uuid, type, occurred_at, "
                "payload) VALUES "
                "(:id, :tenant, :attempt, :event, :type, now(), :payload)"
            )
            conn.execute(
                text(event_sql),
                {
                    "id": uuid4(),
                    "tenant": ids["north"],
                    "attempt": ids["attempt_north"],
                    "event": ids["event_one"],
                    "type": "visibility_hidden",
                    "payload": "{}",
                },
            )
            _reject(
                conn,
                event_sql,
                {
                    "id": uuid4(),
                    "tenant": ids["north"],
                    "attempt": ids["attempt_north"],
                    "event": ids["event_one"],
                    "type": "visibility_hidden",
                    "payload": "{}",
                },
                "23505",
                "uq_attempt_events_tenant_attempt_event",
            )
            _reject(
                conn,
                event_sql,
                {
                    "id": uuid4(),
                    "tenant": ids["north"],
                    "attempt": ids["attempt_north"],
                    "event": ids["event_two"],
                    "type": "visibility_hidden",
                    "payload": "[]",
                },
                "23514",
                "ck_attempt_events_payload",
            )
            _reject(
                conn,
                event_sql,
                {
                    "id": uuid4(),
                    "tenant": ids["north"],
                    "attempt": ids["attempt_north"],
                    "event": uuid4(),
                    "type": " ",
                    "payload": "{}",
                },
                "23514",
                "ck_attempt_events_type",
            )
            _reject(
                conn,
                event_sql,
                {
                    "id": uuid4(),
                    "tenant": ids["south"],
                    "attempt": ids["attempt_north"],
                    "event": uuid4(),
                    "type": "visibility_hidden",
                    "payload": "{}",
                },
                "23503",
                "fk_attempt_events_attempt_in_tenant",
            )

            incident_sql = (
                "INSERT INTO incidents "
                "(id, tenant_id, attempt_id, kind, severity, first_occurred_at, "
                "last_occurred_at, occurrences, state) VALUES "
                "(:id, :tenant, :attempt, :kind, :severity, now(), now(), "
                ":occurrences, :state)"
            )
            conn.execute(
                text(incident_sql),
                {
                    "id": ids["incident_open"],
                    "tenant": ids["north"],
                    "attempt": ids["attempt_north"],
                    "kind": "focus_lost",
                    "severity": "notice",
                    "occurrences": 1,
                    "state": "open",
                },
            )
            _reject(
                conn,
                incident_sql,
                {
                    "id": uuid4(),
                    "tenant": ids["north"],
                    "attempt": ids["attempt_north"],
                    "kind": "focus_lost",
                    "severity": "notice",
                    "occurrences": 1,
                    "state": "open",
                },
                "23505",
                "uq_incidents_open",
            )
            _reject(
                conn,
                incident_sql,
                {
                    "id": uuid4(),
                    "tenant": ids["north"],
                    "attempt": ids["attempt_north"],
                    "kind": "camera_issue",
                    "severity": "panic",
                    "occurrences": 1,
                    "state": "open",
                },
                "23514",
                "ck_incidents_severity",
            )
            _reject(
                conn,
                incident_sql,
                {
                    "id": uuid4(),
                    "tenant": ids["north"],
                    "attempt": ids["attempt_north"],
                    "kind": "camera_issue",
                    "severity": "notice",
                    "occurrences": 0,
                    "state": "open",
                },
                "23514",
                "ck_incidents_occurrences",
            )
            _reject(
                conn,
                incident_sql,
                {
                    "id": uuid4(),
                    "tenant": ids["north"],
                    "attempt": ids["attempt_north"],
                    "kind": "camera_issue",
                    "severity": "notice",
                    "occurrences": 1,
                    "state": "snoozed",
                },
                "23514",
                "ck_incidents_state",
            )
            conn.execute(
                text("""
                    UPDATE incidents
                    SET state = 'resolved', resolved_by = :owner,
                        resolved_at = now(), resolution_note = 'Synthetic'
                    WHERE id = :incident
                """),
                {
                    "owner": ids["owner"],
                    "incident": ids["incident_open"],
                },
            )
            conn.execute(
                text(incident_sql),
                {
                    "id": ids["incident_resolved"],
                    "tenant": ids["north"],
                    "attempt": ids["attempt_north"],
                    "kind": "focus_lost",
                    "severity": "notice",
                    "occurrences": 1,
                    "state": "open",
                },
            )

            message_sql = (
                "INSERT INTO attempt_messages "
                "(id, tenant_id, attempt_id, author_user_id, body) VALUES "
                "(:id, :tenant, :attempt, :actor, :body)"
            )
            conn.execute(
                text(message_sql),
                {
                    "id": ids["message_one"],
                    "tenant": ids["north"],
                    "attempt": ids["attempt_north"],
                    "actor": ids["owner"],
                    "body": "Synthetic message",
                },
            )
            _reject(
                conn,
                message_sql,
                {
                    "id": uuid4(),
                    "tenant": ids["north"],
                    "attempt": ids["attempt_north"],
                    "actor": ids["owner"],
                    "body": " ",
                },
                "23514",
                "ck_attempt_messages_body",
            )

            command_sql = (
                "INSERT INTO attempt_commands "
                "(id, tenant_id, attempt_id, kind, motive, payload, "
                "actor_user_id, status, result, idempotency_key, request_hash) "
                "VALUES (:id, :tenant, :attempt, 'pause', 'Synthetic motive', "
                "'{}', :actor, 'applied', '{}', :key, :hash)"
            )
            conn.execute(
                text(command_sql),
                {
                    "id": ids["command_one"],
                    "tenant": ids["north"],
                    "attempt": ids["attempt_north"],
                    "actor": ids["owner"],
                    "key": "key-12345678",
                    "hash": sha256(b"request").hexdigest(),
                },
            )
            _reject(
                conn,
                command_sql,
                {
                    "id": uuid4(),
                    "tenant": ids["north"],
                    "attempt": ids["attempt_north"],
                    "actor": ids["owner"],
                    "key": "key-12345678",
                    "hash": sha256(b"other").hexdigest(),
                },
                "23505",
                "uq_attempt_commands_tenant_key",
            )
            _reject(
                conn,
                command_sql,
                {
                    "id": uuid4(),
                    "tenant": ids["north"],
                    "attempt": ids["attempt_north"],
                    "actor": ids["owner"],
                    "key": "key-87654321",
                    "hash": "not-a-hash",
                },
                "23514",
                "ck_attempt_commands_request_hash",
            )

            sequence_sql = (
                "INSERT INTO assignment_sequences "
                "(tenant_id, assignment_id, last_sequence) "
                "VALUES (:tenant, :assignment, :sequence)"
            )
            conn.execute(
                text(sequence_sql),
                {
                    "tenant": ids["north"],
                    "assignment": ids["assignment_north"],
                    "sequence": 3,
                },
            )
            _reject(
                conn,
                sequence_sql,
                {
                    "tenant": ids["north"],
                    "assignment": ids["assignment_north"],
                    "sequence": -1,
                },
                "23514",
                "ck_assignment_sequences_last_sequence",
            )
            _reject(
                conn,
                sequence_sql,
                {
                    "tenant": ids["south"],
                    "assignment": ids["assignment_north"],
                    "sequence": 1,
                },
                "23503",
                "fk_assignment_sequences_assignment_in_tenant",
            )
            _reject(
                conn,
                "UPDATE attempts SET paused_seconds = -1 WHERE id = :attempt",
                {"attempt": ids["attempt_north"]},
                "23514",
                "ck_attempts_paused_seconds",
            )
            conn.commit()

            command.downgrade(config, _BASE)
            tables = set(inspect(conn).get_table_names())
            assert set(_NEW_TABLES).isdisjoint(tables)
            columns = {
                column["name"] for column in inspect(conn).get_columns("attempts")
            }
            assert _NEW_ATTEMPT_COLUMNS.isdisjoint(columns)
            assert _digest(conn, _BASE_TABLES) == preserved
            assert _attempt_digest(conn) == preserved_attempts

            command.upgrade(config, _REVISION)
            tables = set(inspect(conn).get_table_names())
            assert set(_NEW_TABLES) <= tables
        finally:
            conn.rollback()
            with engine.begin() as admin:
                admin.exec_driver_sql(f"DROP SCHEMA {schema} CASCADE")
    engine.dispose()
