"""Add the tenant-scoped question bank with immutable versions."""

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision = "0008_questions"
down_revision = "0007_invitations"
branch_labels = None
depends_on = None

_TYPES = (
    "'single_choice', 'multiple_choice', 'true_false', 'short_answer', "
    "'numeric', 'fill_blank', 'matching', 'ordering'"
)
_BLOOMS = "'remember', 'understand', 'apply', 'analyze', 'evaluate', 'create'"


def upgrade() -> None:
    op.create_table(
        "questions",
        sa.Column("id", sa.Uuid(), primary_key=True),
        sa.Column("tenant_id", sa.Uuid(), nullable=False),
        sa.Column("subject_id", sa.Uuid(), nullable=False),
        sa.Column("owner_user_id", sa.Uuid(), nullable=False),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            nullable=False,
            server_default=sa.func.now(),
        ),
        sa.ForeignKeyConstraint(
            ["tenant_id"], ["tenants.id"], name="fk_questions_tenant"
        ),
        sa.ForeignKeyConstraint(
            ["owner_user_id"], ["users.id"], name="fk_questions_owner"
        ),
        sa.ForeignKeyConstraint(
            ["tenant_id", "subject_id"],
            ["subjects.tenant_id", "subjects.id"],
            name="fk_questions_subject_in_tenant",
        ),
        sa.UniqueConstraint("tenant_id", "id", name="uq_questions_tenant_id"),
    )
    op.create_index(
        "ix_questions_tenant_subject_owner",
        "questions",
        ["tenant_id", "subject_id", "owner_user_id"],
    )
    op.create_table(
        "question_versions",
        sa.Column("id", sa.Uuid(), primary_key=True),
        sa.Column("tenant_id", sa.Uuid(), nullable=False),
        sa.Column("question_id", sa.Uuid(), nullable=False),
        sa.Column("version", sa.Integer(), nullable=False),
        sa.Column("type", sa.String(32), nullable=False),
        sa.Column("stem", sa.Text(), nullable=False),
        sa.Column("body", postgresql.JSONB(), nullable=False),
        sa.Column("answer_key", postgresql.JSONB(), nullable=False),
        sa.Column("points", sa.Numeric(6, 2), nullable=False),
        sa.Column("bloom", sa.String(16), nullable=False),
        sa.Column("difficulty", sa.SmallInteger(), nullable=False),
        sa.Column("tags", postgresql.JSONB(), nullable=False),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            nullable=False,
            server_default=sa.func.now(),
        ),
        sa.ForeignKeyConstraint(
            ["tenant_id"], ["tenants.id"], name="fk_question_versions_tenant"
        ),
        sa.ForeignKeyConstraint(
            ["tenant_id", "question_id"],
            ["questions.tenant_id", "questions.id"],
            name="fk_question_versions_question_in_tenant",
        ),
        sa.UniqueConstraint(
            "tenant_id",
            "question_id",
            "version",
            name="uq_question_versions_tenant_question_version",
        ),
        sa.UniqueConstraint("tenant_id", "id", name="uq_question_versions_tenant_id"),
        sa.CheckConstraint("version >= 1", name="ck_question_versions_version"),
        sa.CheckConstraint(f"type IN ({_TYPES})", name="ck_question_versions_type"),
        sa.CheckConstraint(
            "points > 0 AND points <= 100", name="ck_question_versions_points"
        ),
        sa.CheckConstraint(f"bloom IN ({_BLOOMS})", name="ck_question_versions_bloom"),
        sa.CheckConstraint(
            "difficulty BETWEEN 1 AND 5", name="ck_question_versions_difficulty"
        ),
        sa.CheckConstraint(
            "jsonb_typeof(body) = 'object'", name="ck_question_versions_body"
        ),
        sa.CheckConstraint(
            "jsonb_typeof(answer_key) = 'object'",
            name="ck_question_versions_answer_key",
        ),
        sa.CheckConstraint(
            "jsonb_typeof(tags) = 'array'", name="ck_question_versions_tags"
        ),
    )


def downgrade() -> None:
    op.drop_table("question_versions")
    op.drop_table("questions")
