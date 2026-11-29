"""Verifier probe for migration 0015_analytics (S2/S5, data preservation).

Upgrades 0014 -> 0015 with real rows, checks the composite foreign keys, the
weight-sum function and the partial unique published policy, then downgrades
and re-upgrades without losing the pre-existing data.
"""

from hashlib import sha256
from os import environ
from pathlib import Path
from uuid import uuid4

import pytest
from alembic import command
from alembic.config import Config
from alembic.script import ScriptDirectory
from sqlalchemy import create_engine, text
from sqlalchemy.exc import IntegrityError

BASE = "0014_hybrid"


def current_head() -> str:
    """Derive the Alembic head so later phases keep this probe valid."""

    config = Config(str(Path(__file__).resolve().parents[1] / "alembic.ini"))
    heads = ScriptDirectory.from_config(config).get_heads()
    assert len(heads) == 1, heads
    return heads[0]


HEAD = current_head()


def schema_engine(prefix):
    url = environ.get("TEST_DATABASE_URL")
    if not url:
        pytest.skip("Set TEST_DATABASE_URL to a disposable PostgreSQL database")
    schema = f"{prefix}_{uuid4().hex}"
    admin = create_engine(url, hide_parameters=True)
    engine = create_engine(
        url, hide_parameters=True, connect_args={"options": f"-csearch_path={schema}"}
    )
    with admin.begin() as conn:
        conn.exec_driver_sql(f"CREATE SCHEMA {schema}")
    return admin, engine, schema


def alembic_config():
    return Config(str(Path(__file__).resolve().parents[1] / "alembic.ini"))


def upgrade(engine, revision):
    config = alembic_config()
    with engine.begin() as conn:
        config.attributes["connection"] = conn
        command.upgrade(config, revision)


def downgrade(engine, revision):
    config = alembic_config()
    with engine.begin() as conn:
        config.attributes["connection"] = conn
        command.downgrade(config, revision)


def version(engine):
    with engine.connect() as conn:
        return conn.execute(
            text("SELECT version_num FROM alembic_version")
        ).scalar_one()


def tables(engine):
    with engine.connect() as conn:
        return set(
            conn.execute(
                text(
                    "SELECT tablename FROM pg_tables WHERE schemaname = current_schema()"
                )
            ).scalars()
        )


def digest(engine, queries):
    parts = []
    with engine.connect() as conn:
        for query in queries:
            rows = conn.execute(text(query)).all()
            parts.append(repr([tuple(row) for row in rows]))
    return sha256("|".join(parts).encode()).hexdigest()


def test_upgrade_preserves_0014_data_and_reverts_cleanly():
    admin, engine, schema = schema_engine("verify_f6_mig")
    try:
        upgrade(engine, BASE)
        assert version(engine) == BASE
        ids = {name: uuid4() for name in ("tenant", "user", "student")}
        with engine.begin() as conn:
            conn.execute(
                text(
                    "INSERT INTO tenants (id, slug, name) VALUES (:t, 'north', 'North')"
                ),
                {"t": ids["tenant"]},
            )
            conn.execute(
                text(
                    "INSERT INTO users (id, email_normalized, password_hash) VALUES (:u, 'u@example.test', 'hash')"
                ),
                {"u": ids["user"]},
            )
            conn.execute(
                text(
                    "INSERT INTO students (id, tenant_id, external_id, first_name, last_name) VALUES (:s, :t, '00001', 'Ana', 'Pérez')"
                ),
                {"s": ids["student"], "t": ids["tenant"]},
            )
        queries = (
            "SELECT id::text, slug, name FROM tenants ORDER BY id",
            "SELECT id::text, email_normalized FROM users ORDER BY id",
            "SELECT id::text, external_id, first_name, last_name FROM students ORDER BY id",
        )
        before = digest(engine, queries)
        before_tables = tables(engine)
        assert (
            not {"grading_policies", "gradebook_entries", "review_drafts"}
            & before_tables
        )

        upgrade(engine, "head")
        assert version(engine) == HEAD
        after_tables = tables(engine)
        assert {
            "grading_policies",
            "gradebook_entries",
            "review_drafts",
        } <= after_tables
        # Later phases add their own tables; this probe only owns its three.
        assert (
            before_tables | {"grading_policies", "gradebook_entries", "review_drafts"}
        ) <= after_tables
        assert digest(engine, queries) == before

        downgrade(engine, BASE)
        assert version(engine) == BASE
        assert not {"grading_policies", "gradebook_entries", "review_drafts"} & tables(
            engine
        )
        assert digest(engine, queries) == before
        with engine.connect() as conn:
            exists = conn.execute(
                text("SELECT to_regprocedure('grading_policy_weight_total(jsonb)')")
            ).scalar_one()
            assert exists is None

        upgrade(engine, "head")
        assert version(engine) == HEAD
        assert {"grading_policies", "gradebook_entries", "review_drafts"} <= tables(
            engine
        )
        assert digest(engine, queries) == before
    finally:
        engine.dispose()
        with admin.begin() as conn:
            conn.exec_driver_sql(f"DROP SCHEMA {schema} CASCADE")
        admin.dispose()


