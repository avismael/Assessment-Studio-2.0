"""Add assessments, immutable published exam versions and group assignments."""

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision = "0009_assessments"
down_revision = "0008_questions"
branch_labels = None
depends_on = None

_IMMUTABLE_VERSION = """
CREATE FUNCTION reject_published_exam_version_change() RETURNS trigger
LANGUAGE plpgsql AS $$
BEGIN
    IF OLD.status = 'published' THEN
        RAISE EXCEPTION 'published exam version is immutable'
            USING ERRCODE = 'check_violation';
    END IF;
    IF TG_OP = 'DELETE' THEN
        RETURN OLD;
    END IF;
    RETURN NEW;
END;
$$
"""

_IMMUTABLE_ITEM = """
CREATE FUNCTION reject_published_version_item_change() RETURNS trigger
LANGUAGE plpgsql AS $$
DECLARE
    parent_status varchar(16);
BEGIN
    IF TG_OP IN ('UPDATE', 'DELETE') THEN
        SELECT status INTO parent_status
        FROM exam_versions
        WHERE tenant_id = OLD.tenant_id AND id = OLD.exam_version_id;
        IF parent_status = 'published' THEN
            RAISE EXCEPTION 'published version items are immutable'
                USING ERRCODE = 'check_violation';
        END IF;
    END IF;
    IF TG_OP IN ('INSERT', 'UPDATE') THEN
        SELECT status INTO parent_status
        FROM exam_versions
        WHERE tenant_id = NEW.tenant_id AND id = NEW.exam_version_id;
        IF parent_status = 'published' THEN
            RAISE EXCEPTION 'published version items are immutable'
                USING ERRCODE = 'check_violation';
        END IF;
    END IF;
    IF TG_OP = 'DELETE' THEN
        RETURN OLD;
    END IF;
    RETURN NEW;
END;
$$
"""


