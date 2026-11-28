from dataclasses import dataclass
from datetime import datetime
from uuid import UUID

from sqlalchemy import text
from sqlalchemy.engine import Connection


@dataclass(frozen=True)
class CurriculumVersion:
    id: UUID
    subject_id: UUID
    label: str
    version: int
    created_at: datetime


@dataclass(frozen=True)
class CurriculumUnit:
    id: UUID
    code: str
    name: str
    position: int


@dataclass(frozen=True)
class CurriculumObjective:
    id: UUID
    unit_id: UUID
    statement: str
    position: int


@dataclass(frozen=True)
class CurriculumIndicator:
    id: UUID
    objective_id: UUID
    statement: str
    position: int


def versions(conn: Connection, tenant_id: UUID) -> list[CurriculumVersion]:
    rows = conn.execute(
        text("""
            SELECT id, subject_id, label, version, created_at
            FROM curriculum_versions
            WHERE tenant_id = :tenant
            ORDER BY label, version, id
        """),
        {"tenant": tenant_id},
    )
    return [CurriculumVersion(*row) for row in rows]


def version(
    conn: Connection, tenant_id: UUID, version_id: UUID
) -> CurriculumVersion | None:
    row = conn.execute(
        text("""
            SELECT id, subject_id, label, version, created_at
            FROM curriculum_versions
            WHERE tenant_id = :tenant AND id = :version
        """),
        {"tenant": tenant_id, "version": version_id},
    ).one_or_none()
    return CurriculumVersion(*row) if row else None


def insert_version(
    conn: Connection,
    tenant_id: UUID,
    subject_id: UUID,
    label: str,
    version: int,
) -> CurriculumVersion:
    row = conn.execute(
        text("""
            INSERT INTO curriculum_versions
                (id, tenant_id, subject_id, label, version)
            VALUES
                (gen_random_uuid(), :tenant, :subject, :label, :version)
            RETURNING id, subject_id, label, version, created_at
        """),
        {
            "tenant": tenant_id,
            "subject": subject_id,
            "label": label,
            "version": version,
        },
    ).one()
    return CurriculumVersion(*row)


def update_version_label(
    conn: Connection, tenant_id: UUID, version_id: UUID, label: str
) -> CurriculumVersion | None:
    row = conn.execute(
        text("""
            UPDATE curriculum_versions
            SET label = :label
            WHERE tenant_id = :tenant AND id = :version
            RETURNING id, subject_id, label, version, created_at
        """),
        {"tenant": tenant_id, "version": version_id, "label": label},
    ).one_or_none()
    return CurriculumVersion(*row) if row else None


def version_in_tenant(conn: Connection, tenant_id: UUID, version_id: UUID) -> bool:
    return bool(
        conn.scalar(
            text(
                "SELECT EXISTS (SELECT 1 FROM curriculum_versions "
                "WHERE tenant_id = :tenant AND id = :version)"
            ),
            {"tenant": tenant_id, "version": version_id},
        )
    )


def units(conn: Connection, tenant_id: UUID, version_id: UUID) -> list[CurriculumUnit]:
    rows = conn.execute(
        text("""
            SELECT id, code, name, position
            FROM curriculum_units
            WHERE tenant_id = :tenant AND version_id = :version
            ORDER BY position, code, id
        """),
        {"tenant": tenant_id, "version": version_id},
    )
    return [CurriculumUnit(*row) for row in rows]


def insert_unit(
    conn: Connection,
    tenant_id: UUID,
    version_id: UUID,
    code: str,
    name: str,
    position: int,
) -> CurriculumUnit:
    row = conn.execute(
        text("""
            INSERT INTO curriculum_units
                (id, tenant_id, version_id, code, name, position)
            VALUES
                (gen_random_uuid(), :tenant, :version, :code, :name, :position)
            RETURNING id, code, name, position
        """),
        {
            "tenant": tenant_id,
            "version": version_id,
            "code": code,
            "name": name,
            "position": position,
        },
    ).one()
    return CurriculumUnit(*row)


def update_unit(
    conn: Connection,
    tenant_id: UUID,
    unit_id: UUID,
    code: str | None,
    name: str | None,
) -> CurriculumUnit | None:
    row = conn.execute(
        text("""
            UPDATE curriculum_units
            SET code = COALESCE(CAST(:code AS varchar), code),
                name = COALESCE(CAST(:name AS varchar), name)
            WHERE tenant_id = :tenant AND id = :unit
            RETURNING id, code, name, position
        """),
        {"tenant": tenant_id, "unit": unit_id, "code": code, "name": name},
    ).one_or_none()
    return CurriculumUnit(*row) if row else None


