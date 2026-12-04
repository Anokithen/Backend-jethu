from datetime import datetime, timezone

from app.extensions import db


class WishlistItem(db.Model):
    __tablename__ = "wishlist_items"

    user_id = db.Column(db.Integer, db.ForeignKey("users.id", ondelete="CASCADE"), primary_key=True)
    product_id = db.Column(db.String(80), primary_key=True)
    product_snapshot = db.Column(db.JSON, nullable=False)
    created_at = db.Column(db.DateTime(timezone=True), nullable=False, default=lambda: datetime.now(timezone.utc))

    __table_args__ = (
        {"mysql_engine": "InnoDB", "mysql_charset": "utf8mb4", "mysql_collate": "utf8mb4_unicode_ci"},
    )


class StoreOrder(db.Model):
    __tablename__ = "store_orders"

    id = db.Column(db.String(40), primary_key=True)
    user_id = db.Column(db.Integer, db.ForeignKey("users.id", ondelete="CASCADE"), nullable=False, index=True)
    total = db.Column(db.Integer, nullable=False)
    lines = db.Column(db.JSON, nullable=False)
    status = db.Column(db.String(20), nullable=False, default="demo", server_default="demo")
    created_at = db.Column(db.DateTime(timezone=True), nullable=False, default=lambda: datetime.now(timezone.utc), index=True)

    __table_args__ = (
        db.CheckConstraint("total >= 0", name="ck_store_orders_nonnegative_total"),
        {"mysql_engine": "InnoDB", "mysql_charset": "utf8mb4", "mysql_collate": "utf8mb4_unicode_ci"},
    )

    def public(self):
        return {
            "id": self.id,
            "total": self.total,
            "lines": self.lines or [],
            "status": self.status,
            "created": self.created_at.replace(tzinfo=timezone.utc).isoformat() if self.created_at else None,
        }
