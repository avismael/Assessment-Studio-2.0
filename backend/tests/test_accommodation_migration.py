from os import environ
from pathlib import Path
from uuid import uuid4

import pytest
from alembic import command
from alembic.config import Config
from sqlalchemy import create_engine, inspect, text
from sqlalchemy.exc import IntegrityError

_BASE = "0004_roster"
_REVISION = "0005_accommodations"


def test_accommodation_is_an_object_and_survives_downgrade() -> None:
    url = environ.get("TEST_DATABASE_URL")
    if not url:
        pytest.skip("Set TEST_DATABASE_URL to a disposable PostgreSQL database")

    engine = create_engine(url, hide_parameters=True)
    schema = f"accommodation_test_{uuid4().hex}"
    config = Config(str(Path(__file__).resolve().parents[1] / "alembic.ini"))
    ids = {
        name: uuid4()
        for name in ("tenant", "teacher", "subject", "group", "student", "enrollment")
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
                        "INSERT INTO tenants (id, slug, name) VALUES (:tenant, 'north', 'North')"
                    ),
                    ids,
                )
                conn.execute(
                    text(
                        "INSERT INTO users (id, email_normalized) VALUES (:teacher, 'staff@example.test')"
                    ),
                    ids,
                )
                conn.execute(
                    text(
                        "INSERT INTO subjects (id, tenant_id, code, name) "
                        "VALUES (:subject, :tenant, 'MATH', 'Mathematics')"
                    ),
                    ids,
                )
                conn.execute(
                    text(
                        "INSERT INTO groups "
                        "(id, tenant_id, subject_id, owner_user_id, school_year, grade, section) "
                        "VALUES (:group, :tenant, :subject, :teacher, 2026, '7', 'A')"
                    ),
                    ids,
                )
                conn.execute(
                    text(
                        "INSERT INTO students (id, tenant_id, external_id, first_name, last_name) "
                        "VALUES (:student, :tenant, '00123', 'Ana', 'Lopez')"
                    ),
                    ids,
                )
                conn.execute(
                    text(
                        "INSERT INTO enrollments (id, tenant_id, group_id, student_id) "
                        "VALUES (:enrollment, :tenant, :group, :student)"
                    ),
                    ids,
                )
                conn.commit()
                command.upgrade(config, _REVISION)

                assert (
                    conn.execute(
                        text("SELECT accommodation::text FROM enrollments")
                    ).scalar_one()
                    == "{}"
                )
                conn.execute(
                    text(
                        "UPDATE enrollments SET accommodation = "
                        "CAST(:accommodation AS jsonb)"
                    ),
                    {"accommodation": ('{"extra_time_percent":25,"read_aloud":true}')},
                )
                with pytest.raises(IntegrityError) as invalid:
                    with conn.begin_nested():
                        conn.execute(
                            text("UPDATE enrollments SET accommodation = '[]'::jsonb")
                        )
                assert invalid.value.orig.diag.constraint_name == (
                    "ck_enrollments_accommodation_object"
                )
                assert (
                    conn.execute(
                        text(
                            "SELECT accommodation->>'extra_time_percent' FROM enrollments"
                        )
                    ).scalar_one()
                    == "25"
                )
                conn.commit()

                command.downgrade(config, _BASE)
                assert "accommodation" not in {
                    column["name"]
                    for column in inspect(conn).get_columns("enrollments")
                }
                assert (
                    conn.execute(text("SELECT count(*) FROM enrollments")).scalar_one()
                    == 1
                )
            finally:
                conn.rollback()
                with conn.begin():
                    conn.exec_driver_sql(f"DROP SCHEMA {schema} CASCADE")
    finally:
        engine.dispose()
