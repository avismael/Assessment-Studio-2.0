from hashlib import sha256
from os import environ
from pathlib import Path
from uuid import uuid4

import pytest
from alembic import command
from alembic.config import Config
from sqlalchemy import create_engine, inspect, text
from sqlalchemy.exc import IntegrityError

_BASE = "0005_accommodations"
_REVISION = "0006_curriculum"

_CURRICULUM_TABLES = {
    "curriculum_versions",
    "curriculum_units",
    "curriculum_objectives",
    "curriculum_indicators",
}


def test_curriculum_catalog_is_tenant_scoped_and_reversible() -> None:
    url = environ.get("TEST_DATABASE_URL")
    if not url:
        pytest.skip("Set TEST_DATABASE_URL to a disposable PostgreSQL database")

    engine = create_engine(url, hide_parameters=True)
    schema = f"curriculum_test_{uuid4().hex}"
    config = Config(str(Path(__file__).resolve().parents[1] / "alembic.ini"))
    ids = {
        name: uuid4()
        for name in (
            "north",
            "south",
            "teacher",
            "math_north",
            "math_south",
            "group",
            "student",
            "enrollment",
            "version",
            "south_version",
            "unit",
            "objective",
            "indicator",
        )
    }

    insert_version = text(
        "INSERT INTO curriculum_versions (id, tenant_id, subject_id, label, version) "
        "VALUES (:version, :tenant, :subject, :label, :number)"
    )
    insert_unit = text(
        "INSERT INTO curriculum_units (id, tenant_id, version_id, code, name, position) "
        "VALUES (:unit, :tenant, :version, :code, :name, :position)"
    )
    insert_objective = text(
        "INSERT INTO curriculum_objectives (id, tenant_id, unit_id, statement, position) "
        "VALUES (:objective, :tenant, :unit, :statement, :position)"
    )
    insert_indicator = text(
        "INSERT INTO curriculum_indicators (id, tenant_id, objective_id, statement, position) "
        "VALUES (:indicator, :tenant, :objective, :statement, :position)"
    )

    try:
        with engine.connect() as conn:
            with conn.begin():
                conn.exec_driver_sql(f"CREATE SCHEMA {schema}")
                conn.exec_driver_sql(f"SET search_path TO {schema}")
            try:
                config.attributes["connection"] = conn
                command.upgrade(config, _BASE)

                def base_digest() -> str:
                    tables = (
                        "tenants",
                        "users",
                        "memberships",
                        "staff_sessions",
                        "staff_login_limits",
                        "subjects",
                        "groups",
                        "students",
                        "enrollments",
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
                        "INSERT INTO users (id, email_normalized) "
                        "VALUES (:teacher, 'staff@example.test')"
                    ),
                    ids,
                )
                for key, tenant in (("math_north", "north"), ("math_south", "south")):
                    conn.execute(
                        text(
                            "INSERT INTO subjects (id, tenant_id, code, name) "
                            "VALUES (:subject, :tenant, 'MATH', 'Mathematics')"
                        ),
                        {**ids, "subject": ids[key], "tenant": ids[tenant]},
                    )
                conn.execute(
                    text(
                        "INSERT INTO groups "
                        "(id, tenant_id, subject_id, owner_user_id, school_year, grade, section) "
                        "VALUES (:group, :north, :math_north, :teacher, 2026, '7', 'A')"
                    ),
                    ids,
                )
                conn.execute(
                    text(
                        "INSERT INTO students "
                        "(id, tenant_id, external_id, first_name, last_name) "
                        "VALUES (:student, :north, '00123', 'Ana', 'Lopez')"
                    ),
                    ids,
                )
                conn.execute(
                    text(
                        "INSERT INTO enrollments (id, tenant_id, group_id, student_id) "
                        "VALUES (:enrollment, :north, :group, :student)"
                    ),
                    ids,
                )
                conn.commit()
                preserved = base_digest()

                command.upgrade(config, _REVISION)
                assert _CURRICULUM_TABLES <= set(inspect(conn).get_table_names())
                assert base_digest() == preserved

                def reject(sql, args, state, constraint) -> None:
                    with pytest.raises(IntegrityError) as failure, conn.begin_nested():
                        conn.execute(sql, args)
                    assert failure.value.orig.sqlstate == state
                    assert failure.value.orig.diag.constraint_name == constraint

                conn.execute(
                    insert_version,
                    {
                        "version": ids["version"],
                        "tenant": ids["north"],
                        "subject": ids["math_north"],
                        "label": "Malla 2026",
                        "number": 1,
                    },
                )
                conn.execute(
                    insert_version,
                    {
                        "version": ids["south_version"],
                        "tenant": ids["south"],
                        "subject": ids["math_south"],
                        "label": "Malla 2026",
                        "number": 1,
                    },
                )
                reject(
                    insert_version,
                    {
                        "version": uuid4(),
                        "tenant": ids["north"],
                        "subject": ids["math_north"],
                        "label": "Duplicada",
                        "number": 1,
                    },
                    "23505",
                    "uq_curriculum_versions_tenant_subject_version",
                )
                reject(
                    insert_version,
                    {
                        "version": uuid4(),
                        "tenant": ids["south"],
                        "subject": ids["math_north"],
                        "label": "Cruzada",
                        "number": 2,
                    },
                    "23503",
                    "fk_curriculum_versions_subject_in_tenant",
                )
                reject(
                    insert_version,
                    {
                        "version": uuid4(),
                        "tenant": ids["north"],
                        "subject": ids["math_north"],
                        "label": "Fuera de rango",
                        "number": 1000,
                    },
                    "23514",
                    "ck_curriculum_versions_version",
                )

                conn.execute(
                    insert_unit,
                    {
                        "unit": ids["unit"],
                        "tenant": ids["north"],
                        "version": ids["version"],
                        "code": "U1",
                        "name": "Numeros",
                        "position": 0,
                    },
                )
                reject(
                    insert_unit,
                    {
                        "unit": uuid4(),
                        "tenant": ids["north"],
                        "version": ids["version"],
                        "code": "U1",
                        "name": "Duplicada",
                        "position": 1,
                    },
                    "23505",
                    "uq_curriculum_units_tenant_version_code",
                )
                with pytest.raises(IntegrityError) as moved:
                    with conn.begin_nested():
                        conn.execute(
                            text(
                                "UPDATE curriculum_units SET tenant_id = :south "
                                "WHERE id = :unit"
                            ),
                            {"south": ids["south"], "unit": ids["unit"]},
                        )
                assert moved.value.orig.sqlstate == "23503"
                assert (
                    moved.value.orig.diag.constraint_name
                    == "fk_curriculum_units_version_in_tenant"
                )
                reject(
                    insert_unit,
                    {
                        "unit": uuid4(),
                        "tenant": ids["south"],
                        "version": ids["version"],
                        "code": "U2",
                        "name": "Cruzada",
                        "position": 2,
                    },
                    "23503",
                    "fk_curriculum_units_version_in_tenant",
                )
                reject(
                    insert_unit,
                    {
                        "unit": uuid4(),
                        "tenant": ids["north"],
                        "version": ids["version"],
                        "code": "U3",
                        "name": "Fuera de rango",
                        "position": 1000,
                    },
                    "23514",
                    "ck_curriculum_units_position",
                )

                conn.execute(
                    insert_objective,
                    {
                        "objective": ids["objective"],
                        "tenant": ids["north"],
                        "unit": ids["unit"],
                        "statement": "Resolver ecuaciones lineales",
                        "position": 0,
                    },
                )
                reject(
                    insert_objective,
                    {
                        "objective": uuid4(),
                        "tenant": ids["south"],
                        "unit": ids["unit"],
                        "statement": "Cruzado",
                        "position": 1,
                    },
                    "23503",
                    "fk_curriculum_objectives_unit_in_tenant",
                )
                conn.execute(
                    insert_indicator,
                    {
                        "indicator": ids["indicator"],
                        "tenant": ids["north"],
                        "objective": ids["objective"],
                        "statement": "Identifica la incognita",
                        "position": 0,
                    },
                )
                reject(
                    insert_indicator,
                    {
                        "indicator": uuid4(),
                        "tenant": ids["south"],
                        "objective": ids["objective"],
                        "statement": "Cruzado",
                        "position": 1,
                    },
                    "23503",
                    "fk_curriculum_indicators_objective_in_tenant",
                )
                assert (
                    conn.execute(
                        text("SELECT count(*) FROM curriculum_indicators")
                    ).scalar_one()
                    == 1
                )
                conn.commit()

                command.downgrade(config, _BASE)
                assert _CURRICULUM_TABLES.isdisjoint(inspect(conn).get_table_names())
                assert base_digest() == preserved

                command.upgrade(config, _REVISION)
                assert _CURRICULUM_TABLES <= set(inspect(conn).get_table_names())
                assert (
                    conn.execute(
                        text("SELECT count(*) FROM curriculum_versions")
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