def test_constraints_weight_function_and_partial_unique_policy():
    admin, engine, schema = schema_engine("verify_f6_ck")
    try:
        upgrade(engine, "head")
        ids = {
            name: uuid4()
            for name in (
                "north",
                "south",
                "user",
                "south_user",
                "student",
                "south_student",
            )
        }
        with engine.begin() as conn:
            conn.execute(
                text(
                    "INSERT INTO tenants (id, slug, name) VALUES (:n, 'north', 'North'), (:s, 'south', 'South')"
                ),
                {"n": ids["north"], "s": ids["south"]},
            )
            conn.execute(
                text(
                    "INSERT INTO users (id, email_normalized, password_hash) VALUES (:u, 'n@example.test', 'h'), (:su, 's@example.test', 'h')"
                ),
                {"u": ids["user"], "su": ids["south_user"]},
            )
            conn.execute(
                text(
                    "INSERT INTO students (id, tenant_id, external_id, first_name, last_name) VALUES (:st, :n, '1', 'A', 'A'), (:sst, :s, '2', 'B', 'B')"
                ),
                {
                    "st": ids["student"],
                    "n": ids["north"],
                    "sst": ids["south_student"],
                    "s": ids["south"],
                },
            )
            total = conn.execute(
                text("SELECT grading_policy_weight_total(CAST(:w AS jsonb))"),
                {"w": '[{"category":"a","weight":40},{"category":"b","weight":60}]'},
            ).scalar_one()
            assert total == 100
            assert (
                conn.execute(
                    text("SELECT grading_policy_weight_total('[]'::jsonb)")
                ).scalar_one()
                == 0
            )

            def published(tenant, creator, weights, period="2026-1"):
                return conn.execute(
                    text("""
                        INSERT INTO grading_policies
                            (id, tenant_id, period_label, version, status, weights,
                             absent_as_zero, recovery_precedence, created_by, published_at)
                        VALUES (gen_random_uuid(), :t, :p, 1, 'published',
                                CAST(:w AS jsonb), false, 'original', :c, now())
                        RETURNING id
                    """),
                    {"t": tenant, "p": period, "w": weights, "c": creator},
                ).scalar_one()

            policy_id = published(
                ids["north"],
                ids["user"],
                '[{"category":"a","weight":40},{"category":"b","weight":60}]',
            )
            with pytest.raises(IntegrityError):
                with conn.begin_nested():
                    published(
                        ids["north"],
                        ids["user"],
                        '[{"category":"a","weight":50},{"category":"b","weight":60}]',
                    )
            with pytest.raises(IntegrityError):
                with conn.begin_nested():
                    published(
                        ids["north"],
                        ids["user"],
                        '[{"category":"a","weight":40},{"category":"b","weight":60}]',
                    )
            with pytest.raises(IntegrityError):
                with conn.begin_nested():
                    published(
                        ids["north"],
                        ids["user"],
                        '[{"category":"a","weight":40},{"category":"b","weight":59.99}]',
                        period="2026-2",
                    )
            draft_bad = conn.execute(
                text("""
                    INSERT INTO grading_policies
                        (id, tenant_id, period_label, version, status, weights,
                         absent_as_zero, recovery_precedence, created_by)
                    VALUES (gen_random_uuid(), :t, '2026-2', 1, 'draft',
                            CAST(:w AS jsonb), false, 'original', :c)
                    RETURNING id
                """),
                {
                    "t": ids["north"],
                    "w": '[{"category":"a","weight":40}]',
                    "c": ids["user"],
                },
            ).scalar_one()
            assert draft_bad

            south_policy = published(
                ids["south"], ids["south_user"], '[{"category":"a","weight":100}]'
            )
            with pytest.raises(IntegrityError):
                with conn.begin_nested():
                    conn.execute(
                        text("""
                            INSERT INTO gradebook_entries
                                (id, tenant_id, policy_id, student_id, period_label, category,
                                 source, label, points, max_points, status, created_by)
                            VALUES (gen_random_uuid(), :t, :p, :s, '2026-1', 'a', 'manual',
                                    'x', 1, 10, 'confirmed', :c)
                        """),
                        {
                            "t": ids["north"],
                            "p": south_policy,
                            "s": ids["student"],
                            "c": ids["user"],
                        },
                    )
            with pytest.raises(IntegrityError):
                with conn.begin_nested():
                    conn.execute(
                        text("""
                            INSERT INTO gradebook_entries
                                (id, tenant_id, policy_id, student_id, period_label, category,
                                 source, label, points, max_points, status, created_by)
                            VALUES (gen_random_uuid(), :t, :p, :s, '2026-1', 'a', 'manual',
                                    'x', 1, 10, 'confirmed', :c)
                        """),
                        {
                            "t": ids["north"],
                            "p": policy_id,
                            "s": ids["south_student"],
                            "c": ids["user"],
                        },
                    )
            with pytest.raises(IntegrityError):
                with conn.begin_nested():
                    conn.execute(
                        text("""
                            INSERT INTO gradebook_entries
                                (id, tenant_id, policy_id, student_id, period_label, category,
                                 source, label, points, max_points, status, created_by)
                            VALUES (gen_random_uuid(), :t, :p, :s, '2026-1', 'a', 'manual',
                                    'x', NULL, 10, 'confirmed', :c)
                        """),
                        {
                            "t": ids["north"],
                            "p": policy_id,
                            "s": ids["student"],
                            "c": ids["user"],
                        },
                    )
            with pytest.raises(IntegrityError):
                with conn.begin_nested():
                    conn.execute(
                        text("""
                            INSERT INTO gradebook_entries
                                (id, tenant_id, policy_id, student_id, period_label, category,
                                 source, label, points, max_points, status, created_by)
                            VALUES (gen_random_uuid(), :t, :p, :s, '2026-1', 'a', 'recovery',
                                    'x', 1, 10, 'confirmed', :c)
                        """),
                        {
                            "t": ids["north"],
                            "p": policy_id,
                            "s": ids["student"],
                            "c": ids["user"],
                        },
                    )
    finally:
        engine.dispose()
        with admin.begin() as conn:
            conn.exec_driver_sql(f"DROP SCHEMA {schema} CASCADE")
        admin.dispose()
