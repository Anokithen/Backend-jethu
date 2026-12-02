"""Import domain models here so SQLAlchemy registers them with the metadata."""

from app.models.user import User  # noqa: F401
from app.models.product import Product  # noqa: F401

