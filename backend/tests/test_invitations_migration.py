from hashlib import sha256
from os import environ
from pathlib import Path
from uuid import uuid4

import pytest
from alembic import command
from alembic.config import Config
from sqlalchemy import create_engine, inspect, text
from sqlalchemy.exc import IntegrityError

_BASE = "0006_curriculum"
_REVISION = "0007_invitations"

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
)


def test_invitations_are_pending_unique_and_reversible() -> None:
    url = environ.get("TEST_DATABASE_URL")
    if not url:
        pytest.skip("Set TEST_DATABASE_URL to a disposable PostgreSQL database")

    engine = create_engine(url, hide_parameters=True)
    schema = f"invitations_test_{uuid4().hex}"
    config = Config(str(Path(__file__).resolve().parents[1] / "alembic.ini"))
    ids = {
        name: uuid4()
        for name in (
            "north",
            "south",
            "admin",
            "invitee",
            "south_admin",
            "invitation",
            "second",
        )
    }

    insert_invitation = text(
        "INSERT INTO invitations "
        "(id, tenant_id, email_normalized, role, token_digest, created_by, expires_at) "
        "VALUES (:id, :tenant, :email, :role, :digest, :created_by, now() + :days * interval '1 day')"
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
                        "(:admin, 'admin@example.test'), (:invitee, 'invitee@example.test'), "
                        "(:south_admin, 'south@example.test')"
                    ),
                    ids,
                )
                conn.execute(
                    text(
                        "INSERT INTO memberships (id, tenant_id, user_id, role) VALUES "
                        "(gen_random_uuid(), :north, :admin, 'admin'), "
                        "(gen_random_uuid(), :south, :south_admin, 'admin')"
                    ),
                    ids,
                )
                conn.execute(
                    text(
                        "INSERT INTO subjects (id, tenant_id, code, name) "
                        "VALUES (gen_random_uuid(), :north, 'MATH', 'Mathematics')"
                    ),
                    ids,
                )
                conn.execute(
                    text(
                        "INSERT INTO curriculum_versions "
                        "(id, tenant_id, subject_id, label, version) "
                        "SELECT gen_random_uuid(), :north, s.id, 'Malla', 1 "
                        "FROM subjects AS s WHERE s.tenant_id = :north"
                    ),
                    ids,
                )
                conn.commit()
                preserved = base_digest()

                command.upgrade(config, _REVISION)
                assert "invitations" in inspect(conn).get_table_names()
                indexes = {
                    index["name"]: index
                    for index in inspect(conn).get_indexes("invitations")
                }
                assert {"uq_invitations_pending", "ix_invitations_tenant_email"} <= set(
                    indexes
                )
                assert indexes["uq_invitations_pending"]["unique"]
                assert base_digest() == preserved

                def reject(sql, args, state, constraint) -> None:
                    with pytest.raises(IntegrityError) as failure, conn.begin_nested():
                        conn.execute(sql, args)
                    assert failure.value.orig.sqlstate == state
                    assert failure.value.orig.diag.constraint_name == constraint

                pending = {
                    "id": ids["invitation"],
                    "tenant": ids["north"],
                    "email": "invitee@example.test",
                    "role": "teacher",
                    "digest": b"a" * 32,
                    "created_by": ids["admin"],
                    "days": 7,
                }
                conn.execute(insert_invitation, pending)
                reject(
                    insert_invitation,
                    pending | {"id": uuid4(), "digest": b"f" * 32},
                    "23505",
                    "uq_invitations_pending",
                )
                conn.execute(
                    insert_invitation,
                    pending
                    | {"id": ids["second"], "role": "director", "digest": b"g" * 32},
                )
                conn.execute(
                    insert_invitation,
                    pending
                    | {
                        "id": uuid4(),
                        "tenant": ids["south"],
                        "created_by": ids["south_admin"],
                        "digest": b"b" * 32,
                    },
                )
                reject(
                    insert_invitation,
                    pending | {"id": uuid4(), "role": "admin", "digest": b"c" * 32},
                    "23514",
                    "ck_invitations_role",
                )
                reject(
                    insert_invitation,
                    pending
                    | {
                        "id": uuid4(),
                        "email": "short@example.test",
                        "digest": b"short",
                    },
                    "23514",
                    "ck_invitations_digest",
                )
                reject(
                    insert_invitation,
                    pending
                    | {
                        "id": uuid4(),
                        "email": "unknown@example.test",
                        "created_by": uuid4(),
                        "digest": b"d" * 32,
                    },
                    "23503",
                    "fk_invitations_created_by",
                )
                reject(
                    insert_invitation,
                    pending
                    | {
                        "id": uuid4(),
                        "email": "other@example.test",
                        "digest": b"a" * 32,
                    },
                    "23505",
                    "uq_invitations_token_digest",
                )
                with pytest.raises(IntegrityError) as partial:
                    with conn.begin_nested():
                        conn.execute(
                            text(
                                "UPDATE invitations SET accepted_at = now() "
                                "WHERE id = :id"
                            ),
                            {"id": ids["invitation"]},
                        )
                assert partial.value.orig.sqlstate == "23514"
                assert (
                    partial.value.orig.diag.constraint_name
                    == "ck_invitations_acceptance"
                )
                with pytest.raises(IntegrityError) as partial_user:
                    with conn.begin_nested():
                        conn.execute(
                            text(
                                "UPDATE invitations SET accepted_user_id = :admin "
                                "WHERE id = :id"
                            ),
                            {"admin": ids["admin"], "id": ids["invitation"]},
                        )
                assert partial_user.value.orig.sqlstate == "23514"
                assert (
                    partial_user.value.orig.diag.constraint_name
                    == "ck_invitations_acceptance"
                )
                with pytest.raises(IntegrityError) as accepted_user:
                    with conn.begin_nested():
                        conn.execute(
                            text(
                                "UPDATE invitations SET accepted_at = now(), "
                                "accepted_user_id = :unknown WHERE id = :id"
                            ),
                            {"unknown": uuid4(), "id": ids["invitation"]},
                        )
                assert accepted_user.value.orig.sqlstate == "23503"
                assert (
                    accepted_user.value.orig.diag.constraint_name
                    == "fk_invitations_accepted_user"
                )

                conn.execute(
                    text(
                        "UPDATE invitations SET accepted_at = now(), "
                        "accepted_user_id = :invitee WHERE id = :id"
                    ),
                    {"invitee": ids["invitee"], "id": ids["invitation"]},
                )
                conn.execute(
                    insert_invitation,
                    pending | {"id": uuid4(), "digest": b"e" * 32},
                )
                assert (
                    conn.execute(text("SELECT count(*) FROM invitations")).scalar_one()
                    == 4
                )

                command.downgrade(config, _BASE)
                assert "invitations" not in inspect(conn).get_table_names()
                assert base_digest() == preserved

                command.upgrade(config, _REVISION)
                assert "invitations" in inspect(conn).get_table_names()
                assert (
                    conn.execute(text("SELECT count(*) FROM invitations")).scalar_one()
                    == 0
                )
                assert base_digest() == preserved
            finally:
                conn.rollback()
                with conn.begin():
                    conn.exec_driver_sql(f"DROP SCHEMA {schema} CASCADE")
    finally:
        engine.dispose()
