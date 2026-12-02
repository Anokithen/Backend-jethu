"""Allow account access without email verification."""
from alembic import op
import sqlalchemy as sa

revision = "0005_remove_email_verification"
down_revision = "0004_account_security_activity"
branch_labels = None
depends_on = None


def upgrade():
    # Existing accounts that were waiting for verification can now sign in.
    op.execute(
        sa.text(
            "UPDATE users "
            "SET is_verified = 1, verified_at = COALESCE(verified_at, CURRENT_TIMESTAMP) "
            "WHERE is_verified = 0"
        )
    )


def downgrade():
    # Verification is no longer a meaningful state; do not revoke account access.
    pass
