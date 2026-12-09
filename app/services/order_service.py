"""Build order records from the persisted catalogue, never client prices."""
import secrets

from app.extensions import db
from app.models.product import Product
from app.models.user_activity import StoreOrder


class OrderPriceChanged(Exception):
    pass


def create_order(user_id, lines):
    if not isinstance(lines, list) or not 1 <= len(lines) <= 100:
        return None, "An order must contain between 1 and 100 items."
    safe_lines, total = [], 0
    quantities = {}
    for line in lines:
        if not isinstance(line, dict):
            return None, "Invalid order item."
        product_id = line.get("id")
        quantity = line.get("quantity", 1)
        size = line.get("size", "")
        if not isinstance(product_id, str) or not 1 <= len(product_id) <= 80:
            return None, "Choose a valid product."
        if type(quantity) is not int or not 1 <= quantity <= 99:
            return None, "Order quantities must be whole numbers between 1 and 99."
        product = db.session.get(Product, product_id)
        if product is None:
            return None, "A product in your bag is no longer available. Remove it and try again."
        if not isinstance(size, str) or len(size) > 30 or (product.sizes and size not in product.sizes):
            return None, "Choose an available size for each product."
        key = (product_id, size)
        quantities[key] = quantities.get(key, 0) + quantity
        if quantities[key] > 99:
            return None, "You can order at most 99 of each product and size."
        unit_price = product.effective_price
        if "expectedPrice" in line:
            expected_price = line["expectedPrice"]
            if type(expected_price) is not int or not 0 <= expected_price <= 100_000_000:
                return None, "Expected prices must be whole numbers between 0 and 100,000,000 LKR."
            if expected_price != unit_price:
                raise OrderPriceChanged
        safe_lines.append({
            "id": product.id, "name": product.name, "category": product.category,
            "size": size, "price": unit_price, "quantity": quantity, "image": product.image,
        })
        total += unit_price * quantity
        if total > 2_147_483_647:
            return None, "The order total is too large. Please reduce your bag."
    order = StoreOrder(id=secrets.token_urlsafe(18), user_id=user_id, total=total, lines=safe_lines, status="demo")
    db.session.add(order)
    db.session.commit()
    return order, None
