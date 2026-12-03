from app.extensions import db
from app.models.product import Product


def list_products(category=None, search=None, product_type=None):
    query = Product.query
    if category:
        query = query.filter_by(category=category)
    if product_type:
        query = query.filter_by(category="Women", product_type=product_type)
    if search:
        query = query.filter(Product.name.ilike(f"%{search}%"))
    return query.order_by(Product.name.asc()).all()


def find_product(product_id):
    return db.session.get(Product, product_id)


def save_product(product, values):
    for key, value in values.items():
        setattr(product, key, value)
    db.session.add(product)
    db.session.commit()
    return product


def remove_product(product):
    db.session.delete(product)
    db.session.commit()
