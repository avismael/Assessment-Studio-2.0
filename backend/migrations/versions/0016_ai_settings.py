"""Add per-tenant AI settings: provider choice and daily job quota.

Only the institution's preferences live here. API keys, tokens and model
names stay in the deployment and never enter the database or the API.
"""

import sqlalchemy as sa
from alembic import op

revision = "0016_ai_settings"
down_revision = "0015_analytics"
branch_labels = None
depends_on = None

_PROVIDERS = "'disabled', 'synthetic'"


def upgrade() -> None:
    op.create_table(
        "ai_settings",
        sa.Column("tenant_id", sa.Uuid(), nullable=False),
        sa.Column("provider", sa.String(16), nullable=True),
        sa.Column("daily_job_quota", sa.Integer(), nullable=True),
        sa.Column("updated_by", sa.Uuid(), nullable=False),
        sa.Column(
            "updated_at",
            sa.DateTime(timezone=True),
            nullable=False,
            server_default=sa.func.now(),
        ),
        sa.PrimaryKeyConstraint("tenant_id", name="pk_ai_settings"),
        sa.ForeignKeyConstraint(
            ["tenant_id"], ["tenants.id"], name="fk_ai_settings_tenant"
        ),
        sa.ForeignKeyConstraint(
            ["updated_by"], ["users.id"], name="fk_ai_settings_updated_by"
        ),
        sa.CheckConstraint(
            f"provider IS NULL OR provider IN ({_PROVIDERS})",
            name="ck_ai_settings_provider",
        ),
        sa.CheckConstraint(
            "daily_job_quota IS NULL OR daily_job_quota BETWEEN 0 AND 10000",
            name="ck_ai_settings_daily_job_quota",
        ),
    )


def downgrade() -> None:
    op.drop_table("ai_settings")
