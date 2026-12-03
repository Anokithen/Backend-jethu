"""Add optional women's clothing types without guessing existing classifications."""
from alembic import op
import sqlalchemy as sa

revision = "0007_product_type"
down_revision = "0006_user_phone"
branch_labels = None
depends_on = None


def upgrade():
    op.add_column("products", sa.Column("product_type", sa.String(length=40), nullable=True))
    op.create_index("ix_products_category_type", "products", ["category", "product_type"])


def downgrade():
    op.drop_index("ix_products_category_type", table_name="products")
    op.drop_column("products", "product_type")
