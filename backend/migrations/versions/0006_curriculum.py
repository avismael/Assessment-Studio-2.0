"""Add the tenant-scoped versioned curriculum catalog."""

import sqlalchemy as sa
from alembic import op

revision = "0006_curriculum"
down_revision = "0005_accommodations"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "curriculum_versions",
        sa.Column("id", sa.Uuid(), primary_key=True),
        sa.Column("tenant_id", sa.Uuid(), nullable=False),
        sa.Column("subject_id", sa.Uuid(), nullable=False),
        sa.Column("label", sa.String(100), nullable=False),
        sa.Column("version", sa.SmallInteger(), nullable=False),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            nullable=False,
            server_default=sa.func.now(),
        ),
        sa.ForeignKeyConstraint(
            ["tenant_id"], ["tenants.id"], name="fk_curriculum_versions_tenant"
        ),
        sa.ForeignKeyConstraint(
            ["tenant_id", "subject_id"],
            ["subjects.tenant_id", "subjects.id"],
            name="fk_curriculum_versions_subject_in_tenant",
        ),
        sa.UniqueConstraint("tenant_id", "id", name="uq_curriculum_versions_tenant_id"),
        sa.UniqueConstraint(
            "tenant_id",
            "subject_id",
            "version",
            name="uq_curriculum_versions_tenant_subject_version",
        ),
        sa.CheckConstraint(
            "version BETWEEN 1 AND 999", name="ck_curriculum_versions_version"
        ),
        sa.CheckConstraint(
            "char_length(label) BETWEEN 1 AND 100", name="ck_curriculum_versions_label"
        ),
    )
    op.create_index(
        "ix_curriculum_versions_tenant_subject",
        "curriculum_versions",
        ["tenant_id", "subject_id"],
    )
    op.create_table(
        "curriculum_units",
        sa.Column("id", sa.Uuid(), primary_key=True),
        sa.Column("tenant_id", sa.Uuid(), nullable=False),
        sa.Column("version_id", sa.Uuid(), nullable=False),
        sa.Column("code", sa.String(32), nullable=False),
        sa.Column("name", sa.String(160), nullable=False),
        sa.Column("position", sa.SmallInteger(), nullable=False),
        sa.ForeignKeyConstraint(
            ["tenant_id"], ["tenants.id"], name="fk_curriculum_units_tenant"
        ),
        sa.ForeignKeyConstraint(
            ["tenant_id", "version_id"],
            ["curriculum_versions.tenant_id", "curriculum_versions.id"],
            name="fk_curriculum_units_version_in_tenant",
        ),
        sa.UniqueConstraint("tenant_id", "id", name="uq_curriculum_units_tenant_id"),
        sa.UniqueConstraint(
            "tenant_id",
            "version_id",
            "code",
            name="uq_curriculum_units_tenant_version_code",
        ),
        sa.CheckConstraint(
            "char_length(code) BETWEEN 1 AND 32", name="ck_curriculum_units_code"
        ),
        sa.CheckConstraint(
            "char_length(name) BETWEEN 1 AND 160", name="ck_curriculum_units_name"
        ),
        sa.CheckConstraint(
            "position BETWEEN 0 AND 999", name="ck_curriculum_units_position"
        ),
    )
    op.create_index(
        "ix_curriculum_units_tenant_version",
        "curriculum_units",
        ["tenant_id", "version_id"],
    )
    op.create_table(
        "curriculum_objectives",
        sa.Column("id", sa.Uuid(), primary_key=True),
        sa.Column("tenant_id", sa.Uuid(), nullable=False),
        sa.Column("unit_id", sa.Uuid(), nullable=False),
        sa.Column("statement", sa.String(500), nullable=False),
        sa.Column("position", sa.SmallInteger(), nullable=False),
        sa.ForeignKeyConstraint(
            ["tenant_id"], ["tenants.id"], name="fk_curriculum_objectives_tenant"
        ),
        sa.ForeignKeyConstraint(
            ["tenant_id", "unit_id"],
            ["curriculum_units.tenant_id", "curriculum_units.id"],
            name="fk_curriculum_objectives_unit_in_tenant",
        ),
        sa.UniqueConstraint(
            "tenant_id", "id", name="uq_curriculum_objectives_tenant_id"
        ),
        sa.CheckConstraint(
            "char_length(statement) BETWEEN 1 AND 500",
            name="ck_curriculum_objectives_statement",
        ),
        sa.CheckConstraint(
            "position BETWEEN 0 AND 999", name="ck_curriculum_objectives_position"
        ),
    )
    op.create_index(
        "ix_curriculum_objectives_tenant_unit",
        "curriculum_objectives",
        ["tenant_id", "unit_id"],
    )
    op.create_table(
        "curriculum_indicators",
        sa.Column("id", sa.Uuid(), primary_key=True),
        sa.Column("tenant_id", sa.Uuid(), nullable=False),
        sa.Column("objective_id", sa.Uuid(), nullable=False),
        sa.Column("statement", sa.String(500), nullable=False),
        sa.Column("position", sa.SmallInteger(), nullable=False),
        sa.ForeignKeyConstraint(
            ["tenant_id"], ["tenants.id"], name="fk_curriculum_indicators_tenant"
        ),
        sa.ForeignKeyConstraint(
            ["tenant_id", "objective_id"],
            ["curriculum_objectives.tenant_id", "curriculum_objectives.id"],
            name="fk_curriculum_indicators_objective_in_tenant",
        ),
        sa.UniqueConstraint(
            "tenant_id", "id", name="uq_curriculum_indicators_tenant_id"
        ),
        sa.CheckConstraint(
            "char_length(statement) BETWEEN 1 AND 500",
            name="ck_curriculum_indicators_statement",
        ),
        sa.CheckConstraint(
            "position BETWEEN 0 AND 999", name="ck_curriculum_indicators_position"
        ),
    )
    op.create_index(
        "ix_curriculum_indicators_tenant_objective",
        "curriculum_indicators",
        ["tenant_id", "objective_id"],
    )


def downgrade() -> None:
    op.drop_table("curriculum_indicators")
    op.drop_table("curriculum_objectives")
    op.drop_table("curriculum_units")
    op.drop_table("curriculum_versions")
