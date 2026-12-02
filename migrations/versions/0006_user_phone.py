"""Store a mobile phone number for customer accounts."""
from alembic import op
import sqlalchemy as sa

revision = "0006_user_phone"
down_revision = "0005_remove_email_verification"
branch_labels = None
depends_on = None


def upgrade():
    op.add_column("users", sa.Column("phone", sa.String(length=20), nullable=True))


def downgrade():
    op.drop_column("users", "phone")
