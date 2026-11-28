import json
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


@dataclass(frozen=True)
class Enrollment:
    student_id: UUID
    external_id: str
    first_name: str
    last_name: str
    accommodation: dict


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


def enrollments(conn: Connection, tenant_id: UUID, group_id: UUID) -> list[Enrollment]:
    rows = conn.execute(
        text("""
            SELECT e.student_id, s.external_id, s.first_name, s.last_name,
                   e.accommodation
            FROM enrollments AS e
            JOIN students AS s
              ON s.tenant_id = e.tenant_id AND s.id = e.student_id
            WHERE e.tenant_id = :tenant AND e.group_id = :group
            ORDER BY s.last_name, s.first_name, s.external_id
        """),
        {"tenant": tenant_id, "group": group_id},
    )
    return [
        Enrollment(
            student_id=row.student_id,
            external_id=row.external_id,
            first_name=row.first_name,
            last_name=row.last_name,
            accommodation=row.accommodation,
        )
        for row in rows
    ]


def enrollment(
    conn: Connection, tenant_id: UUID, group_id: UUID, student_id: UUID
) -> Enrollment | None:
    row = conn.execute(
        text("""
            SELECT e.student_id, s.external_id, s.first_name, s.last_name,
                   e.accommodation
            FROM enrollments AS e
            JOIN students AS s
              ON s.tenant_id = e.tenant_id AND s.id = e.student_id
            WHERE e.tenant_id = :tenant
              AND e.group_id = :group
              AND e.student_id = :student
        """),
        {"tenant": tenant_id, "group": group_id, "student": student_id},
    ).one_or_none()
    return (
        Enrollment(
            student_id=row.student_id,
            external_id=row.external_id,
            first_name=row.first_name,
            last_name=row.last_name,
            accommodation=row.accommodation,
        )
        if row
        else None
    )


def set_accommodation(
    conn: Connection,
    tenant_id: UUID,
    group_id: UUID,
    student_id: UUID,
    accommodation: dict,
) -> bool:
    row = conn.execute(
        text("""
            UPDATE enrollments
            SET accommodation = CAST(:accommodation AS jsonb)
            WHERE tenant_id = :tenant
              AND group_id = :group
              AND student_id = :student
            RETURNING student_id
        """),
        {
            "tenant": tenant_id,
            "group": group_id,
            "student": student_id,
            "accommodation": json.dumps(accommodation, separators=(",", ":")),
        },
    ).one_or_none()
    return row is not None


def group_for_import(conn: Connection, tenant_id: UUID, group_id: UUID) -> Group | None:
    row = conn.execute(
        text("""
            SELECT id, subject_id, school_year, grade, section, owner_user_id
            FROM groups
            WHERE tenant_id = :tenant AND id = :group
        """),
        {"tenant": tenant_id, "group": group_id},
    ).one_or_none()
    return Group(*row) if row else None


def students_by_external_id(
    conn: Connection, tenant_id: UUID, external_ids: list[str]
) -> dict[str, UUID]:
    if not external_ids:
        return {}
    rows = conn.execute(
        text(
            "SELECT external_id, id FROM students "
            "WHERE tenant_id = :tenant AND external_id = ANY(:ids)"
        ),
        {"tenant": tenant_id, "ids": external_ids},
    )
    return {external_id: student_id for external_id, student_id in rows}


def enrolled_student_ids(
    conn: Connection, tenant_id: UUID, group_id: UUID
) -> set[UUID]:
    return set(
        conn.scalars(
            text(
                "SELECT student_id FROM enrollments "
                "WHERE tenant_id = :tenant AND group_id = :group"
            ),
            {"tenant": tenant_id, "group": group_id},
        )
    )


def upsert_student(
    conn: Connection,
    tenant_id: UUID,
    external_id: str,
    first_name: str,
    last_name: str,
) -> tuple[UUID, bool]:
    row = conn.execute(
        text("""
            INSERT INTO students (id, tenant_id, external_id, first_name, last_name)
            VALUES (gen_random_uuid(), :tenant, :external, :first, :last)
            ON CONFLICT (tenant_id, external_id) DO UPDATE
                SET first_name = EXCLUDED.first_name,
                    last_name = EXCLUDED.last_name
            RETURNING id, (xmax = 0) AS inserted
        """),
        {
            "tenant": tenant_id,
            "external": external_id,
            "first": first_name,
            "last": last_name,
        },
    ).one()
    return row.id, bool(row.inserted)


def enroll(conn: Connection, tenant_id: UUID, group_id: UUID, student_id: UUID) -> bool:
    row = conn.execute(
        text("""
            INSERT INTO enrollments (id, tenant_id, group_id, student_id)
            VALUES (gen_random_uuid(), :tenant, :group, :student)
            ON CONFLICT (tenant_id, group_id, student_id) DO NOTHING
            RETURNING id
        """),
        {"tenant": tenant_id, "group": group_id, "student": student_id},
    ).one_or_none()
    return row is not None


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
