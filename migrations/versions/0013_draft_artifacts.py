"""Files of a draft version can be removed or get another role; published files stay immutable."""
from alembic import op

revision = "0013_draft_artifacts"
down_revision = "0012_serial_labels"
branch_labels = None
depends_on = None

LOCKED = ("OLD.release_id IS NULL OR "
          "(SELECT status FROM design_releases WHERE id = OLD.release_id) IS NOT 'draft'")


def upgrade():
    op.execute("DROP TRIGGER design_artifacts_update_immutable")
    op.execute("DROP TRIGGER design_artifacts_delete_immutable")
    # Only the role of a draft version's file may change.
    op.execute(f"""CREATE TRIGGER design_artifacts_update_immutable BEFORE UPDATE ON design_artifacts
        WHEN {LOCKED} OR NEW.id IS NOT OLD.id OR NEW.release_id IS NOT OLD.release_id
        OR NEW.event_id IS NOT OLD.event_id OR NEW.filename IS NOT OLD.filename OR NEW.sha256 IS NOT OLD.sha256
        OR NEW.size IS NOT OLD.size OR NEW.media_type IS NOT OLD.media_type OR NEW.provenance IS NOT OLD.provenance
        OR NEW.archive_manifest IS NOT OLD.archive_manifest OR NEW.created_at IS NOT OLD.created_at
        BEGIN SELECT RAISE(ABORT, 'Archive and history records are immutable'); END""")
    op.execute(f"""CREATE TRIGGER design_artifacts_delete_immutable BEFORE DELETE ON design_artifacts
        WHEN {LOCKED}
        BEGIN SELECT RAISE(ABORT, 'Archive and history records are immutable'); END""")


def downgrade():
    raise RuntimeError("Restore a verified backup to downgrade")
