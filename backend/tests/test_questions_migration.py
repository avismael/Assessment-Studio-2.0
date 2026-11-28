from hashlib import sha256
from os import environ
from pathlib import Path
from uuid import uuid4

import pytest
from alembic import command
from alembic.config import Config
from sqlalchemy import create_engine, inspect, text
from sqlalchemy.exc import IntegrityError

_BASE = "0007_invitations"
_REVISION = "0008_questions"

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
)


def test_questions_and_versions_are_scoped_unique_and_reversible() -> None:
    url = environ.get("TEST_DATABASE_URL")
    if not url:
        pytest.skip("Set TEST_DATABASE_URL to a disposable PostgreSQL database")

    engine = create_engine(url, hide_parameters=True)
    schema = f"questions_test_{uuid4().hex}"
    config = Config(str(Path(__file__).resolve().parents[1] / "alembic.ini"))
    ids = {
        name: uuid4()
        for name in (
            "north",
            "south",
            "owner",
            "south_owner",
            "math_north",
            "science_north",
            "math_south",
            "question",
            "south_question",
            "other",
            "version",
        )
    }

    insert_question = text(
        "INSERT INTO questions (id, tenant_id, subject_id, owner_user_id) "
        "VALUES (:question, :tenant, :subject, :owner)"
    )
    insert_version = text("""
        INSERT INTO question_versions
            (id, tenant_id, question_id, version, type, stem, body, answer_key,
             points, bloom, difficulty, tags)
        VALUES
            (:id, :tenant, :question, :version, :type, :stem, CAST(:body AS jsonb),
             CAST(:answer_key AS jsonb), :points, :bloom, :difficulty,
             CAST(:tags AS jsonb))
    """)
    question = {
        "question": ids["question"],
        "tenant": ids["north"],
        "subject": ids["math_north"],
        "owner": ids["owner"],
    }
    version = {
        "id": ids["version"],
        "tenant": ids["north"],
        "question": ids["question"],
        "version": 1,
        "type": "single_choice",
        "stem": "¿Cuál es la respuesta?",
        "body": '{"options": [{"id": "a", "text": "Uno"}, {"id": "b", "text": "Dos"}]}',
        "answer_key": '{"correct": "a"}',
        "points": 2,
        "bloom": "apply",
        "difficulty": 3,
        "tags": '["algebra"]',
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
                        "(:south_owner, 'south@example.test')"
                    ),
                    ids,
                )
                conn.execute(
                    text(
                        "INSERT INTO subjects (id, tenant_id, code, name) VALUES "
                        "(:math_north, :north, 'MATH', 'Mathematics'), "
                        "(:science_north, :north, 'SCI', 'Science'), "
                        "(:math_south, :south, 'MATH', 'Mathematics')"
                    ),
                    ids,
                )
                conn.commit()
                preserved = base_digest()

                command.upgrade(config, _REVISION)
                tables = inspect(conn).get_table_names()
                assert {"questions", "question_versions"} <= set(tables)
                assert base_digest() == preserved
                assert (
                    conn.exec_driver_sql("SELECT count(*) FROM questions").scalar_one()
                    == 0
                )

                def reject(sql, args, state, constraint) -> None:
                    with pytest.raises(IntegrityError) as failure, conn.begin_nested():
                        conn.execute(sql, args)
                    assert failure.value.orig.sqlstate == state
                    assert failure.value.orig.diag.constraint_name == constraint

                conn.execute(insert_question, question)
                conn.execute(insert_version, version)
                conn.execute(
                    insert_version,
                    version
                    | {"id": uuid4(), "version": 2, "answer_key": '{"correct": "b"}'},
                )
                conn.execute(
                    insert_question,
                    question
                    | {
                        "question": ids["south_question"],
                        "tenant": ids["south"],
                        "subject": ids["math_south"],
                        "owner": ids["south_owner"],
                    },
                )
                conn.execute(
                    insert_version,
                    version
                    | {
                        "id": uuid4(),
                        "tenant": ids["south"],
                        "question": ids["south_question"],
                        "version": 1,
                    },
                )

                question_fk = "fk_questions_subject_in_tenant"
                reject(
                    insert_question,
                    question | {"question": ids["other"], "subject": ids["math_south"]},
                    "23503",
                    question_fk,
                )
                reject(
                    text("UPDATE questions SET subject_id = :subject WHERE id = :id"),
                    {"subject": ids["math_south"], "id": ids["question"]},
                    "23503",
                    question_fk,
                )
                reject(
                    insert_question,
                    question | {"question": uuid4(), "subject": uuid4()},
                    "23503",
                    question_fk,
                )

                version_fk = "fk_question_versions_question_in_tenant"
                reject(
                    insert_version,
                    version | {"id": uuid4(), "question": uuid4(), "version": 3},
                    "23503",
                    version_fk,
                )
                reject(
                    text(
                        "INSERT INTO question_versions "
                        "(id, tenant_id, question_id, version, type, stem, body, "
                        "answer_key, points, bloom, difficulty, tags) "
                        "VALUES (gen_random_uuid(), :tenant, :question, 3, "
                        "'true_false', 'x', '{}', '{}', 1, 'apply', 3, '[]')"
                    ),
                    {"tenant": ids["south"], "question": ids["question"]},
                    "23503",
                    version_fk,
                )
                reject(
                    insert_version,
                    version | {"id": uuid4(), "version": 1},
                    "23505",
                    "uq_question_versions_tenant_question_version",
                )
                for field, value, constraint in (
                    ("type", "open_question", "ck_question_versions_type"),
                    ("points", 0, "ck_question_versions_points"),
                    ("points", -1, "ck_question_versions_points"),
                    ("points", "100.01", "ck_question_versions_points"),
                    ("bloom", "Remember", "ck_question_versions_bloom"),
                    ("difficulty", 0, "ck_question_versions_difficulty"),
                    ("difficulty", 6, "ck_question_versions_difficulty"),
                    ("body", "[1]", "ck_question_versions_body"),
                    ("answer_key", "[]", "ck_question_versions_answer_key"),
                    ("tags", "{}", "ck_question_versions_tags"),
                ):
                    reject(
                        insert_version,
                        version | {"id": uuid4(), "version": 4, field: value},
                        "23514",
                        constraint,
                    )
                reject(
                    insert_version,
                    version | {"id": uuid4(), "version": 0},
                    "23514",
                    "ck_question_versions_version",
                )
                assert (
                    conn.execute(
                        text("SELECT count(*) FROM question_versions")
                    ).scalar_one()
                    == 3
                )
                assert (
                    conn.scalar(
                        text(
                            "SELECT count(DISTINCT (tenant_id, question_id, version)) "
                            "FROM question_versions"
                        )
                    )
                    == 3
                )
                conn.commit()

                command.downgrade(config, _BASE)
                tables = inspect(conn).get_table_names()
                assert {"questions", "question_versions"}.isdisjoint(tables)
                assert base_digest() == preserved

                command.upgrade(config, _REVISION)
                assert (
                    conn.execute(text("SELECT count(*) FROM questions")).scalar_one()
                    == 0
                )
                assert (
                    conn.execute(
                        text("SELECT count(*) FROM question_versions")
                    ).scalar_one()
                    == 0
                )
                assert base_digest() == preserved
            finally:
                conn.rollback()
                with conn.begin():
                    conn.exec_driver_sql(f"DROP SCHEMA {schema} CASCADE")
    finally:
        engine.dispose()
