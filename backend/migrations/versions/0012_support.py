"""Add live support events, incidents, messages, commands and sequences."""

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision = "0012_support"
down_revision = "0011_grading"
branch_labels = None
depends_on = None

_SEVERITIES = "'info', 'notice', 'alert'"
_INCIDENT_STATES = "'open', 'resolved'"


def upgrade() -> None:
    op.add_column(
        "attempts", sa.Column("paused_at", sa.DateTime(timezone=True), nullable=True)
    )
    op.add_column(
        "attempts",
        sa.Column("paused_seconds", sa.Integer(), nullable=False, server_default="0"),
    )
    op.add_column(
        "attempts",
        sa.Column("extra_attempts", sa.Integer(), nullable=False, server_default="0"),
    )
    op.add_column(
        "attempts",
        sa.Column("last_sequence", sa.BigInteger(), nullable=False, server_default="0"),
    )
    op.create_check_constraint(
        "ck_attempts_paused_seconds", "attempts", "paused_seconds >= 0"
    )
    op.create_check_constraint(
        "ck_attempts_extra_attempts", "attempts", "extra_attempts >= 0"
    )
    op.create_check_constraint(
        "ck_attempts_last_sequence", "attempts", "last_sequence >= 0"
    )

    op.create_table(
        "attempt_events",
        sa.Column("id", sa.Uuid(), primary_key=True),
        sa.Column("tenant_id", sa.Uuid(), nullable=False),
        sa.Column("attempt_id", sa.Uuid(), nullable=False),
        sa.Column("event_uuid", sa.Uuid(), nullable=False),
        sa.Column("type", sa.String(32), nullable=False),
        sa.Column("occurred_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column(
            "received_at",
            sa.DateTime(timezone=True),
            nullable=False,
            server_default=sa.func.now(),
        ),
        sa.Column(
            "payload",
            postgresql.JSONB(),
            nullable=False,
            server_default=sa.text("'{}'::jsonb"),
        ),
        sa.ForeignKeyConstraint(
            ["tenant_id"], ["tenants.id"], name="fk_attempt_events_tenant"
        ),
        sa.ForeignKeyConstraint(
            ["tenant_id", "attempt_id"],
            ["attempts.tenant_id", "attempts.id"],
            name="fk_attempt_events_attempt_in_tenant",
        ),
        sa.UniqueConstraint(
            "tenant_id",
            "attempt_id",
            "event_uuid",
            name="uq_attempt_events_tenant_attempt_event",
        ),
        sa.CheckConstraint(
            "char_length(btrim(type)) BETWEEN 1 AND 32",
            name="ck_attempt_events_type",
        ),
        sa.CheckConstraint(
            "jsonb_typeof(payload) = 'object'", name="ck_attempt_events_payload"
        ),
    )
    op.create_index(
        "ix_attempt_events_tenant_attempt_received",
        "attempt_events",
        ["tenant_id", "attempt_id", "received_at"],
    )

    op.create_table(
        "incidents",
        sa.Column("id", sa.Uuid(), primary_key=True),
        sa.Column("tenant_id", sa.Uuid(), nullable=False),
        sa.Column("attempt_id", sa.Uuid(), nullable=False),
        sa.Column("kind", sa.String(32), nullable=False),
        sa.Column("severity", sa.String(16), nullable=False),
        sa.Column("first_occurred_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("last_occurred_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("occurrences", sa.Integer(), nullable=False, server_default="1"),
        sa.Column("state", sa.String(16), nullable=False, server_default="open"),
        sa.Column("resolved_by", sa.Uuid(), nullable=True),
        sa.Column("resolved_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("resolution_note", sa.String(500), nullable=True),
        sa.ForeignKeyConstraint(
            ["tenant_id"], ["tenants.id"], name="fk_incidents_tenant"
        ),
        sa.ForeignKeyConstraint(
            ["tenant_id", "attempt_id"],
            ["attempts.tenant_id", "attempts.id"],
            name="fk_incidents_attempt_in_tenant",
        ),
        sa.ForeignKeyConstraint(
            ["resolved_by"], ["users.id"], name="fk_incidents_resolved_by"
        ),
        sa.CheckConstraint(
            "char_length(btrim(kind)) BETWEEN 1 AND 32", name="ck_incidents_kind"
        ),
        sa.CheckConstraint(
            f"severity IN ({_SEVERITIES})", name="ck_incidents_severity"
        ),
        sa.CheckConstraint(f"state IN ({_INCIDENT_STATES})", name="ck_incidents_state"),
        sa.CheckConstraint("occurrences >= 1", name="ck_incidents_occurrences"),
        sa.CheckConstraint(
            "first_occurred_at <= last_occurred_at", name="ck_incidents_window"
        ),
        sa.CheckConstraint(
            "resolution_note IS NULL "
            "OR char_length(btrim(resolution_note)) BETWEEN 1 AND 500",
            name="ck_incidents_resolution_note",
        ),
        sa.CheckConstraint(
            "(state = 'resolved') = (resolved_at IS NOT NULL)",
            name="ck_incidents_resolved_at",
        ),
        sa.CheckConstraint(
            "(state = 'resolved') = (resolved_by IS NOT NULL)",
            name="ck_incidents_resolved_by",
        ),
        sa.CheckConstraint(
            "(state = 'resolved') = (resolution_note IS NOT NULL)",
            name="ck_incidents_resolution_note_state",
        ),
    )
    op.create_index(
        "uq_incidents_open",
        "incidents",
        ["tenant_id", "attempt_id", "kind"],
        unique=True,
        postgresql_where=sa.text("state = 'open'"),
    )
    op.create_index(
        "ix_incidents_tenant_attempt_state",
        "incidents",
        ["tenant_id", "attempt_id", "state"],
    )

    op.create_table(
        "attempt_messages",
        sa.Column("id", sa.Uuid(), primary_key=True),
        sa.Column("tenant_id", sa.Uuid(), nullable=False),
        sa.Column("attempt_id", sa.Uuid(), nullable=False),
        sa.Column("author_user_id", sa.Uuid(), nullable=False),
        sa.Column("body", sa.String(500), nullable=False),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            nullable=False,
            server_default=sa.func.now(),
        ),
        sa.Column("acknowledged_at", sa.DateTime(timezone=True), nullable=True),
        sa.ForeignKeyConstraint(
            ["tenant_id"], ["tenants.id"], name="fk_attempt_messages_tenant"
        ),
        sa.ForeignKeyConstraint(
            ["tenant_id", "attempt_id"],
            ["attempts.tenant_id", "attempts.id"],
            name="fk_attempt_messages_attempt_in_tenant",
        ),
        sa.ForeignKeyConstraint(
            ["author_user_id"], ["users.id"], name="fk_attempt_messages_author"
        ),
        sa.CheckConstraint(
            "char_length(btrim(body)) BETWEEN 1 AND 500",
            name="ck_attempt_messages_body",
        ),
    )
    op.create_index(
        "ix_attempt_messages_tenant_attempt_created",
        "attempt_messages",
        ["tenant_id", "attempt_id", "created_at"],
    )

    op.create_table(
        "attempt_commands",
        sa.Column("id", sa.Uuid(), primary_key=True),
        sa.Column("tenant_id", sa.Uuid(), nullable=False),
        sa.Column("attempt_id", sa.Uuid(), nullable=False),
        sa.Column("kind", sa.String(32), nullable=False),
        sa.Column("motive", sa.String(500), nullable=False),
        sa.Column(
            "payload",
            postgresql.JSONB(),
            nullable=False,
            server_default=sa.text("'{}'::jsonb"),
        ),
        sa.Column("actor_user_id", sa.Uuid(), nullable=False),
        sa.Column("status", sa.String(16), nullable=False, server_default="applied"),
        sa.Column(
            "result",
            postgresql.JSONB(),
            nullable=False,
            server_default=sa.text("'{}'::jsonb"),
        ),
        sa.Column("idempotency_key", sa.String(128), nullable=False),
        sa.Column("request_hash", sa.CHAR(64), nullable=False),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            nullable=False,
            server_default=sa.func.now(),
        ),
        sa.ForeignKeyConstraint(
            ["tenant_id"], ["tenants.id"], name="fk_attempt_commands_tenant"
        ),
        sa.ForeignKeyConstraint(
            ["tenant_id", "attempt_id"],
            ["attempts.tenant_id", "attempts.id"],
            name="fk_attempt_commands_attempt_in_tenant",
        ),
        sa.ForeignKeyConstraint(
            ["actor_user_id"], ["users.id"], name="fk_attempt_commands_actor"
        ),
        sa.UniqueConstraint(
            "tenant_id",
            "idempotency_key",
            name="uq_attempt_commands_tenant_key",
        ),
        sa.CheckConstraint(
            "char_length(btrim(kind)) BETWEEN 1 AND 32", name="ck_attempt_commands_kind"
        ),
        sa.CheckConstraint(
            "char_length(btrim(motive)) BETWEEN 1 AND 500",
            name="ck_attempt_commands_motive",
        ),
        sa.CheckConstraint(
            "jsonb_typeof(payload) = 'object'", name="ck_attempt_commands_payload"
        ),
        sa.CheckConstraint(
            "jsonb_typeof(result) = 'object'", name="ck_attempt_commands_result"
        ),
        sa.CheckConstraint("status IN ('applied')", name="ck_attempt_commands_status"),
        sa.CheckConstraint(
            "char_length(idempotency_key) BETWEEN 8 AND 128",
            name="ck_attempt_commands_key_length",
        ),
        sa.CheckConstraint(
            "request_hash ~ '^[0-9a-f]{64}$'",
            name="ck_attempt_commands_request_hash",
        ),
    )
    op.create_index(
        "ix_attempt_commands_tenant_attempt_created",
        "attempt_commands",
        ["tenant_id", "attempt_id", "created_at"],
    )

    op.create_table(
        "assignment_sequences",
        sa.Column("tenant_id", sa.Uuid(), nullable=False),
        sa.Column("assignment_id", sa.Uuid(), nullable=False),
        sa.Column("last_sequence", sa.BigInteger(), nullable=False, server_default="0"),
        sa.PrimaryKeyConstraint(
            "tenant_id", "assignment_id", name="pk_assignment_sequences"
        ),
        sa.ForeignKeyConstraint(
            ["tenant_id"], ["tenants.id"], name="fk_assignment_sequences_tenant"
        ),
        sa.ForeignKeyConstraint(
            ["tenant_id", "assignment_id"],
            ["assignments.tenant_id", "assignments.id"],
            name="fk_assignment_sequences_assignment_in_tenant",
        ),
        sa.CheckConstraint(
            "last_sequence >= 0", name="ck_assignment_sequences_last_sequence"
        ),
    )


def downgrade() -> None:
    op.drop_table("assignment_sequences")
    op.drop_table("attempt_commands")
    op.drop_table("attempt_messages")
    op.drop_table("incidents")
    op.drop_table("attempt_events")
    op.drop_constraint("ck_attempts_last_sequence", "attempts", type_="check")
    op.drop_constraint("ck_attempts_extra_attempts", "attempts", type_="check")
    op.drop_constraint("ck_attempts_paused_seconds", "attempts", type_="check")
    op.drop_column("attempts", "last_sequence")
    op.drop_column("attempts", "extra_attempts")
    op.drop_column("attempts", "paused_seconds")
    op.drop_column("attempts", "paused_at")
