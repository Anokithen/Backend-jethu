from app.extensions import db


class StoreSetting(db.Model):
    __tablename__ = "store_settings"

    key = db.Column(db.String(100), primary_key=True)
    value = db.Column(db.Text, nullable=False)
