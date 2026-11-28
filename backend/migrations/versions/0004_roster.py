"""Add tenant students and group enrollments for roster import."""

import sqlalchemy as sa
from alembic import op

revision = "0004_roster"
down_revision = "0003_academic_groups"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "students",
        sa.Column("id", sa.Uuid(), primary_key=True),
        sa.Column("tenant_id", sa.Uuid(), nullable=False),
        sa.Column("external_id", sa.String(32), nullable=False),
        sa.Column("first_name", sa.String(100), nullable=False),
        sa.Column("last_name", sa.String(100), nullable=False),
        sa.ForeignKeyConstraint(
            ["tenant_id"], ["tenants.id"], name="fk_students_tenant"
        ),
        sa.UniqueConstraint(
            "tenant_id", "external_id", name="uq_students_tenant_external"
        ),
        sa.UniqueConstraint("tenant_id", "id", name="uq_students_tenant_id"),
        sa.CheckConstraint(
            "char_length(external_id) BETWEEN 1 AND 32", name="ck_students_external_id"
        ),
        sa.CheckConstraint(
            "char_length(first_name) BETWEEN 1 AND 100", name="ck_students_first_name"
        ),
        sa.CheckConstraint(
            "char_length(last_name) BETWEEN 1 AND 100", name="ck_students_last_name"
        ),
    )
    op.create_index("ix_students_tenant", "students", ["tenant_id"])
    op.create_table(
        "enrollments",
        sa.Column("id", sa.Uuid(), primary_key=True),
        sa.Column("tenant_id", sa.Uuid(), nullable=False),
        sa.Column("group_id", sa.Uuid(), nullable=False),
        sa.Column("student_id", sa.Uuid(), nullable=False),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            nullable=False,
            server_default=sa.func.now(),
        ),
        sa.ForeignKeyConstraint(
            ["tenant_id"], ["tenants.id"], name="fk_enrollments_tenant"
        ),
        sa.ForeignKeyConstraint(
            ["tenant_id", "group_id"],
            ["groups.tenant_id", "groups.id"],
            name="fk_enrollments_group_in_tenant",
        ),
        sa.ForeignKeyConstraint(
            ["tenant_id", "student_id"],
            ["students.tenant_id", "students.id"],
            name="fk_enrollments_student_in_tenant",
        ),
        sa.UniqueConstraint(
            "tenant_id", "group_id", "student_id", name="uq_enrollments_group_student"
        ),
    )
    op.create_index(
        "ix_enrollments_tenant_group", "enrollments", ["tenant_id", "group_id"]
    )


def downgrade() -> None:
    op.drop_table("enrollments")
    op.drop_table("students")
