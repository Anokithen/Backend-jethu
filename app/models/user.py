from datetime import datetime, timezone

from app.extensions import db


class User(db.Model):
    __tablename__ = "users"

    id = db.Column(db.Integer, primary_key=True)
    name = db.Column(db.String(120), nullable=False)
    email = db.Column(db.String(254), nullable=False)
    phone = db.Column(db.String(20), nullable=True)
    password_hash = db.Column(db.String(255), nullable=False)
    role = db.Column(db.String(20), nullable=False, default="customer", server_default="customer")
    created_at = db.Column(db.DateTime(timezone=True), nullable=False, default=lambda: datetime.now(timezone.utc))
    is_verified = db.Column(db.Boolean, nullable=False, default=True, server_default=db.true())
    verified_at = db.Column(db.DateTime(timezone=True), nullable=True)
    is_banned = db.Column(db.Boolean, nullable=False, default=False, server_default=db.false())
    token_version = db.Column(db.Integer, nullable=False, default=0, server_default="0")

    __table_args__ = (
        db.UniqueConstraint("email", name="uq_users_email"),
        db.CheckConstraint("role IN ('customer', 'admin')", name="ck_users_role"),
        {"mysql_engine": "InnoDB", "mysql_charset": "utf8mb4", "mysql_collate": "utf8mb4_unicode_ci"},
    )

    def public(self, include_phone=False):
        result = {
            "id": self.id,
            "name": self.name,
            "email": self.email,
            "role": self.role,
            "is_banned": self.is_banned,
            "created_at": self.created_at.replace(tzinfo=timezone.utc).isoformat() if self.created_at else None,
        }
        if include_phone:
            result["phone"] = self.phone
        return result
