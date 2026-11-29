"""Add gradebook policies, gradebook entries and review drafts."""

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision = "0015_analytics"
down_revision = "0014_hybrid"
branch_labels = None
depends_on = None

_SOURCES = "'evaluation', 'manual', 'recovery'"
_STATUSES = "'absent', 'pending', 'confirmed'"

_WEIGHTS_TOTAL = """
CREATE FUNCTION grading_policy_weight_total(weights jsonb) RETURNS numeric
LANGUAGE sql IMMUTABLE AS $$
    SELECT COALESCE(
        sum(
            CASE
                WHEN jsonb_typeof(entry) = 'object'
                 AND jsonb_typeof(entry -> 'weight') = 'number'
                THEN (entry ->> 'weight')::numeric
                ELSE 0
            END
        ),
        0
    )
    FROM jsonb_array_elements(
        CASE WHEN jsonb_typeof(weights) = 'array' THEN weights ELSE '[]'::jsonb END
    ) AS entry
$$
"""


def upgrade() -> None:
    op.execute(_WEIGHTS_TOTAL)
    op.create_table(
        "grading_policies",
        sa.Column("id", sa.Uuid(), primary_key=True),
        sa.Column("tenant_id", sa.Uuid(), nullable=False),
        sa.Column("period_label", sa.String(64), nullable=False),
        sa.Column("version", sa.Integer(), nullable=False),
        sa.Column("status", sa.String(16), nullable=False),
        sa.Column("weights", postgresql.JSONB(), nullable=False),
        sa.Column(
            "absent_as_zero",
            sa.Boolean(),
            nullable=False,
            server_default=sa.text("false"),
        ),
        sa.Column(
            "recovery_precedence",
            sa.String(16),
            nullable=False,
            server_default="original",
        ),
        sa.Column("created_by", sa.Uuid(), nullable=False),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            nullable=False,
            server_default=sa.func.now(),
        ),
        sa.Column("published_at", sa.DateTime(timezone=True), nullable=True),
        sa.ForeignKeyConstraint(
            ["tenant_id"], ["tenants.id"], name="fk_grading_policies_tenant"
        ),
        sa.ForeignKeyConstraint(
            ["created_by"], ["users.id"], name="fk_grading_policies_created_by"
        ),
        sa.UniqueConstraint("tenant_id", "id", name="uq_grading_policies_tenant_id"),
        sa.UniqueConstraint(
            "tenant_id",
            "period_label",
            "version",
            name="uq_grading_policies_tenant_period_version",
        ),
        sa.CheckConstraint("version >= 1", name="ck_grading_policies_version"),
        sa.CheckConstraint(
            "status IN ('draft', 'published')", name="ck_grading_policies_status"
        ),
        sa.CheckConstraint(
            "recovery_precedence IN ('original', 'recovery')",
            name="ck_grading_policies_recovery_precedence",
        ),
        sa.CheckConstraint(
            "char_length(btrim(period_label)) BETWEEN 1 AND 64",
            name="ck_grading_policies_period",
        ),
        sa.CheckConstraint(
            "jsonb_typeof(weights) = 'array'",
            name="ck_grading_policies_weights_type",
        ),
        sa.CheckConstraint(
            "jsonb_typeof(weights) <> 'array' "
            "OR jsonb_array_length(weights) BETWEEN 1 AND 32",
            name="ck_grading_policies_weights_min",
        ),
        sa.CheckConstraint(
            "jsonb_typeof(weights) <> 'array' "
            "OR NOT jsonb_path_exists("
            "weights, '$[*] ? (@.type() != \"object\")')",
            name="ck_grading_policies_weights_objects",
        ),
        sa.CheckConstraint(
            "status <> 'published' OR grading_policy_weight_total(weights) = 100",
            name="ck_grading_policies_weight_total",
        ),
        sa.CheckConstraint(
            "(status = 'published') = (published_at IS NOT NULL)",
            name="ck_grading_policies_published_at",
        ),
    )
    op.create_index(
        "ix_grading_policies_tenant_period",
        "grading_policies",
        ["tenant_id", "period_label"],
    )
    op.create_index(
        "uq_grading_policies_published_period",
        "grading_policies",
        ["tenant_id", "period_label"],
        unique=True,
        postgresql_where=sa.text("status = 'published'"),
    )
    op.create_table(
        "gradebook_entries",
        sa.Column("id", sa.Uuid(), primary_key=True),
        sa.Column("tenant_id", sa.Uuid(), nullable=False),
        sa.Column("policy_id", sa.Uuid(), nullable=True),
        sa.Column("student_id", sa.Uuid(), nullable=False),
        sa.Column("period_label", sa.String(64), nullable=False),
        sa.Column("category", sa.String(32), nullable=False),
        sa.Column("source", sa.String(16), nullable=False),
        sa.Column("assignment_id", sa.Uuid(), nullable=True),
        sa.Column("attempt_id", sa.Uuid(), nullable=True),
        sa.Column("label", sa.String(120), nullable=False),
        sa.Column("points", sa.Numeric(6, 2), nullable=True),
        sa.Column("max_points", sa.Numeric(6, 2), nullable=False),
        sa.Column("status", sa.String(16), nullable=False),
        sa.Column("supersedes_id", sa.Uuid(), nullable=True),
        sa.Column("created_by", sa.Uuid(), nullable=False),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            nullable=False,
            server_default=sa.func.now(),
        ),
        sa.ForeignKeyConstraint(
            ["tenant_id"], ["tenants.id"], name="fk_gradebook_entries_tenant"
        ),
        sa.ForeignKeyConstraint(
            ["tenant_id", "policy_id"],
            ["grading_policies.tenant_id", "grading_policies.id"],
            name="fk_gradebook_entries_policy_in_tenant",
        ),
        sa.ForeignKeyConstraint(
            ["tenant_id", "student_id"],
            ["students.tenant_id", "students.id"],
            name="fk_gradebook_entries_student_in_tenant",
        ),
        sa.ForeignKeyConstraint(
            ["tenant_id", "assignment_id"],
            ["assignments.tenant_id", "assignments.id"],
            name="fk_gradebook_entries_assignment_in_tenant",
        ),
        sa.ForeignKeyConstraint(
            ["tenant_id", "attempt_id"],
            ["attempts.tenant_id", "attempts.id"],
            name="fk_gradebook_entries_attempt_in_tenant",
        ),
        sa.ForeignKeyConstraint(
            ["tenant_id", "supersedes_id"],
            ["gradebook_entries.tenant_id", "gradebook_entries.id"],
            name="fk_gradebook_entries_supersedes_in_tenant",
        ),
        sa.ForeignKeyConstraint(
            ["created_by"], ["users.id"], name="fk_gradebook_entries_created_by"
        ),
        sa.UniqueConstraint("tenant_id", "id", name="uq_gradebook_entries_tenant_id"),
        sa.CheckConstraint(
            "char_length(btrim(period_label)) BETWEEN 1 AND 64",
            name="ck_gradebook_entries_period",
        ),
        sa.CheckConstraint(
            "char_length(btrim(category)) BETWEEN 1 AND 32",
            name="ck_gradebook_entries_category",
        ),
        sa.CheckConstraint(
            f"source IN ({_SOURCES})", name="ck_gradebook_entries_source"
        ),
        sa.CheckConstraint(
            f"status IN ({_STATUSES})", name="ck_gradebook_entries_status"
        ),
        sa.CheckConstraint(
            "char_length(btrim(label)) BETWEEN 1 AND 120",
            name="ck_gradebook_entries_label",
        ),
        sa.CheckConstraint(
            "points IS NULL OR points >= 0", name="ck_gradebook_entries_points"
        ),
        sa.CheckConstraint("max_points > 0", name="ck_gradebook_entries_max_points"),
        sa.CheckConstraint(
            "points IS NULL OR points <= max_points",
            name="ck_gradebook_entries_points_within_max",
        ),
        sa.CheckConstraint(
            "(status = 'confirmed') = (points IS NOT NULL)",
            name="ck_gradebook_entries_status_points",
        ),
        sa.CheckConstraint(
            "source <> 'recovery' OR supersedes_id IS NOT NULL",
            name="ck_gradebook_entries_recovery",
        ),
        sa.CheckConstraint(
            "supersedes_id IS NULL OR supersedes_id <> id",
            name="ck_gradebook_entries_supersedes_self",
        ),
    )
    op.create_index(
        "ix_gradebook_entries_tenant_period_student",
        "gradebook_entries",
        ["tenant_id", "period_label", "student_id"],
    )
    op.create_index(
        "ix_gradebook_entries_tenant_supersedes",
        "gradebook_entries",
        ["tenant_id", "supersedes_id"],
    )
    op.create_table(
        "review_drafts",
        sa.Column("id", sa.Uuid(), primary_key=True),
        sa.Column("tenant_id", sa.Uuid(), nullable=False),
        sa.Column("assignment_id", sa.Uuid(), nullable=False),
        sa.Column("assessment_id", sa.Uuid(), nullable=False),
        sa.Column("variant_id", sa.Uuid(), nullable=True),
        sa.Column("created_by", sa.Uuid(), nullable=False),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            nullable=False,
            server_default=sa.func.now(),
        ),
        sa.Column("item_count", sa.Integer(), nullable=False),
        sa.Column("selection_hash", sa.CHAR(64), nullable=False),
        sa.ForeignKeyConstraint(
            ["tenant_id"], ["tenants.id"], name="fk_review_drafts_tenant"
        ),
        sa.ForeignKeyConstraint(
            ["tenant_id", "assignment_id"],
            ["assignments.tenant_id", "assignments.id"],
            name="fk_review_drafts_assignment_in_tenant",
        ),
        sa.ForeignKeyConstraint(
            ["tenant_id", "assessment_id"],
            ["assessments.tenant_id", "assessments.id"],
            name="fk_review_drafts_assessment_in_tenant",
        ),
        sa.ForeignKeyConstraint(
            ["tenant_id", "variant_id"],
            ["print_variants.tenant_id", "print_variants.id"],
            name="fk_review_drafts_variant_in_tenant",
        ),
        sa.ForeignKeyConstraint(
            ["created_by"], ["users.id"], name="fk_review_drafts_created_by"
        ),
        sa.UniqueConstraint("tenant_id", "id", name="uq_review_drafts_tenant_id"),
        sa.UniqueConstraint(
            "tenant_id",
            "assignment_id",
            "assessment_id",
            name="uq_review_drafts_tenant_assignment_assessment",
        ),
        sa.UniqueConstraint(
            "tenant_id",
            "assignment_id",
            "selection_hash",
            name="uq_review_drafts_tenant_assignment_selection",
        ),
        sa.CheckConstraint(
            "item_count BETWEEN 1 AND 500", name="ck_review_drafts_item_count"
        ),
        sa.CheckConstraint(
            "selection_hash ~ '^[0-9a-f]{64}$'",
            name="ck_review_drafts_selection_hash",
        ),
    )
    op.create_index(
        "ix_review_drafts_tenant_assignment",
        "review_drafts",
        ["tenant_id", "assignment_id"],
    )


def downgrade() -> None:
    op.drop_index("ix_review_drafts_tenant_assignment", table_name="review_drafts")
    op.drop_table("review_drafts")
    op.drop_index(
        "ix_gradebook_entries_tenant_supersedes", table_name="gradebook_entries"
    )
    op.drop_index(
        "ix_gradebook_entries_tenant_period_student", table_name="gradebook_entries"
    )
    op.drop_table("gradebook_entries")
    op.drop_index("uq_grading_policies_published_period", table_name="grading_policies")
    op.drop_index("ix_grading_policies_tenant_period", table_name="grading_policies")
    op.drop_table("grading_policies")
    op.execute("DROP FUNCTION grading_policy_weight_total(jsonb)")
