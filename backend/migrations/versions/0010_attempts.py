"""Add hashed enrollment PINs, access sessions, attempts and answers."""

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision = "0010_attempts"
down_revision = "0009_assessments"
branch_labels = None
depends_on = None

_ATTEMPT_STATUSES = "'active', 'submitted', 'expired', 'graded', 'under_review'"


def upgrade() -> None:
    # Composite foreign keys below need unique targets on the parent tables.
    op.create_unique_constraint(
        "uq_enrollments_tenant_id", "enrollments", ["tenant_id", "id"]
    )
    op.create_unique_constraint(
        "uq_assignments_tenant_id", "assignments", ["tenant_id", "id"]
    )
    op.create_table(
        "enrollment_pins",
        sa.Column("id", sa.Uuid(), primary_key=True),
        sa.Column("tenant_id", sa.Uuid(), nullable=False),
        sa.Column("enrollment_id", sa.Uuid(), nullable=False),
        sa.Column("pin_digest", sa.LargeBinary(), nullable=False),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            nullable=False,
            server_default=sa.func.now(),
        ),
        sa.Column("rotated_at", sa.DateTime(timezone=True), nullable=True),
        sa.ForeignKeyConstraint(
            ["tenant_id"], ["tenants.id"], name="fk_enrollment_pins_tenant"
        ),
        sa.ForeignKeyConstraint(
            ["tenant_id", "enrollment_id"],
            ["enrollments.tenant_id", "enrollments.id"],
            name="fk_enrollment_pins_enrollment_in_tenant",
        ),
        sa.UniqueConstraint("pin_digest", name="uq_enrollment_pins_digest"),
        sa.UniqueConstraint(
            "tenant_id", "enrollment_id", name="uq_enrollment_pins_tenant_enrollment"
        ),
        sa.CheckConstraint(
            "octet_length(pin_digest) = 32", name="ck_enrollment_pins_digest_length"
        ),
    )
    op.create_table(
        "access_sessions",
        sa.Column("id", sa.Uuid(), primary_key=True),
        sa.Column("tenant_id", sa.Uuid(), nullable=False),
        sa.Column("assignment_id", sa.Uuid(), nullable=False),
        sa.Column("enrollment_id", sa.Uuid(), nullable=False),
        sa.Column("student_id", sa.Uuid(), nullable=False),
        sa.Column("token_digest", sa.LargeBinary(), nullable=False),
        sa.Column("expires_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("revoked_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            nullable=False,
            server_default=sa.func.now(),
        ),
        sa.ForeignKeyConstraint(
            ["tenant_id"], ["tenants.id"], name="fk_access_sessions_tenant"
        ),
        sa.ForeignKeyConstraint(
            ["tenant_id", "assignment_id"],
            ["assignments.tenant_id", "assignments.id"],
            name="fk_access_sessions_assignment_in_tenant",
        ),
        sa.ForeignKeyConstraint(
            ["tenant_id", "enrollment_id"],
            ["enrollments.tenant_id", "enrollments.id"],
            name="fk_access_sessions_enrollment_in_tenant",
        ),
        sa.ForeignKeyConstraint(
            ["tenant_id", "student_id"],
            ["students.tenant_id", "students.id"],
            name="fk_access_sessions_student_in_tenant",
        ),
        sa.UniqueConstraint("token_digest", name="uq_access_sessions_token_digest"),
        sa.CheckConstraint(
            "octet_length(token_digest) = 32",
            name="ck_access_sessions_token_length",
        ),
    )
    op.create_index(
        "ix_access_sessions_tenant_expires",
        "access_sessions",
        ["tenant_id", "expires_at"],
    )
    op.create_table(
        "attempts",
        sa.Column("id", sa.Uuid(), primary_key=True),
        sa.Column("tenant_id", sa.Uuid(), nullable=False),
        sa.Column("assignment_id", sa.Uuid(), nullable=False),
        sa.Column("enrollment_id", sa.Uuid(), nullable=False),
        sa.Column("student_id", sa.Uuid(), nullable=False),
        sa.Column("attempt_no", sa.Integer(), nullable=False),
        sa.Column("status", sa.String(16), nullable=False, server_default="active"),
        sa.Column("started_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("deadline_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("submitted_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("last_seen_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            nullable=False,
            server_default=sa.func.now(),
        ),
        sa.ForeignKeyConstraint(
            ["tenant_id"], ["tenants.id"], name="fk_attempts_tenant"
        ),
        sa.ForeignKeyConstraint(
            ["tenant_id", "assignment_id"],
            ["assignments.tenant_id", "assignments.id"],
            name="fk_attempts_assignment_in_tenant",
        ),
        sa.ForeignKeyConstraint(
            ["tenant_id", "enrollment_id"],
            ["enrollments.tenant_id", "enrollments.id"],
            name="fk_attempts_enrollment_in_tenant",
        ),
        sa.ForeignKeyConstraint(
            ["tenant_id", "student_id"],
            ["students.tenant_id", "students.id"],
            name="fk_attempts_student_in_tenant",
        ),
        sa.UniqueConstraint(
            "tenant_id",
            "assignment_id",
            "student_id",
            "attempt_no",
            name="uq_attempts_tenant_assignment_student_attempt",
        ),
        sa.UniqueConstraint("tenant_id", "id", name="uq_attempts_tenant_id"),
        sa.CheckConstraint("attempt_no >= 1", name="ck_attempts_attempt_no"),
        sa.CheckConstraint("deadline_at > started_at", name="ck_attempts_deadline"),
        sa.CheckConstraint(
            f"status IN ({_ATTEMPT_STATUSES})", name="ck_attempts_status"
        ),
    )
    op.create_index(
        "ix_attempts_tenant_assignment_status",
        "attempts",
        ["tenant_id", "assignment_id", "status"],
    )
    op.create_index(
        "ix_attempts_tenant_student", "attempts", ["tenant_id", "student_id"]
    )
    op.create_table(
        "attempt_items",
        sa.Column("id", sa.Uuid(), primary_key=True),
        sa.Column("tenant_id", sa.Uuid(), nullable=False),
        sa.Column("attempt_id", sa.Uuid(), nullable=False),
        sa.Column("question_version_id", sa.Uuid(), nullable=False),
        sa.Column("position", sa.Integer(), nullable=False),
        sa.Column("max_points", sa.Numeric(6, 2), nullable=False),
        sa.ForeignKeyConstraint(
            ["tenant_id"], ["tenants.id"], name="fk_attempt_items_tenant"
        ),
        sa.ForeignKeyConstraint(
            ["tenant_id", "attempt_id"],
            ["attempts.tenant_id", "attempts.id"],
            name="fk_attempt_items_attempt_in_tenant",
        ),
        sa.ForeignKeyConstraint(
            ["tenant_id", "question_version_id"],
            ["question_versions.tenant_id", "question_versions.id"],
            name="fk_attempt_items_question_version_in_tenant",
        ),
        sa.UniqueConstraint(
            "tenant_id",
            "attempt_id",
            "position",
            name="uq_attempt_items_tenant_attempt_position",
        ),
        sa.UniqueConstraint(
            "tenant_id",
            "attempt_id",
            "question_version_id",
            name="uq_attempt_items_tenant_attempt_question",
        ),
        sa.UniqueConstraint("tenant_id", "id", name="uq_attempt_items_tenant_id"),
        sa.CheckConstraint("position >= 0", name="ck_attempt_items_position"),
        sa.CheckConstraint("max_points > 0", name="ck_attempt_items_max_points"),
    )
    op.create_table(
        "answers",
        sa.Column("id", sa.Uuid(), primary_key=True),
        sa.Column("tenant_id", sa.Uuid(), nullable=False),
        sa.Column("attempt_item_id", sa.Uuid(), nullable=False),
        sa.Column("response", postgresql.JSONB(), nullable=False),
        sa.Column("revision", sa.Integer(), nullable=False),
        sa.Column("server_received_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
        sa.ForeignKeyConstraint(
            ["tenant_id"], ["tenants.id"], name="fk_answers_tenant"
        ),
        sa.ForeignKeyConstraint(
            ["tenant_id", "attempt_item_id"],
            ["attempt_items.tenant_id", "attempt_items.id"],
            name="fk_answers_attempt_item_in_tenant",
        ),
        sa.UniqueConstraint("attempt_item_id", name="uq_answers_attempt_item"),
        sa.CheckConstraint("revision >= 1", name="ck_answers_revision"),
        sa.CheckConstraint(
            "jsonb_typeof(response) IN ('object', 'array')",
            name="ck_answers_response_type",
        ),
    )
    op.create_table(
        "idempotency_records",
        sa.Column("id", sa.Uuid(), primary_key=True),
        sa.Column("tenant_id", sa.Uuid(), nullable=False),
        sa.Column("scope", sa.String(64), nullable=False),
        sa.Column("key", sa.String(128), nullable=False),
        sa.Column("request_hash", sa.CHAR(64), nullable=False),
        sa.Column("response", postgresql.JSONB(), nullable=False),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            nullable=False,
            server_default=sa.func.now(),
        ),
        sa.Column("expires_at", sa.DateTime(timezone=True), nullable=False),
        sa.ForeignKeyConstraint(
            ["tenant_id"], ["tenants.id"], name="fk_idempotency_records_tenant"
        ),
        sa.UniqueConstraint(
            "tenant_id", "scope", "key", name="uq_idempotency_records_tenant_scope_key"
        ),
        sa.CheckConstraint(
            "char_length(key) BETWEEN 8 AND 128",
            name="ck_idempotency_records_key_length",
        ),
        sa.CheckConstraint(
            "request_hash ~ '^[0-9a-f]{64}$'",
            name="ck_idempotency_records_request_hash",
        ),
        sa.CheckConstraint(
            "char_length(scope) BETWEEN 1 AND 64",
            name="ck_idempotency_records_scope_length",
        ),
    )
    op.create_index(
        "ix_idempotency_records_created_at", "idempotency_records", ["created_at"]
    )


def downgrade() -> None:
    op.drop_table("idempotency_records")
    op.drop_table("answers")
    op.drop_table("attempt_items")
    op.drop_table("attempts")
    op.drop_table("access_sessions")
    op.drop_table("enrollment_pins")
    op.drop_constraint("uq_assignments_tenant_id", "assignments", type_="unique")
    op.drop_constraint("uq_enrollments_tenant_id", "enrollments", type_="unique")
