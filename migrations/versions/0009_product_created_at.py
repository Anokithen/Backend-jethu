"""Track creation times for new products without inventing legacy dates."""
from alembic import op
import sqlalchemy as sa

revision = "0009_product_created_at"
down_revision = "0008_product_images"
branch_labels = None
depends_on = None


def upgrade():
    op.add_column("products", sa.Column("created_at", sa.DateTime(timezone=True), nullable=True))


def downgrade():
    op.drop_column("products", "created_at")
