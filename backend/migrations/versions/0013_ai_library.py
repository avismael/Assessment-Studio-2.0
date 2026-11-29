"""Add AI jobs, candidates, curated library items and daily quota usage."""

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision = "0013_ai_library"
down_revision = "0012_support"
branch_labels = None
depends_on = None

_TYPES = (
    "'single_choice', 'multiple_choice', 'true_false', 'short_answer', "
    "'numeric', 'fill_blank', 'matching', 'ordering'"
)
_BLOOMS = "'remember', 'understand', 'apply', 'analyze', 'evaluate', 'create'"
_KINDS = "'generate_items', 'suggest_grade'"
_JOB_STATUSES = "'queued', 'running', 'succeeded', 'failed', 'cancelled'"
_CANDIDATE_STATUSES = "'proposed', 'accepted', 'rejected'"
_LIBRARY_STATUSES = "'draft', 'in_review', 'approved', 'rejected'"


def upgrade() -> None:
    op.create_table(
        "ai_jobs",
        sa.Column("id", sa.Uuid(), primary_key=True),
        sa.Column("tenant_id", sa.Uuid(), nullable=False),
        sa.Column("kind", sa.String(32), nullable=False),
        sa.Column("status", sa.String(16), nullable=False, server_default="queued"),
        sa.Column("actor_user_id", sa.Uuid(), nullable=False),
        sa.Column("request", postgresql.JSONB(), nullable=False),
        sa.Column("result", postgresql.JSONB(), nullable=True),
        sa.Column("error_code", sa.String(64), nullable=True),
        sa.Column("attempts", sa.Integer(), nullable=False, server_default="1"),
        sa.Column("latency_ms", sa.Integer(), nullable=True),
        sa.Column("tokens", sa.Integer(), nullable=True),
        sa.Column("cost_micros", sa.Integer(), nullable=True),
        sa.Column("correlation_id", sa.Uuid(), nullable=False),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            nullable=False,
            server_default=sa.func.now(),
        ),
        sa.Column("started_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("finished_at", sa.DateTime(timezone=True), nullable=True),
        sa.ForeignKeyConstraint(
            ["tenant_id"], ["tenants.id"], name="fk_ai_jobs_tenant"
        ),
        sa.ForeignKeyConstraint(
            ["actor_user_id"], ["users.id"], name="fk_ai_jobs_actor"
        ),
        sa.UniqueConstraint("tenant_id", "id", name="uq_ai_jobs_tenant_id"),
        sa.CheckConstraint(f"kind IN ({_KINDS})", name="ck_ai_jobs_kind"),
        sa.CheckConstraint(f"status IN ({_JOB_STATUSES})", name="ck_ai_jobs_status"),
        sa.CheckConstraint("attempts >= 1", name="ck_ai_jobs_attempts"),
        sa.CheckConstraint(
            "latency_ms IS NULL OR latency_ms >= 0", name="ck_ai_jobs_latency"
        ),
        sa.CheckConstraint("tokens IS NULL OR tokens >= 0", name="ck_ai_jobs_tokens"),
        sa.CheckConstraint(
            "cost_micros IS NULL OR cost_micros >= 0", name="ck_ai_jobs_cost"
        ),
        sa.CheckConstraint(
            "jsonb_typeof(request) = 'object'", name="ck_ai_jobs_request"
        ),
        sa.CheckConstraint(
            "result IS NULL OR jsonb_typeof(result) = 'object'",
            name="ck_ai_jobs_result",
        ),
        sa.CheckConstraint(
            "error_code IS NULL OR char_length(btrim(error_code)) BETWEEN 1 AND 64",
            name="ck_ai_jobs_error_code",
        ),
    )
    op.create_index(
        "ix_ai_jobs_tenant_status_created",
        "ai_jobs",
        ["tenant_id", "status", "created_at"],
    )
    op.create_index(
        "ix_ai_jobs_tenant_actor", "ai_jobs", ["tenant_id", "actor_user_id"]
    )

    op.create_table(
        "ai_candidates",
        sa.Column("id", sa.Uuid(), primary_key=True),
        sa.Column("tenant_id", sa.Uuid(), nullable=False),
        sa.Column("job_id", sa.Uuid(), nullable=False),
        sa.Column("position", sa.Integer(), nullable=False),
        sa.Column("payload", postgresql.JSONB(), nullable=False),
        sa.Column("status", sa.String(16), nullable=False, server_default="proposed"),
        sa.Column("edited", sa.Boolean(), nullable=False, server_default=sa.false()),
        sa.Column("question_id", sa.Uuid(), nullable=True),
        sa.Column("question_version_id", sa.Uuid(), nullable=True),
        sa.Column("decided_by", sa.Uuid(), nullable=True),
        sa.Column("decided_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("rationale", sa.String(500), nullable=True),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            nullable=False,
            server_default=sa.func.now(),
        ),
        sa.ForeignKeyConstraint(
            ["tenant_id"], ["tenants.id"], name="fk_ai_candidates_tenant"
        ),
        sa.ForeignKeyConstraint(
            ["tenant_id", "job_id"],
            ["ai_jobs.tenant_id", "ai_jobs.id"],
            name="fk_ai_candidates_job_in_tenant",
        ),
        sa.ForeignKeyConstraint(
            ["tenant_id", "question_id"],
            ["questions.tenant_id", "questions.id"],
            name="fk_ai_candidates_question_in_tenant",
        ),
        sa.ForeignKeyConstraint(
            ["tenant_id", "question_version_id"],
            ["question_versions.tenant_id", "question_versions.id"],
            name="fk_ai_candidates_version_in_tenant",
        ),
        sa.ForeignKeyConstraint(
            ["decided_by"], ["users.id"], name="fk_ai_candidates_decided_by"
        ),
        sa.UniqueConstraint(
            "tenant_id",
            "job_id",
            "position",
            name="uq_ai_candidates_tenant_job_position",
        ),
        sa.CheckConstraint("position >= 0", name="ck_ai_candidates_position"),
        sa.CheckConstraint(
            f"status IN ({_CANDIDATE_STATUSES})", name="ck_ai_candidates_status"
        ),
        sa.CheckConstraint(
            "jsonb_typeof(payload) = 'object'", name="ck_ai_candidates_payload"
        ),
        sa.CheckConstraint(
            "rationale IS NULL OR char_length(btrim(rationale)) BETWEEN 1 AND 500",
            name="ck_ai_candidates_rationale",
        ),
        sa.CheckConstraint(
            "(status = 'accepted') = (question_id IS NOT NULL)",
            name="ck_ai_candidates_accepted_question",
        ),
        sa.CheckConstraint(
            "(status = 'accepted') = (question_version_id IS NOT NULL)",
            name="ck_ai_candidates_accepted_version",
        ),
        sa.CheckConstraint(
            "(status = 'proposed') = (decided_by IS NULL)",
            name="ck_ai_candidates_decided_by",
        ),
        sa.CheckConstraint(
            "(status = 'proposed') = (decided_at IS NULL)",
            name="ck_ai_candidates_decided_at",
        ),
    )

    op.create_table(
        "library_items",
        sa.Column("id", sa.Uuid(), primary_key=True),
        sa.Column("tenant_id", sa.Uuid(), nullable=False),
        sa.Column("subject_id", sa.Uuid(), nullable=False),
        sa.Column("created_by", sa.Uuid(), nullable=False),
        sa.Column("type", sa.String(32), nullable=False),
        sa.Column("stem", sa.Text(), nullable=False),
        sa.Column("body", postgresql.JSONB(), nullable=False),
        sa.Column("answer_key", postgresql.JSONB(), nullable=False),
        sa.Column("points", sa.Numeric(6, 2), nullable=False),
        sa.Column("bloom", sa.String(16), nullable=False),
        sa.Column("difficulty", sa.SmallInteger(), nullable=False),
        sa.Column("tags", postgresql.ARRAY(sa.Text()), nullable=False),
        sa.Column("license", sa.String(64), nullable=False),
        sa.Column("alt_text", sa.String(500), nullable=True),
        sa.Column("source", sa.String(300), nullable=True),
        sa.Column("status", sa.String(16), nullable=False, server_default="draft"),
        sa.Column("reviewed_by", sa.Uuid(), nullable=True),
        sa.Column("reviewed_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("review_note", sa.String(500), nullable=True),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            nullable=False,
            server_default=sa.func.now(),
        ),
        sa.Column(
            "updated_at",
            sa.DateTime(timezone=True),
            nullable=False,
            server_default=sa.func.now(),
        ),
        sa.ForeignKeyConstraint(
            ["tenant_id"], ["tenants.id"], name="fk_library_items_tenant"
        ),
        sa.ForeignKeyConstraint(
            ["tenant_id", "subject_id"],
            ["subjects.tenant_id", "subjects.id"],
            name="fk_library_items_subject_in_tenant",
        ),
        sa.ForeignKeyConstraint(
            ["created_by"], ["users.id"], name="fk_library_items_created_by"
        ),
        sa.ForeignKeyConstraint(
            ["reviewed_by"], ["users.id"], name="fk_library_items_reviewed_by"
        ),
        sa.CheckConstraint(f"type IN ({_TYPES})", name="ck_library_items_type"),
        sa.CheckConstraint(f"bloom IN ({_BLOOMS})", name="ck_library_items_bloom"),
        sa.CheckConstraint(
            "points > 0 AND points <= 100", name="ck_library_items_points"
        ),
        sa.CheckConstraint(
            "difficulty BETWEEN 1 AND 5", name="ck_library_items_difficulty"
        ),
        sa.CheckConstraint(
            "jsonb_typeof(body) = 'object'", name="ck_library_items_body"
        ),
        sa.CheckConstraint(
            "jsonb_typeof(answer_key) = 'object'",
            name="ck_library_items_answer_key",
        ),
        sa.CheckConstraint("cardinality(tags) <= 10", name="ck_library_items_tags"),
        sa.CheckConstraint(
            "char_length(btrim(license)) BETWEEN 1 AND 64",
            name="ck_library_items_license",
        ),
        sa.CheckConstraint(
            "alt_text IS NULL OR char_length(btrim(alt_text)) BETWEEN 1 AND 500",
            name="ck_library_items_alt_text",
        ),
        sa.CheckConstraint(
            "source IS NULL OR char_length(btrim(source)) BETWEEN 1 AND 300",
            name="ck_library_items_source",
        ),
        sa.CheckConstraint(
            f"status IN ({_LIBRARY_STATUSES})", name="ck_library_items_status"
        ),
        sa.CheckConstraint(
            "review_note IS NULL OR char_length(btrim(review_note)) BETWEEN 1 AND 500",
            name="ck_library_items_review_note",
        ),
        sa.CheckConstraint(
            "(status IN ('approved', 'rejected')) = (reviewed_by IS NOT NULL)",
            name="ck_library_items_reviewed_by",
        ),
        sa.CheckConstraint(
            "(status IN ('approved', 'rejected')) = (reviewed_at IS NOT NULL)",
            name="ck_library_items_reviewed_at",
        ),
    )
    op.create_index(
        "ix_library_items_tenant_status_subject",
        "library_items",
        ["tenant_id", "status", "subject_id"],
    )

    op.create_table(
        "ai_quota_usage",
        sa.Column("tenant_id", sa.Uuid(), nullable=False),
        sa.Column("day", sa.Date(), nullable=False),
        sa.Column("jobs", sa.Integer(), nullable=False, server_default="0"),
        sa.PrimaryKeyConstraint("tenant_id", "day", name="pk_ai_quota_usage"),
        sa.ForeignKeyConstraint(
            ["tenant_id"], ["tenants.id"], name="fk_ai_quota_usage_tenant"
        ),
        sa.CheckConstraint("jobs >= 0", name="ck_ai_quota_usage_jobs"),
    )


def downgrade() -> None:
    op.drop_table("ai_quota_usage")
    op.drop_index("ix_library_items_tenant_status_subject", table_name="library_items")
    op.drop_table("library_items")
    op.drop_table("ai_candidates")
    op.drop_index("ix_ai_jobs_tenant_actor", table_name="ai_jobs")
    op.drop_index("ix_ai_jobs_tenant_status_created", table_name="ai_jobs")
    op.drop_table("ai_jobs")
