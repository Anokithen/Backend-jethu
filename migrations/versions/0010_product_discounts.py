"""Add catalogue discounts with a zero default for existing products."""
from alembic import op
import sqlalchemy as sa

revision = "0010_product_discounts"
down_revision = "0009_product_created_at"
branch_labels = None
depends_on = None


def upgrade():
    with op.batch_alter_table("products") as batch:
        batch.add_column(sa.Column("discount_percent", sa.Integer(), nullable=False, server_default="0"))
        batch.create_check_constraint("ck_products_discount_percent", "discount_percent BETWEEN 0 AND 100")


def downgrade():
    with op.batch_alter_table("products") as batch:
        batch.drop_constraint("ck_products_discount_percent", type_="check")
        batch.drop_column("discount_percent")
