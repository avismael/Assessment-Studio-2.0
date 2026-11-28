from os import environ
from pathlib import Path
from uuid import uuid4

import pytest
from alembic import command
from alembic.config import Config
from sqlalchemy import create_engine, inspect, text
from sqlalchemy.exc import IntegrityError

_BASE = "0003_academic_groups"
_REVISION = "0004_roster"


def test_roster_tables_keep_students_and_enrollments_inside_one_tenant() -> None:
    url = environ.get("TEST_DATABASE_URL")
    if not url:
        pytest.skip("Set TEST_DATABASE_URL to a disposable PostgreSQL database")

    engine = create_engine(url, hide_parameters=True)
    schema = f"roster_test_{uuid4().hex}"
    config = Config(str(Path(__file__).resolve().parents[1] / "alembic.ini"))
    ids = {
        name: uuid4()
        for name in (
            "north",
            "south",
            "teacher",
            "subject_north",
            "subject_south",
            "group_north",
            "group_south",
            "student_north",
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
                        "(:north, 'north', 'Synthetic North'), (:south, 'south', 'Synthetic South')"
                    ),
                    ids,
                )
                conn.execute(
                    text(
                        "INSERT INTO users (id, email_normalized) VALUES (:teacher, 'staff@example.test')"
                    ),
                    ids,
                )
                for tenant, subject in (
                    ("north", "subject_north"),
                    ("south", "subject_south"),
                ):
                    conn.execute(
                        text(
                            "INSERT INTO subjects (id, tenant_id, code, name) "
                            "VALUES (:subject, :tenant, 'MATH', 'Mathematics')"
                        ),
                        {"subject": ids[subject], "tenant": ids[tenant]},
                    )
                for tenant, subject, group in (
                    ("north", "subject_north", "group_north"),
                    ("south", "subject_south", "group_south"),
                ):
                    conn.execute(
                        text(
                            "INSERT INTO groups "
                            "(id, tenant_id, subject_id, owner_user_id, school_year, grade, section) "
                            "VALUES (:group, :tenant, :subject, :teacher, 2026, '7', 'A')"
                        ),
                        {
                            "group": ids[group],
                            "tenant": ids[tenant],
                            "subject": ids[subject],
                            "teacher": ids["teacher"],
                        },
                    )
                conn.commit()
                command.upgrade(config, _REVISION)

                insert_student = text(
                    "INSERT INTO students (id, tenant_id, external_id, first_name, last_name) "
                    "VALUES (:student, :tenant, :external, 'Ana', 'Lopez')"
                )
                conn.execute(
                    insert_student,
                    {
                        "student": ids["student_north"],
                        "tenant": ids["north"],
                        "external": "00123",
                    },
                )
                with pytest.raises(IntegrityError) as duplicate:
                    with conn.begin_nested():
                        conn.execute(
                            insert_student,
                            {
                                "student": uuid4(),
                                "tenant": ids["north"],
                                "external": "00123",
                            },
                        )
                assert (
                    duplicate.value.orig.diag.constraint_name
                    == "uq_students_tenant_external"
                )
                conn.execute(
                    insert_student,
                    {"student": uuid4(), "tenant": ids["south"], "external": "00123"},
                )

                insert_enrollment = text(
                    "INSERT INTO enrollments (id, tenant_id, group_id, student_id) "
                    "VALUES (:id, :tenant, :group, :student)"
                )
                conn.execute(
                    insert_enrollment,
                    {
                        "id": uuid4(),
                        "tenant": ids["north"],
                        "group": ids["group_north"],
                        "student": ids["student_north"],
                    },
                )
                with pytest.raises(IntegrityError) as cross_group:
                    with conn.begin_nested():
                        conn.execute(
                            insert_enrollment,
                            {
                                "id": uuid4(),
                                "tenant": ids["north"],
                                "group": ids["group_south"],
                                "student": ids["student_north"],
                            },
                        )
                assert (
                    cross_group.value.orig.diag.constraint_name
                    == "fk_enrollments_group_in_tenant"
                )
                with pytest.raises(IntegrityError) as duplicate_enrollment:
                    with conn.begin_nested():
                        conn.execute(
                            insert_enrollment,
                            {
                                "id": uuid4(),
                                "tenant": ids["north"],
                                "group": ids["group_north"],
                                "student": ids["student_north"],
                            },
                        )
                assert (
                    duplicate_enrollment.value.orig.diag.constraint_name
                    == "uq_enrollments_group_student"
                )
                assert conn.execute(
                    text("SELECT external_id FROM students WHERE tenant_id = :tenant"),
                    {"tenant": ids["north"]},
                ).scalars().all() == ["00123"]
                conn.commit()

                command.downgrade(config, _BASE)
                assert {"students", "enrollments"}.isdisjoint(
                    inspect(conn).get_table_names()
                )
                assert (
                    conn.execute(text("SELECT count(*) FROM groups")).scalar_one() == 2
                )
                assert (
                    conn.execute(text("SELECT count(*) FROM subjects")).scalar_one()
                    == 2
                )
            finally:
                conn.rollback()
                with conn.begin():
                    conn.exec_driver_sql(f"DROP SCHEMA {schema} CASCADE")
    finally:
        engine.dispose()
