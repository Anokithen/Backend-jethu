"""Add persisted storefront catalogue."""
from alembic import op
import sqlalchemy as sa

revision = "0002_products"
down_revision = "0001_users"
branch_labels = None
depends_on = None


def upgrade():
    op.create_table(
        "products",
        sa.Column("id", sa.String(length=80), primary_key=True),
        sa.Column("slug", sa.String(length=160), nullable=False),
        sa.Column("name", sa.String(length=160), nullable=False),
        sa.Column("category", sa.String(length=40), nullable=False),
        sa.Column("price", sa.Integer(), nullable=False),
        sa.Column("image", sa.String(length=2048), nullable=False),
        sa.Column("color", sa.String(length=7), nullable=False, server_default="#c9ad6a"),
        sa.Column("color_name", sa.String(length=80), nullable=False, server_default="Gold"),
        sa.Column("sizes", sa.JSON(), nullable=False),
        sa.Column("is_new", sa.Boolean(), nullable=False, server_default=sa.false()),
        sa.Column("best_seller", sa.Boolean(), nullable=False, server_default=sa.false()),
        # MySQL does not allow defaults on TEXT columns. The model supplies an
        # empty string when creating products through the application.
        sa.Column("description", sa.Text(), nullable=False),
        sa.Column("material", sa.String(length=120), nullable=False, server_default=""),
        sa.Column("fit", sa.String(length=80), nullable=False, server_default="Regular"),
        sa.CheckConstraint("price >= 0", name="ck_products_nonnegative_price"),
        sa.UniqueConstraint("slug", name="uq_products_slug"),
        mysql_engine="InnoDB",
        mysql_charset="utf8mb4",
        mysql_collate="utf8mb4_unicode_ci",
    )
    op.create_index("ix_products_category", "products", ["category"])


def downgrade():
    op.drop_index("ix_products_category", table_name="products")
    op.drop_table("products")
