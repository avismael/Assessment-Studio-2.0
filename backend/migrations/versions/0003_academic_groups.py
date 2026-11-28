"""Add institution-scoped subjects and groups."""

import sqlalchemy as sa
from alembic import op

revision = "0003_academic_groups"
down_revision = "0002_staff_access"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "subjects",
        sa.Column("id", sa.Uuid(), primary_key=True),
        sa.Column("tenant_id", sa.Uuid(), nullable=False),
        sa.Column("code", sa.String(32), nullable=False),
        sa.Column("name", sa.String(160), nullable=False),
        sa.ForeignKeyConstraint(
            ["tenant_id"], ["tenants.id"], name="fk_subjects_tenant"
        ),
        sa.UniqueConstraint("tenant_id", "id", name="uq_subjects_tenant_id"),
        sa.UniqueConstraint("tenant_id", "code", name="uq_subjects_tenant_code"),
    )
    op.create_table(
        "groups",
        sa.Column("id", sa.Uuid(), primary_key=True),
        sa.Column("tenant_id", sa.Uuid(), nullable=False),
        sa.Column("subject_id", sa.Uuid(), nullable=False),
        sa.Column("owner_user_id", sa.Uuid(), nullable=False),
        sa.Column("school_year", sa.SmallInteger(), nullable=False),
        sa.Column("grade", sa.String(32), nullable=False),
        sa.Column("section", sa.String(32), nullable=False),
        sa.ForeignKeyConstraint(
            ["tenant_id", "subject_id"],
            ["subjects.tenant_id", "subjects.id"],
            name="fk_groups_subject_in_tenant",
        ),
        sa.ForeignKeyConstraint(
            ["owner_user_id"], ["users.id"], name="fk_groups_owner"
        ),
        sa.UniqueConstraint("tenant_id", "id", name="uq_groups_tenant_id"),
        sa.CheckConstraint(
            "school_year BETWEEN 1 AND 9999", name="ck_groups_school_year"
        ),
    )
    op.create_index("ix_groups_tenant_year", "groups", ["tenant_id", "school_year"])
    op.create_index("ix_groups_tenant_subject", "groups", ["tenant_id", "subject_id"])


def downgrade() -> None:
    op.drop_table("groups")
    op.drop_table("subjects")
