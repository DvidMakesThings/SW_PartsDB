"""Associated products: links between parts and to external distributor pages."""
from alembic import op
import sqlalchemy as sa

revision = "0010_part_associations"
down_revision = "0009_part_deletion"
branch_labels = None
depends_on = None


def upgrade():
    op.create_table(
        "part_associations",
        sa.Column("id", sa.Integer(), nullable=False),
        sa.Column("dmtuid", sa.String(length=20), nullable=False),
        sa.Column("associated_dmtuid", sa.String(length=20), nullable=True),
        sa.Column("url", sa.Text(), nullable=False, server_default=""),
        sa.Column("note", sa.String(length=200), nullable=False, server_default=""),
        sa.Column("created_at", sa.DateTime(), nullable=False),
        sa.CheckConstraint("(associated_dmtuid IS NULL) <> (url = '')", name="ck_association_target"),
        sa.CheckConstraint("associated_dmtuid IS NULL OR associated_dmtuid <> dmtuid",
                           name="ck_association_not_self"),
        sa.ForeignKeyConstraint(["dmtuid"], ["parts.dmtuid"], ondelete="CASCADE"),
        sa.ForeignKeyConstraint(["associated_dmtuid"], ["parts.dmtuid"], ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index(op.f("ix_part_associations_dmtuid"), "part_associations", ["dmtuid"], unique=False)
    op.create_index(op.f("ix_part_associations_associated_dmtuid"), "part_associations",
                    ["associated_dmtuid"], unique=False)


def downgrade():
    raise RuntimeError("Restore a verified backup to downgrade")
