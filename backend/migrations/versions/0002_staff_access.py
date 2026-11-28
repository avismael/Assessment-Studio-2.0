"""Scope staff sessions to an institution and add shared login limits."""

import sqlalchemy as sa
from alembic import op

revision = "0002_staff_access"
down_revision = "0001_identity"
branch_labels = None
depends_on = None


def upgrade() -> None:
    # Legacy rows are kept, but cannot authenticate without a tenant.
    op.add_column("staff_sessions", sa.Column("tenant_id", sa.Uuid()))
    op.create_foreign_key(
        "fk_staff_sessions_tenant", "staff_sessions", "tenants", ["tenant_id"], ["id"]
    )
    op.create_table(
        "staff_login_limits",
        sa.Column("peer_digest", sa.LargeBinary(), primary_key=True),
        sa.Column("window_started", sa.DateTime(timezone=True), nullable=False),
        sa.Column("attempts", sa.Integer(), nullable=False),
    )


def downgrade() -> None:
    op.drop_table("staff_login_limits")
    op.drop_constraint("fk_staff_sessions_tenant", "staff_sessions", type_="foreignkey")
    op.drop_column("staff_sessions", "tenant_id")
