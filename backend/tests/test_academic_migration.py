from hashlib import sha256
from os import environ
from pathlib import Path
from uuid import uuid4

import pytest
from alembic import command
from alembic.config import Config
from sqlalchemy import create_engine, inspect, text
from sqlalchemy.exc import IntegrityError

_BASE = "0002_staff_access"
_REVISION = "0003_academic_groups"


def test_academic_groups_keep_subject_links_inside_one_tenant() -> None:
    url = environ.get("TEST_DATABASE_URL")
    if not url:
        pytest.skip("Set TEST_DATABASE_URL to a disposable PostgreSQL database")

    engine = create_engine(url, hide_parameters=True)
    schema = f"groups_test_{uuid4().hex}"
    config = Config(str(Path(__file__).resolve().parents[1] / "alembic.ini"))
    ids = {
        name: uuid4()
        for name in ("north", "south", "teacher", "math_north", "math_south", "group")
    }
    create_group = text(
        "INSERT INTO groups (id, tenant_id, subject_id, owner_user_id, school_year, grade, section) "
        "VALUES (:group, :north, :math_north, :teacher, 2026, '7', 'A')"
    )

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
                conn.commit()
                command.upgrade(config, _REVISION)
                insert_subject = text(
                    "INSERT INTO subjects (id, tenant_id, code, name) "
                    "VALUES (:subject, :tenant, 'MATH', 'Mathematics')"
                )
                conn.execute(
                    insert_subject,
                    {"subject": ids["math_north"], "tenant": ids["north"]},
                )
                conn.execute(
                    insert_subject,
                    {"subject": ids["math_south"], "tenant": ids["south"]},
                )
                conn.execute(create_group, ids)

                def rows_digest():
                    tables = (
                        "tenants",
                        "users",
                        "memberships",
                        "staff_sessions",
                        "staff_login_limits",
                        "subjects",
                        "groups",
                    )
                    rows = [
                        conn.exec_driver_sql(
                            f"SELECT to_jsonb(t)::text FROM {table} AS t ORDER BY 1"
                        )
                        .scalars()
                        .all()
                        for table in tables
                    ]
                    return sha256(repr(rows).encode()).hexdigest()

                def reject(sql, args, state, constraint):
                    before = rows_digest()
                    with pytest.raises(IntegrityError) as failure, conn.begin_nested():
                        conn.execute(sql, args)
                    assert failure.value.orig.sqlstate == state
                    assert failure.value.orig.diag.constraint_name == constraint
                    assert rows_digest() == before

                subject_fk = "fk_groups_subject_in_tenant"
                reject(
                    create_group,
                    ids | {"group": uuid4(), "math_north": ids["math_south"]},
                    "23503",
                    subject_fk,
                )
                for field, value in (
                    ("subject_id", ids["math_south"]),
                    ("tenant_id", ids["south"]),
                ):
                    reject(
                        text(f"UPDATE groups SET {field} = :value WHERE id = :group"),
                        {"value": value, "group": ids["group"]},
                        "23503",
                        subject_fk,
                    )
                reject(
                    insert_subject,
                    {"subject": uuid4(), "tenant": ids["north"]},
                    "23505",
                    "uq_subjects_tenant_code",
                )
                assert conn.execute(text("SELECT id FROM groups")).scalars().all() == [
                    ids["group"]
                ]
                assert (
                    conn.execute(text("SELECT count(*) FROM subjects")).scalar_one()
                    == 2
                )
                conn.commit()

                command.downgrade(config, _BASE)
                assert {"groups", "subjects"}.isdisjoint(
                    inspect(conn).get_table_names()
                )
                assert conn.execute(text("SELECT id FROM users")).scalars().all() == [
                    ids["teacher"]
                ]
                assert (
                    conn.execute(text("SELECT count(*) FROM tenants")).scalar_one() == 2
                )
            finally:
                conn.rollback()
                with conn.begin():
                    conn.exec_driver_sql(f"DROP SCHEMA {schema} CASCADE")
    finally:
        engine.dispose()
