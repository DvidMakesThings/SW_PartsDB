"""Printed serial number label batches."""
from alembic import op
import sqlalchemy as sa

revision = "0012_serial_labels"
down_revision = "0011_part_documents"
branch_labels = None
depends_on = None


def upgrade():
    op.create_table(
        "serial_label_batches",
        sa.Column("id", sa.Integer(), nullable=False),
        sa.Column("release_id", sa.Integer(), nullable=False),
        sa.Column("design_code", sa.String(length=4), nullable=False),
        sa.Column("digits", sa.Integer(), nullable=False),
        sa.Column("first_number", sa.Integer(), nullable=False),
        sa.Column("count", sa.Integer(), nullable=False),
        sa.Column("created_at", sa.DateTime(), nullable=False),
        sa.CheckConstraint("digits IN (6, 8)", name="ck_serial_digits"),
        sa.CheckConstraint("first_number >= 1 AND count >= 1", name="ck_serial_range"),
        sa.ForeignKeyConstraint(["release_id"], ["design_releases.id"], ondelete="RESTRICT"),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index(op.f("ix_serial_label_batches_release_id"), "serial_label_batches", ["release_id"], unique=False)
    op.create_index(op.f("ix_serial_label_batches_design_code"), "serial_label_batches", ["design_code"], unique=False)


def downgrade():
    raise RuntimeError("Restore a verified backup to downgrade")
