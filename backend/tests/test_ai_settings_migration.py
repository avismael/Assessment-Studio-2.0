from hashlib import sha256
from os import environ
from pathlib import Path
from uuid import uuid4

import pytest
from alembic import command
from alembic.config import Config
from sqlalchemy import create_engine, inspect, text
from sqlalchemy.exc import IntegrityError

_BASE = "0015_analytics"
_REVISION = "0016_ai_settings"

_COLUMNS = {"tenant_id", "provider", "daily_job_quota", "updated_by", "updated_at"}


def test_ai_settings_is_scoped_constrained_and_reversible() -> None:
    url = environ.get("TEST_DATABASE_URL")
    if not url:
        pytest.skip("Set TEST_DATABASE_URL to a disposable PostgreSQL database")

    engine = create_engine(url, hide_parameters=True)
    schema = f"ai_settings_test_{uuid4().hex}"
    config = Config(str(Path(__file__).resolve().parents[1] / "alembic.ini"))
    ids = {
        name: uuid4()
        for name in ("north", "south", "west", "north_admin", "south_admin", "math")
    }

    insert_settings = text("""
        INSERT INTO ai_settings
            (tenant_id, provider, daily_job_quota, updated_by)
        VALUES
            (:tenant, :provider, :quota, :actor)
    """)

    def row(**overrides) -> dict:
        values = {
            "tenant": ids["north"],
            "provider": "synthetic",
            "quota": 10,
            "actor": ids["north_admin"],
        }
        return values | overrides

    try:
        with engine.connect() as conn:
            with conn.begin():
                conn.exec_driver_sql(f"CREATE SCHEMA {schema}")
                conn.exec_driver_sql(f"SET search_path TO {schema}")
            try:
                config.attributes["connection"] = conn
                command.upgrade(config, _BASE)

                before_tables = set(inspect(conn).get_table_names())
                conn.execute(
                    text(
                        "INSERT INTO tenants (id, slug, name) VALUES "
                        "(:north, 'north', 'Synthetic North'), "
                        "(:south, 'south', 'Synthetic South'), "
                        "(:west, 'west', 'Synthetic West')"
                    ),
                    ids,
                )
                conn.execute(
                    text(
                        "INSERT INTO users (id, email_normalized) VALUES "
                        "(:north_admin, 'north@example.test'), "
                        "(:south_admin, 'south@example.test')"
                    ),
                    ids,
                )
                conn.execute(
                    text(
                        "INSERT INTO subjects (id, tenant_id, code, name) VALUES "
                        "(:math, :north, 'MATH', 'Mathematics')"
                    ),
                    ids,
                )
                conn.commit()

                def data_digest() -> str:
                    rows = [
                        conn.exec_driver_sql(
                            f"SELECT to_jsonb(t)::text FROM {table} AS t ORDER BY 1"
                        )
                        .scalars()
                        .all()
                        for table in sorted(before_tables - {"alembic_version"})
                    ]
                    return sha256(repr(rows).encode()).hexdigest()

                preserved = data_digest()

                command.upgrade(config, _REVISION)
                after_tables = set(inspect(conn).get_table_names())
                assert after_tables - before_tables == {"ai_settings"}
                assert data_digest() == preserved

                columns = {
                    row["name"] for row in inspect(conn).get_columns("ai_settings")
                }
                assert columns == _COLUMNS
                assert (
                    conn.exec_driver_sql(
                        "SELECT count(*) FROM ai_settings"
                    ).scalar_one()
                    == 0
                )

                constraints = {
                    row[0]: row[1]
                    for row in conn.execute(
                        text(
                            "SELECT conname, contype::text FROM pg_constraint "
                            "WHERE conrelid = 'ai_settings'::regclass"
                        )
                    )
                }
                assert constraints.get("pk_ai_settings") == "p"
                assert constraints.get("fk_ai_settings_tenant") == "f"
                assert constraints.get("fk_ai_settings_updated_by") == "f"
                assert constraints.get("ck_ai_settings_provider") == "c"
                assert constraints.get("ck_ai_settings_daily_job_quota") == "c"
                primary_key = conn.execute(
                    text(
                        "SELECT a.attname FROM pg_index i "
                        "JOIN pg_attribute a "
                        "ON a.attrelid = i.indrelid AND a.attnum = ANY(i.indkey) "
                        "WHERE i.indrelid = 'ai_settings'::regclass AND i.indisprimary"
                    )
                ).scalars()
                assert list(primary_key) == ["tenant_id"]
                foreign_target = conn.execute(
                    text(
                        "SELECT confrelid::regclass::text FROM pg_constraint "
                        "WHERE conname = 'fk_ai_settings_tenant'"
                    )
                ).scalar_one()
                assert foreign_target == "tenants"

                def reject(sql, args, state, constraint) -> None:
                    with pytest.raises(IntegrityError) as failure, conn.begin_nested():
                        conn.execute(sql, args)
                    assert failure.value.orig.sqlstate == state
                    assert failure.value.orig.diag.constraint_name == constraint

                conn.execute(insert_settings, row())
                conn.execute(
                    insert_settings,
                    row(
                        tenant=ids["south"],
                        provider=None,
                        quota=None,
                        actor=ids["south_admin"],
                    ),
                )
                reject(
                    insert_settings,
                    row(provider="openai"),
                    "23514",
                    "ck_ai_settings_provider",
                )
                reject(
                    insert_settings,
                    row(provider="inherit"),
                    "23514",
                    "ck_ai_settings_provider",
                )
                reject(
                    insert_settings,
                    row(quota=-1),
                    "23514",
                    "ck_ai_settings_daily_job_quota",
                )
                reject(
                    insert_settings,
                    row(quota=10001),
                    "23514",
                    "ck_ai_settings_daily_job_quota",
                )
                reject(
                    insert_settings,
                    row(),
                    "23505",
                    "pk_ai_settings",
                )
                reject(
                    insert_settings,
                    row(tenant=uuid4()),
                    "23503",
                    "fk_ai_settings_tenant",
                )
                reject(
                    insert_settings,
                    row(tenant=ids["west"], actor=uuid4()),
                    "23503",
                    "fk_ai_settings_updated_by",
                )
                conn.commit()

                command.downgrade(config, _BASE)
                assert set(inspect(conn).get_table_names()) == before_tables
                assert data_digest() == preserved

                command.upgrade(config, _REVISION)
                assert (
                    conn.exec_driver_sql(
                        "SELECT count(*) FROM ai_settings"
                    ).scalar_one()
                    == 0
                )
            finally:
                conn.rollback()
                with conn.begin():
                    conn.exec_driver_sql(f"DROP SCHEMA {schema} CASCADE")
    finally:
        engine.dispose()
