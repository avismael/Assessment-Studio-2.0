from dataclasses import dataclass
from uuid import UUID

from sqlalchemy import text
from sqlalchemy.engine import Connection


@dataclass(frozen=True)
class Subject:
    id: UUID
    code: str
    name: str


@dataclass(frozen=True)
class Group:
    id: UUID
    subject_id: UUID
    school_year: int
    grade: str
    section: str
    owner_user_id: UUID


def subjects(conn: Connection, tenant_id: UUID) -> list[Subject]:
    rows = conn.execute(
        text("""
            SELECT id, code, name FROM subjects
            WHERE tenant_id = :tenant
            ORDER BY code, id
        """),
        {"tenant": tenant_id},
    )
    return [Subject(*row) for row in rows]


def create_subject(conn: Connection, tenant_id: UUID, code: str, name: str) -> Subject:
    row = conn.execute(
        text("""
            INSERT INTO subjects (id, tenant_id, code, name)
            VALUES (gen_random_uuid(), :tenant, :code, :name)
            RETURNING id, code, name
        """),
        {"tenant": tenant_id, "code": code, "name": name},
    ).one()
    return Subject(*row)


def subject_in_tenant(conn: Connection, tenant_id: UUID, subject_id: UUID) -> bool:
    return bool(
        conn.scalar(
            text(
                "SELECT EXISTS (SELECT 1 FROM subjects "
                "WHERE tenant_id = :tenant AND id = :subject)"
            ),
            {"tenant": tenant_id, "subject": subject_id},
        )
    )


def groups(
    conn: Connection, tenant_id: UUID, owner_user_id: UUID | None = None
) -> list[Group]:
    rows = conn.execute(
        text("""
            SELECT id, subject_id, school_year, grade, section, owner_user_id
            FROM groups
            WHERE tenant_id = :tenant
              AND owner_user_id = COALESCE(CAST(:owner AS uuid), owner_user_id)
            ORDER BY school_year DESC, grade, section, id
            LIMIT 200
        """),
        {"tenant": tenant_id, "owner": owner_user_id},
    )
    return [Group(*row) for row in rows]


def create_group(
    conn: Connection,
    tenant_id: UUID,
    subject_id: UUID,
    owner_user_id: UUID,
    school_year: int,
    grade: str,
    section: str,
) -> Group:
    row = conn.execute(
        text("""
            INSERT INTO groups
                (id, tenant_id, subject_id, owner_user_id, school_year, grade, section)
            VALUES
                (gen_random_uuid(), :tenant, :subject, :owner, :year, :grade, :section)
            RETURNING id, subject_id, school_year, grade, section, owner_user_id
        """),
        {
            "tenant": tenant_id,
            "subject": subject_id,
            "owner": owner_user_id,
            "year": school_year,
            "grade": grade,
            "section": section,
        },
    ).one()
    return Group(*row)