def unit_in_tenant(conn: Connection, tenant_id: UUID, unit_id: UUID) -> bool:
    return bool(
        conn.scalar(
            text(
                "SELECT EXISTS (SELECT 1 FROM curriculum_units "
                "WHERE tenant_id = :tenant AND id = :unit)"
            ),
            {"tenant": tenant_id, "unit": unit_id},
        )
    )


def objectives(
    conn: Connection, tenant_id: UUID, version_id: UUID
) -> list[CurriculumObjective]:
    rows = conn.execute(
        text("""
            SELECT o.id, o.unit_id, o.statement, o.position
            FROM curriculum_objectives AS o
            JOIN curriculum_units AS u
              ON u.tenant_id = o.tenant_id AND u.id = o.unit_id
            WHERE o.tenant_id = :tenant AND u.version_id = :version
            ORDER BY o.position, o.id
        """),
        {"tenant": tenant_id, "version": version_id},
    )
    return [CurriculumObjective(*row) for row in rows]


def insert_objective(
    conn: Connection,
    tenant_id: UUID,
    unit_id: UUID,
    statement: str,
    position: int,
) -> CurriculumObjective:
    row = conn.execute(
        text("""
            INSERT INTO curriculum_objectives
                (id, tenant_id, unit_id, statement, position)
            VALUES
                (gen_random_uuid(), :tenant, :unit, :statement, :position)
            RETURNING id, unit_id, statement, position
        """),
        {
            "tenant": tenant_id,
            "unit": unit_id,
            "statement": statement,
            "position": position,
        },
    ).one()
    return CurriculumObjective(*row)


def update_objective(
    conn: Connection, tenant_id: UUID, objective_id: UUID, statement: str
) -> CurriculumObjective | None:
    row = conn.execute(
        text("""
            UPDATE curriculum_objectives
            SET statement = :statement
            WHERE tenant_id = :tenant AND id = :objective
            RETURNING id, unit_id, statement, position
        """),
        {"tenant": tenant_id, "objective": objective_id, "statement": statement},
    ).one_or_none()
    return CurriculumObjective(*row) if row else None


def objective_in_tenant(conn: Connection, tenant_id: UUID, objective_id: UUID) -> bool:
    return bool(
        conn.scalar(
            text(
                "SELECT EXISTS (SELECT 1 FROM curriculum_objectives "
                "WHERE tenant_id = :tenant AND id = :objective)"
            ),
            {"tenant": tenant_id, "objective": objective_id},
        )
    )


def indicators(
    conn: Connection, tenant_id: UUID, version_id: UUID
) -> list[CurriculumIndicator]:
    rows = conn.execute(
        text("""
            SELECT i.id, i.objective_id, i.statement, i.position
            FROM curriculum_indicators AS i
            JOIN curriculum_objectives AS o
              ON o.tenant_id = i.tenant_id AND o.id = i.objective_id
            JOIN curriculum_units AS u
              ON u.tenant_id = o.tenant_id AND u.id = o.unit_id
            WHERE i.tenant_id = :tenant AND u.version_id = :version
            ORDER BY i.position, i.id
        """),
        {"tenant": tenant_id, "version": version_id},
    )
    return [CurriculumIndicator(*row) for row in rows]


def insert_indicator(
    conn: Connection,
    tenant_id: UUID,
    objective_id: UUID,
    statement: str,
    position: int,
) -> CurriculumIndicator:
    row = conn.execute(
        text("""
            INSERT INTO curriculum_indicators
                (id, tenant_id, objective_id, statement, position)
            VALUES
                (gen_random_uuid(), :tenant, :objective, :statement, :position)
            RETURNING id, objective_id, statement, position
        """),
        {
            "tenant": tenant_id,
            "objective": objective_id,
            "statement": statement,
            "position": position,
        },
    ).one()
    return CurriculumIndicator(*row)


def update_indicator(
    conn: Connection, tenant_id: UUID, indicator_id: UUID, statement: str
) -> CurriculumIndicator | None:
    row = conn.execute(
        text("""
            UPDATE curriculum_indicators
            SET statement = :statement
            WHERE tenant_id = :tenant AND id = :indicator
            RETURNING id, objective_id, statement, position
        """),
        {"tenant": tenant_id, "indicator": indicator_id, "statement": statement},
    ).one_or_none()
    return CurriculumIndicator(*row) if row else None
