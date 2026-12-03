"""Store ordered product photos while preserving existing cover images."""
from alembic import op
import sqlalchemy as sa

revision = "0008_product_images"
down_revision = "0007_product_type"
branch_labels = None
depends_on = None


def upgrade():
    op.add_column("products", sa.Column("images", sa.JSON(), nullable=True))


def downgrade():
    op.drop_column("products", "images")
