"""Import domain models here so SQLAlchemy registers them with the metadata."""

from app.models.user import User  # noqa: F401
from app.models.product import Product  # noqa: F401
from app.models.store_setting import StoreSetting  # noqa: F401
from app.models.email_code import EmailCode  # noqa: F401
from app.models.user_activity import StoreOrder, WishlistItem  # noqa: F401

