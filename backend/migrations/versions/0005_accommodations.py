"""Add optional enrollment accommodations without diagnosis fields."""

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision = "0005_accommodations"
down_revision = "0004_roster"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column(
        "enrollments",
        sa.Column(
            "accommodation",
            postgresql.JSONB(),
            nullable=False,
            server_default=sa.text("'{}'::jsonb"),
        ),
    )
    op.create_check_constraint(
        "ck_enrollments_accommodation_object",
        "enrollments",
        "jsonb_typeof(accommodation) = 'object'",
    )


def downgrade() -> None:
    op.drop_constraint(
        "ck_enrollments_accommodation_object", "enrollments", type_="check"
    )
    op.drop_column("enrollments", "accommodation")
