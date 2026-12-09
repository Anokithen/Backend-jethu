import re
from unicodedata import category, normalize
from urllib.parse import urlsplit
from uuid import uuid4

from sqlalchemy.exc import IntegrityError

from app.extensions import db
from app.models.product import Product

MAX_PRODUCT_IMAGES = 10
MAX_SLUG_LENGTH = 160


class ProductSlugConflict(Exception):
    pass


def _slug_from_name(name):
    characters = normalize("NFC", name.lower())
    slug = "".join(char if char.isalnum() or category(char).startswith("M") else "-" for char in characters)
    return re.sub(r"-+", "-", slug).strip("-")[:MAX_SLUG_LENGTH].rstrip("-") or "product"


def _image_url(value):
    if not isinstance(value, str):
        return None
    value = value.strip()
    if not 1 <= len(value) <= 2048 or any(char.isspace() for char in value):
        return None
    try:
        parsed = urlsplit(value)
        if parsed.scheme not in ("http", "https") or not parsed.hostname or parsed.username or parsed.password:
            return None
        parsed.port  # Reject invalid port numbers as well as malformed hosts.
    except ValueError:
        return None
    return value


def normalize_product_gallery(values, product=None, partial=False):
    """Validate the ordered gallery and keep the legacy cover URL in sync."""
    if "images" in values:
        images = values["images"]
        if not isinstance(images, list) or not 1 <= len(images) <= MAX_PRODUCT_IMAGES:
            return "Choose between 1 and 10 product images."
        normalized = []
        seen = set()
        for item in images:
            if not isinstance(item, dict) or set(item) - {"url", "label"}:
                return "Each product image must contain a URL and a view label."
            url = _image_url(item.get("url"))
            label = item.get("label", "Product view")
            if not url:
                return "Each product image must have a valid HTTP or HTTPS URL, up to 2048 characters."
            if not isinstance(label, str) or not 1 <= len(label.strip()) <= 80 or any(ord(char) < 32 for char in label):
                return "Image view labels must contain 1 to 80 characters."
            if url in seen:
                return "Choose distinct product images."
            seen.add(url)
            normalized.append({"url": url, "label": label.strip()})
        cover = normalized[0]["url"]
        if "image" in values and _image_url(values["image"]) != cover:
            return "The cover image must match the first product image."
        values["images"] = normalized
        values["image"] = cover
    elif "image" in values:
        cover = _image_url(values["image"])
        if not cover:
            return "Image must be a valid HTTP or HTTPS URL, up to 2048 characters."
        existing = product.images if product and product.images else []
        selected = next((item for item in existing if item["url"] == cover), None)
        if selected:
            images = [selected, *(item for item in existing if item["url"] != cover)]
        else:
            images = [{"url": cover, "label": "Product view"}, *existing[1:]]
        values["image"] = cover
        values["images"] = images
    elif not partial:
        return "Choose at least one product image."
    return None


def list_products(category=None, search=None, product_type=None):
    query = Product.query
    if category:
        query = query.filter_by(category=category)
    if product_type:
        query = query.filter_by(product_type=product_type)
    if search:
        query = query.filter(Product.name.ilike(f"%{search}%"))
    return query.order_by(Product.name.asc()).all()


def find_product(product_id):
    return db.session.get(Product, product_id)


def create_catalog_product(values):
    identifier = uuid4().hex
    attributes = {**values, "id": f"p-{identifier}"}
    if attributes.get("slug"):
        return save_product(Product(), attributes)

    base = _slug_from_name(attributes["name"])
    attributes["slug"] = base
    try:
        return save_product(Product(), attributes)
    except ProductSlugConflict:
        # The database decides uniqueness, including requests that insert concurrently.
        suffix = f"-{identifier}"
        prefix = base[:MAX_SLUG_LENGTH - len(suffix)].rstrip("-")
        attributes["slug"] = f"{prefix}{suffix}"
        return save_product(Product(), attributes)


def save_product(product, values):
    for key, value in values.items():
        setattr(product, key, value)
    db.session.add(product)
    product_id = product.id
    try:
        db.session.commit()
    except IntegrityError as exc:
        db.session.rollback()
        slug = values.get("slug")
        if slug and Product.query.filter(Product.slug == slug, Product.id != product_id).first():
            raise ProductSlugConflict from exc
        raise
    return product


def remove_product(product):
    db.session.delete(product)
    db.session.commit()