def upgrade() -> None:
    op.create_table(
        "assessments",
        sa.Column("id", sa.Uuid(), primary_key=True),
        sa.Column("tenant_id", sa.Uuid(), nullable=False),
        sa.Column("subject_id", sa.Uuid(), nullable=False),
        sa.Column("owner_user_id", sa.Uuid(), nullable=False),
        sa.Column("name", sa.String(200), nullable=False),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            nullable=False,
            server_default=sa.func.now(),
        ),
        sa.ForeignKeyConstraint(
            ["tenant_id"], ["tenants.id"], name="fk_assessments_tenant"
        ),
        sa.ForeignKeyConstraint(
            ["owner_user_id"], ["users.id"], name="fk_assessments_owner"
        ),
        sa.ForeignKeyConstraint(
            ["tenant_id", "subject_id"],
            ["subjects.tenant_id", "subjects.id"],
            name="fk_assessments_subject_in_tenant",
        ),
        sa.UniqueConstraint("tenant_id", "id", name="uq_assessments_tenant_id"),
    )
    op.create_index(
        "ix_assessments_tenant_owner", "assessments", ["tenant_id", "owner_user_id"]
    )
    op.create_table(
        "exam_versions",
        sa.Column("id", sa.Uuid(), primary_key=True),
        sa.Column("tenant_id", sa.Uuid(), nullable=False),
        sa.Column("assessment_id", sa.Uuid(), nullable=False),
        sa.Column("version", sa.Integer(), nullable=False),
        sa.Column("status", sa.String(16), nullable=False),
        sa.Column("blueprint", postgresql.JSONB(), nullable=False),
        sa.Column("feedback_policy", postgresql.JSONB(), nullable=False),
        sa.Column("published_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            nullable=False,
            server_default=sa.func.now(),
        ),
        sa.ForeignKeyConstraint(
            ["tenant_id"], ["tenants.id"], name="fk_exam_versions_tenant"
        ),
        sa.ForeignKeyConstraint(
            ["tenant_id", "assessment_id"],
            ["assessments.tenant_id", "assessments.id"],
            name="fk_exam_versions_assessment_in_tenant",
        ),
        sa.UniqueConstraint(
            "tenant_id",
            "assessment_id",
            "version",
            name="uq_exam_versions_tenant_assessment_version",
        ),
        sa.UniqueConstraint("tenant_id", "id", name="uq_exam_versions_tenant_id"),
        sa.CheckConstraint("version >= 1", name="ck_exam_versions_version"),
        sa.CheckConstraint(
            "status IN ('draft', 'published')", name="ck_exam_versions_status"
        ),
        sa.CheckConstraint(
            "jsonb_typeof(blueprint) = 'object'", name="ck_exam_versions_blueprint"
        ),
        sa.CheckConstraint(
            "jsonb_typeof(feedback_policy) = 'object'",
            name="ck_exam_versions_feedback_policy",
        ),
        sa.CheckConstraint(
            "(status = 'published') = (published_at IS NOT NULL)",
            name="ck_exam_versions_published_at",
        ),
    )
    op.create_table(
        "version_items",
        sa.Column("id", sa.Uuid(), primary_key=True),
        sa.Column("tenant_id", sa.Uuid(), nullable=False),
        sa.Column("exam_version_id", sa.Uuid(), nullable=False),
        sa.Column("question_version_id", sa.Uuid(), nullable=False),
        sa.Column("position", sa.Integer(), nullable=False),
        sa.Column("max_points", sa.Numeric(6, 2), nullable=False),
        sa.ForeignKeyConstraint(
            ["tenant_id"], ["tenants.id"], name="fk_version_items_tenant"
        ),
        sa.ForeignKeyConstraint(
            ["tenant_id", "exam_version_id"],
            ["exam_versions.tenant_id", "exam_versions.id"],
            name="fk_version_items_exam_version_in_tenant",
        ),
        sa.ForeignKeyConstraint(
            ["tenant_id", "question_version_id"],
            ["question_versions.tenant_id", "question_versions.id"],
            name="fk_version_items_question_version_in_tenant",
        ),
        sa.UniqueConstraint(
            "tenant_id",
            "exam_version_id",
            "position",
            name="uq_version_items_tenant_exam_version_position",
        ),
        sa.UniqueConstraint(
            "tenant_id",
            "exam_version_id",
            "question_version_id",
            name="uq_version_items_tenant_exam_version_question",
        ),
        sa.CheckConstraint("position >= 0", name="ck_version_items_position"),
        sa.CheckConstraint(
            "max_points > 0 AND max_points <= 100", name="ck_version_items_max_points"
        ),
    )
    op.create_index(
        "ix_version_items_tenant_question_version",
        "version_items",
        ["tenant_id", "question_version_id"],
    )
    op.create_table(
        "assignments",
        sa.Column("id", sa.Uuid(), primary_key=True),
        sa.Column("tenant_id", sa.Uuid(), nullable=False),
        sa.Column("group_id", sa.Uuid(), nullable=False),
        sa.Column("exam_version_id", sa.Uuid(), nullable=False),
        sa.Column("code", sa.String(12), nullable=False),
        sa.Column("starts_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("ends_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("duration_seconds", sa.Integer(), nullable=False),
        sa.Column("max_attempts", sa.SmallInteger(), nullable=False),
        sa.Column("policy", postgresql.JSONB(), nullable=False),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            nullable=False,
            server_default=sa.func.now(),
        ),
        sa.ForeignKeyConstraint(
            ["tenant_id"], ["tenants.id"], name="fk_assignments_tenant"
        ),
        sa.ForeignKeyConstraint(
            ["tenant_id", "group_id"],
            ["groups.tenant_id", "groups.id"],
            name="fk_assignments_group_in_tenant",
        ),
        sa.ForeignKeyConstraint(
            ["tenant_id", "exam_version_id"],
            ["exam_versions.tenant_id", "exam_versions.id"],
            name="fk_assignments_exam_version_in_tenant",
        ),
        sa.UniqueConstraint("tenant_id", "code", name="uq_assignments_tenant_code"),
        sa.CheckConstraint("starts_at < ends_at", name="ck_assignments_window"),
        sa.CheckConstraint(
            "duration_seconds BETWEEN 60 AND 86400", name="ck_assignments_duration"
        ),
        sa.CheckConstraint(
            "max_attempts BETWEEN 1 AND 10", name="ck_assignments_max_attempts"
        ),
        sa.CheckConstraint("code ~ '^[A-Z0-9]{6,12}$'", name="ck_assignments_code"),
        sa.CheckConstraint(
            "jsonb_typeof(policy) = 'object'", name="ck_assignments_policy"
        ),
    )
    op.create_index(
        "ix_assignments_tenant_group", "assignments", ["tenant_id", "group_id"]
    )
    op.create_index(
        "ix_assignments_tenant_exam_version",
        "assignments",
        ["tenant_id", "exam_version_id"],
    )
    op.create_index(
        "ix_assignments_tenant_window",
        "assignments",
        ["tenant_id", "starts_at", "ends_at"],
    )
    op.execute(_IMMUTABLE_VERSION)
    op.execute(_IMMUTABLE_ITEM)
    op.execute(
        "CREATE TRIGGER exam_versions_reject_published_change "
        "BEFORE UPDATE OR DELETE ON exam_versions "
        "FOR EACH ROW EXECUTE FUNCTION reject_published_exam_version_change()"
    )
    op.execute(
        "CREATE TRIGGER version_items_reject_published_change "
        "BEFORE INSERT OR UPDATE OR DELETE ON version_items "
        "FOR EACH ROW EXECUTE FUNCTION reject_published_version_item_change()"
    )


def downgrade() -> None:
    op.execute("DROP TRIGGER version_items_reject_published_change ON version_items")
    op.execute("DROP TRIGGER exam_versions_reject_published_change ON exam_versions")
    op.execute("DROP FUNCTION reject_published_version_item_change()")
    op.execute("DROP FUNCTION reject_published_exam_version_change()")
    op.drop_table("assignments")
    op.drop_table("version_items")
    op.drop_table("exam_versions")
    op.drop_table("assessments")
