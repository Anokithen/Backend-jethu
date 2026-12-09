from datetime import datetime, timezone

from app.extensions import db


class Product(db.Model):
    __tablename__ = "products"

    id = db.Column(db.String(80), primary_key=True)
    slug = db.Column(db.String(160), nullable=False, unique=True)
    name = db.Column(db.String(160), nullable=False)
    category = db.Column(db.String(40), nullable=False, index=True)
    product_type = db.Column(db.String(40), nullable=True)
    price = db.Column(db.Integer, nullable=False)
    discount_percent = db.Column(db.Integer, nullable=False, server_default="0")
    image = db.Column(db.String(2048), nullable=False)
    images = db.Column(db.JSON, nullable=True)
    color = db.Column(db.String(7), nullable=False, default="#c9ad6a")
    color_name = db.Column(db.String(80), nullable=False, default="Gold")
    sizes = db.Column(db.JSON, nullable=False, default=list)
    is_new = db.Column(db.Boolean, nullable=False, default=False)
    best_seller = db.Column(db.Boolean, nullable=False, default=False)
    description = db.Column(db.Text, nullable=False, default="")
    material = db.Column(db.String(120), nullable=False, default="")
    fit = db.Column(db.String(80), nullable=False, default="Regular")
    created_at = db.Column(db.DateTime(timezone=True), nullable=True, default=lambda: datetime.now(timezone.utc))

    __table_args__ = (
        db.Index("ix_products_category_type", "category", "product_type"),
        db.CheckConstraint("price >= 0", name="ck_products_nonnegative_price"),
        db.CheckConstraint("discount_percent BETWEEN 0 AND 100", name="ck_products_discount_percent"),
        {"mysql_engine": "InnoDB", "mysql_charset": "utf8mb4", "mysql_collate": "utf8mb4_unicode_ci"},
    )

    @property
    def effective_price(self):
        # Round the final unit price to the nearest whole rupee, with halves rounded up.
        return (self.price * (100 - self.discount_percent) + 50) // 100

    def public(self):
        return {
            "id": self.id, "slug": self.slug, "name": self.name,
            "category": self.category, "productType": self.product_type,
            "price": self.price, "discountPercent": self.discount_percent, "image": self.image,
            "images": self.images or [{"url": self.image, "label": "Product view"}],
            "color": self.color, "colorName": self.color_name,
            "sizes": self.sizes or [], "isNew": self.is_new,
            "bestSeller": self.best_seller, "description": self.description,
            "material": self.material, "fit": self.fit,
            "createdAt": self.created_at.replace(tzinfo=timezone.utc).isoformat() if self.created_at else None,
        }
