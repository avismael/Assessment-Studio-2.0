"""Add print variants, paper sheets and idempotent paper entries."""

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision = "0014_hybrid"
down_revision = "0013_ai_library"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "print_variants",
        sa.Column("id", sa.Uuid(), primary_key=True),
        sa.Column("tenant_id", sa.Uuid(), nullable=False),
        sa.Column("exam_version_id", sa.Uuid(), nullable=False),
        sa.Column("label", sa.String(8), nullable=False),
        sa.Column("seed", sa.BigInteger(), nullable=False),
        sa.Column("created_by", sa.Uuid(), nullable=False),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            nullable=False,
            server_default=sa.func.now(),
        ),
        sa.ForeignKeyConstraint(
            ["tenant_id"], ["tenants.id"], name="fk_print_variants_tenant"
        ),
        sa.ForeignKeyConstraint(
            ["tenant_id", "exam_version_id"],
            ["exam_versions.tenant_id", "exam_versions.id"],
            name="fk_print_variants_exam_version_in_tenant",
        ),
        sa.ForeignKeyConstraint(
            ["created_by"], ["users.id"], name="fk_print_variants_created_by"
        ),
        sa.UniqueConstraint("tenant_id", "id", name="uq_print_variants_tenant_id"),
        sa.UniqueConstraint(
            "tenant_id",
            "exam_version_id",
            "label",
            name="uq_print_variants_tenant_exam_version_label",
        ),
        sa.CheckConstraint("label ~ '^[A-Z]{1,8}$'", name="ck_print_variants_label"),
        sa.CheckConstraint("seed >= 0", name="ck_print_variants_seed"),
    )
    op.create_index(
        "ix_print_variants_tenant_exam_version",
        "print_variants",
        ["tenant_id", "exam_version_id"],
    )
    op.create_table(
        "print_variant_items",
        sa.Column("id", sa.Uuid(), primary_key=True),
        sa.Column("tenant_id", sa.Uuid(), nullable=False),
        sa.Column("variant_id", sa.Uuid(), nullable=False),
        sa.Column("position", sa.Integer(), nullable=False),
        sa.Column("question_version_id", sa.Uuid(), nullable=False),
        sa.Column("max_points", sa.Numeric(6, 2), nullable=False),
        sa.Column("option_order", postgresql.JSONB(), nullable=True),
        sa.ForeignKeyConstraint(
            ["tenant_id"], ["tenants.id"], name="fk_print_variant_items_tenant"
        ),
        sa.ForeignKeyConstraint(
            ["tenant_id", "variant_id"],
            ["print_variants.tenant_id", "print_variants.id"],
            name="fk_print_variant_items_variant_in_tenant",
        ),
        sa.ForeignKeyConstraint(
            ["tenant_id", "question_version_id"],
            ["question_versions.tenant_id", "question_versions.id"],
            name="fk_print_variant_items_question_version_in_tenant",
        ),
        sa.UniqueConstraint(
            "tenant_id",
            "variant_id",
            "position",
            name="uq_print_variant_items_tenant_variant_position",
        ),
        sa.UniqueConstraint(
            "tenant_id",
            "variant_id",
            "question_version_id",
            name="uq_print_variant_items_tenant_variant_question",
        ),
        sa.CheckConstraint("position >= 0", name="ck_print_variant_items_position"),
        sa.CheckConstraint(
            "max_points > 0 AND max_points <= 100",
            name="ck_print_variant_items_max_points",
        ),
        sa.CheckConstraint(
            "option_order IS NULL OR jsonb_typeof(option_order) = 'array'",
            name="ck_print_variant_items_option_order",
        ),
    )
    op.create_index(
        "ix_print_variant_items_tenant_variant",
        "print_variant_items",
        ["tenant_id", "variant_id"],
    )
    op.create_table(
        "paper_sheets",
        sa.Column("id", sa.Uuid(), primary_key=True),
        sa.Column("tenant_id", sa.Uuid(), nullable=False),
        sa.Column("assignment_id", sa.Uuid(), nullable=False),
        sa.Column("variant_id", sa.Uuid(), nullable=False),
        sa.Column("code", sa.String(12), nullable=False),
        sa.Column("student_id", sa.Uuid(), nullable=True),
        sa.Column("created_by", sa.Uuid(), nullable=False),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            nullable=False,
            server_default=sa.func.now(),
        ),
        sa.ForeignKeyConstraint(
            ["tenant_id"], ["tenants.id"], name="fk_paper_sheets_tenant"
        ),
        sa.ForeignKeyConstraint(
            ["tenant_id", "assignment_id"],
            ["assignments.tenant_id", "assignments.id"],
            name="fk_paper_sheets_assignment_in_tenant",
        ),
        sa.ForeignKeyConstraint(
            ["tenant_id", "variant_id"],
            ["print_variants.tenant_id", "print_variants.id"],
            name="fk_paper_sheets_variant_in_tenant",
        ),
        sa.ForeignKeyConstraint(
            ["tenant_id", "student_id"],
            ["students.tenant_id", "students.id"],
            name="fk_paper_sheets_student_in_tenant",
        ),
        sa.ForeignKeyConstraint(
            ["created_by"], ["users.id"], name="fk_paper_sheets_created_by"
        ),
        sa.UniqueConstraint("tenant_id", "id", name="uq_paper_sheets_tenant_id"),
        sa.UniqueConstraint("tenant_id", "code", name="uq_paper_sheets_tenant_code"),
        sa.CheckConstraint(
            "code ~ '^[A-HJ-NP-Z2-9]{10}$'", name="ck_paper_sheets_code"
        ),
    )
    op.create_index(
        "ix_paper_sheets_tenant_assignment",
        "paper_sheets",
        ["tenant_id", "assignment_id"],
    )
    op.create_index(
        "ix_paper_sheets_tenant_variant",
        "paper_sheets",
        ["tenant_id", "variant_id"],
    )
    op.create_index(
        "uq_paper_sheets_tenant_assignment_variant_student",
        "paper_sheets",
        ["tenant_id", "assignment_id", "variant_id", "student_id"],
        unique=True,
        postgresql_where=sa.text("student_id IS NOT NULL"),
    )
    op.create_table(
        "paper_entries",
        sa.Column("id", sa.Uuid(), primary_key=True),
        sa.Column("tenant_id", sa.Uuid(), nullable=False),
        sa.Column("sheet_id", sa.Uuid(), nullable=False),
        sa.Column("attempt_id", sa.Uuid(), nullable=False),
        sa.Column("entered_by", sa.Uuid(), nullable=False),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            nullable=False,
            server_default=sa.func.now(),
        ),
        sa.Column("idempotency_key", sa.String(128), nullable=False),
        sa.Column("request_hash", sa.CHAR(64), nullable=False),
        sa.Column("result", postgresql.JSONB(), nullable=False),
        sa.ForeignKeyConstraint(
            ["tenant_id"], ["tenants.id"], name="fk_paper_entries_tenant"
        ),
        sa.ForeignKeyConstraint(
            ["tenant_id", "sheet_id"],
            ["paper_sheets.tenant_id", "paper_sheets.id"],
            name="fk_paper_entries_sheet_in_tenant",
        ),
        sa.ForeignKeyConstraint(
            ["tenant_id", "attempt_id"],
            ["attempts.tenant_id", "attempts.id"],
            name="fk_paper_entries_attempt_in_tenant",
        ),
        sa.ForeignKeyConstraint(
            ["entered_by"], ["users.id"], name="fk_paper_entries_entered_by"
        ),
        sa.UniqueConstraint(
            "tenant_id",
            "sheet_id",
            "idempotency_key",
            name="uq_paper_entries_tenant_idempotency_key",
        ),
        sa.CheckConstraint(
            "char_length(idempotency_key) BETWEEN 8 AND 128",
            name="ck_paper_entries_key_length",
        ),
        sa.CheckConstraint(
            "request_hash ~ '^[0-9a-f]{64}$'", name="ck_paper_entries_request_hash"
        ),
        sa.CheckConstraint(
            "jsonb_typeof(result) = 'object'", name="ck_paper_entries_result"
        ),
    )
    op.create_index(
        "ix_paper_entries_tenant_sheet", "paper_entries", ["tenant_id", "sheet_id"]
    )
    op.create_index(
        "ix_paper_entries_tenant_attempt",
        "paper_entries",
        ["tenant_id", "attempt_id"],
    )


def downgrade() -> None:
    op.drop_index("ix_paper_entries_tenant_attempt", table_name="paper_entries")
    op.drop_index("ix_paper_entries_tenant_sheet", table_name="paper_entries")
    op.drop_table("paper_entries")
    op.drop_index(
        "uq_paper_sheets_tenant_assignment_variant_student",
        table_name="paper_sheets",
    )
    op.drop_index("ix_paper_sheets_tenant_variant", table_name="paper_sheets")
    op.drop_index("ix_paper_sheets_tenant_assignment", table_name="paper_sheets")
    op.drop_table("paper_sheets")
    op.drop_index(
        "ix_print_variant_items_tenant_variant", table_name="print_variant_items"
    )
    op.drop_table("print_variant_items")
    op.drop_index("ix_print_variants_tenant_exam_version", table_name="print_variants")
    op.drop_table("print_variants")
