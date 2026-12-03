"""Uploaded documentation files of parts."""
from alembic import op
import sqlalchemy as sa

revision = "0011_part_documents"
down_revision = "0010_part_associations"
branch_labels = None
depends_on = None


def upgrade():
    op.create_table(
        "part_documents",
        sa.Column("id", sa.Integer(), nullable=False),
        sa.Column("dmtuid", sa.String(length=20), nullable=False),
        sa.Column("doc_type", sa.String(length=100), nullable=False),
        sa.Column("filename", sa.String(length=300), nullable=False),
        sa.Column("stored_name", sa.String(length=100), nullable=False),
        sa.Column("size", sa.BigInteger(), nullable=False),
        sa.Column("created_at", sa.DateTime(), nullable=False),
        sa.ForeignKeyConstraint(["dmtuid"], ["parts.dmtuid"], ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index(op.f("ix_part_documents_dmtuid"), "part_documents", ["dmtuid"], unique=False)


def downgrade():
    raise RuntimeError("Restore a verified backup to downgrade")
