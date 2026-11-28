"""Add tenant-scoped staff invitations with one-time hashed tokens."""

import sqlalchemy as sa
from alembic import op

revision = "0007_invitations"
down_revision = "0006_curriculum"
branch_labels = None
depends_on = None

_INVITABLE_ROLES = "'director', 'teacher', 'supervisor', 'committee', 'curator'"


def upgrade() -> None:
    op.create_table(
        "invitations",
        sa.Column("id", sa.Uuid(), primary_key=True),
        sa.Column("tenant_id", sa.Uuid(), nullable=False),
        sa.Column("email_normalized", sa.String(254), nullable=False),
        sa.Column("role", sa.String(40), nullable=False),
        sa.Column("token_digest", sa.LargeBinary(), nullable=False),
        sa.Column("created_by", sa.Uuid(), nullable=False),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            nullable=False,
            server_default=sa.func.now(),
        ),
        sa.Column("expires_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("accepted_at", sa.DateTime(timezone=True)),
        sa.Column("accepted_user_id", sa.Uuid()),
        sa.ForeignKeyConstraint(
            ["tenant_id"], ["tenants.id"], name="fk_invitations_tenant"
        ),
        sa.ForeignKeyConstraint(
            ["created_by"], ["users.id"], name="fk_invitations_created_by"
        ),
        sa.ForeignKeyConstraint(
            ["accepted_user_id"], ["users.id"], name="fk_invitations_accepted_user"
        ),
        sa.UniqueConstraint("token_digest", name="uq_invitations_token_digest"),
        sa.CheckConstraint(
            "octet_length(token_digest) = 32", name="ck_invitations_digest"
        ),
        sa.CheckConstraint(f"role IN ({_INVITABLE_ROLES})", name="ck_invitations_role"),
        sa.CheckConstraint(
            "(accepted_at IS NULL) = (accepted_user_id IS NULL)",
            name="ck_invitations_acceptance",
        ),
    )
    op.create_index(
        "uq_invitations_pending",
        "invitations",
        ["tenant_id", "email_normalized", "role"],
        unique=True,
        postgresql_where=sa.text("accepted_at IS NULL"),
    )
    op.create_index(
        "ix_invitations_tenant_email",
        "invitations",
        ["tenant_id", "email_normalized"],
    )


def downgrade() -> None:
    op.drop_table("invitations")
