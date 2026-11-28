"""Add grade revisions, attempt totals and append-only audit events."""

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision = "0011_grading"
down_revision = "0010_attempts"
branch_labels = None
depends_on = None

_APPEND_ONLY = """
CREATE FUNCTION reject_append_only_change() RETURNS trigger
LANGUAGE plpgsql AS $$
BEGIN
    RAISE EXCEPTION 'append-only table rejects %', TG_OP
        USING ERRCODE = 'check_violation';
END;
$$
"""


def upgrade() -> None:
    op.add_column(
        "attempts", sa.Column("earned_points", sa.Numeric(8, 2), nullable=True)
    )
    op.add_column("attempts", sa.Column("max_points", sa.Numeric(8, 2), nullable=True))
    op.add_column("attempts", sa.Column("score", sa.Numeric(4, 1), nullable=True))
    op.add_column(
        "attempts", sa.Column("graded_at", sa.DateTime(timezone=True), nullable=True)
    )
    op.create_check_constraint(
        "ck_attempts_earned_non_negative",
        "attempts",
        "earned_points IS NULL OR earned_points >= 0",
    )
    op.create_check_constraint(
        "ck_attempts_total_max_positive",
        "attempts",
        "max_points IS NULL OR max_points > 0",
    )
    op.create_check_constraint(
        "ck_attempts_score_range",
        "attempts",
        "score IS NULL OR (score >= 0 AND score <= 10)",
    )
    op.create_check_constraint(
        "ck_attempts_totals_paired",
        "attempts",
        "(earned_points IS NULL) = (max_points IS NULL)",
    )
    op.create_check_constraint(
        "ck_attempts_earned_within_max",
        "attempts",
        "earned_points IS NULL OR max_points IS NULL OR max_points <= 0 "
        "OR earned_points <= max_points",
    )
    op.create_check_constraint(
        "ck_attempts_score_formula",
        "attempts",
        "score IS NULL OR score < 0 OR score > 10 OR max_points IS NULL "
        "OR max_points <= 0 OR earned_points IS NULL "
        "OR score = round(10 * earned_points / max_points, 1)",
    )
    # The composite foreign key below needs a unique target on answers.
    op.create_unique_constraint("uq_answers_tenant_id", "answers", ["tenant_id", "id"])
    op.create_table(
        "grade_revisions",
        sa.Column("id", sa.Uuid(), primary_key=True),
        sa.Column("tenant_id", sa.Uuid(), nullable=False),
        sa.Column("answer_id", sa.Uuid(), nullable=False),
        sa.Column("points", sa.Numeric(6, 2), nullable=True),
        sa.Column("source", sa.String(16), nullable=False),
        sa.Column("rationale", sa.String(500), nullable=True),
        sa.Column("reviewer_id", sa.Uuid(), nullable=True),
        sa.Column("status", sa.String(16), nullable=False),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            nullable=False,
            server_default=sa.func.now(),
        ),
        sa.ForeignKeyConstraint(
            ["tenant_id"], ["tenants.id"], name="fk_grade_revisions_tenant"
        ),
        sa.ForeignKeyConstraint(
            ["tenant_id", "answer_id"],
            ["answers.tenant_id", "answers.id"],
            name="fk_grade_revisions_answer_in_tenant",
        ),
        sa.ForeignKeyConstraint(
            ["reviewer_id"], ["users.id"], name="fk_grade_revisions_reviewer"
        ),
        sa.CheckConstraint(
            "source IN ('objective', 'manual')", name="ck_grade_revisions_source"
        ),
        sa.CheckConstraint(
            "status IN ('pending', 'confirmed')", name="ck_grade_revisions_status"
        ),
        sa.CheckConstraint(
            "points IS NULL OR points >= 0", name="ck_grade_revisions_points"
        ),
        sa.CheckConstraint(
            "status <> 'pending' OR points IS NULL",
            name="ck_grade_revisions_pending_points",
        ),
        sa.CheckConstraint(
            "status <> 'confirmed' OR points IS NOT NULL",
            name="ck_grade_revisions_confirmed_points",
        ),
        sa.CheckConstraint(
            "source <> 'manual' OR (rationale IS NOT NULL "
            "AND char_length(btrim(rationale)) >= 1)",
            name="ck_grade_revisions_manual_rationale",
        ),
        sa.CheckConstraint(
            "char_length(btrim(source)) >= 1", name="ck_grade_revisions_source_text"
        ),
    )
    op.create_index(
        "ix_grade_revisions_tenant_answer",
        "grade_revisions",
        ["tenant_id", "answer_id"],
    )
    op.create_table(
        "audit_events",
        sa.Column("id", sa.Uuid(), primary_key=True),
        sa.Column("tenant_id", sa.Uuid(), nullable=False),
        sa.Column("actor_user_id", sa.Uuid(), nullable=True),
        sa.Column("action", sa.String(64), nullable=False),
        sa.Column("target_type", sa.String(32), nullable=False),
        sa.Column("target_id", sa.Uuid(), nullable=True),
        sa.Column("result", sa.String(16), nullable=False),
        sa.Column("correlation_id", sa.Uuid(), nullable=False),
        sa.Column(
            "metadata",
            postgresql.JSONB(),
            nullable=False,
            server_default=sa.text("'{}'::jsonb"),
        ),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            nullable=False,
            server_default=sa.func.now(),
        ),
        sa.ForeignKeyConstraint(
            ["tenant_id"], ["tenants.id"], name="fk_audit_events_tenant"
        ),
        sa.ForeignKeyConstraint(
            ["actor_user_id"], ["users.id"], name="fk_audit_events_actor"
        ),
        sa.CheckConstraint(
            "char_length(btrim(action)) BETWEEN 1 AND 64",
            name="ck_audit_events_action",
        ),
        sa.CheckConstraint(
            "char_length(btrim(target_type)) BETWEEN 1 AND 32",
            name="ck_audit_events_target_type",
        ),
        sa.CheckConstraint(
            "char_length(btrim(result)) BETWEEN 1 AND 16",
            name="ck_audit_events_result",
        ),
        sa.CheckConstraint(
            "jsonb_typeof(metadata) = 'object'", name="ck_audit_events_metadata"
        ),
    )
    op.create_index(
        "ix_audit_events_tenant_created_at",
        "audit_events",
        ["tenant_id", "created_at"],
    )
    op.create_index(
        "ix_audit_events_tenant_target",
        "audit_events",
        ["tenant_id", "target_type", "target_id"],
    )
    op.execute(_APPEND_ONLY)
    op.execute(
        "CREATE TRIGGER grade_revisions_reject_change "
        "BEFORE UPDATE OR DELETE ON grade_revisions "
        "FOR EACH ROW EXECUTE FUNCTION reject_append_only_change()"
    )
    op.execute(
        "CREATE TRIGGER audit_events_reject_change "
        "BEFORE UPDATE OR DELETE ON audit_events "
        "FOR EACH ROW EXECUTE FUNCTION reject_append_only_change()"
    )


def downgrade() -> None:
    op.execute("DROP TRIGGER audit_events_reject_change ON audit_events")
    op.execute("DROP TRIGGER grade_revisions_reject_change ON grade_revisions")
    op.execute("DROP FUNCTION reject_append_only_change()")
    op.drop_table("audit_events")
    op.drop_table("grade_revisions")
    op.drop_constraint("uq_answers_tenant_id", "answers", type_="unique")
    op.drop_constraint("ck_attempts_score_formula", "attempts", type_="check")
    op.drop_constraint("ck_attempts_earned_within_max", "attempts", type_="check")
    op.drop_constraint("ck_attempts_totals_paired", "attempts", type_="check")
    op.drop_constraint("ck_attempts_score_range", "attempts", type_="check")
    op.drop_constraint("ck_attempts_total_max_positive", "attempts", type_="check")
    op.drop_constraint("ck_attempts_earned_non_negative", "attempts", type_="check")
    op.drop_column("attempts", "graded_at")
    op.drop_column("attempts", "score")
    op.drop_column("attempts", "max_points")
    op.drop_column("attempts", "earned_points")
