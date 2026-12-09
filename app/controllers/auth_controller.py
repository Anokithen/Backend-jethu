import re

from flask import current_app, jsonify, request
from flask_jwt_extended import create_access_token, get_jwt_identity
from sqlalchemy.exc import IntegrityError

from app.extensions import db
from app.models.user import User
from app.models.user_activity import WishlistItem, StoreOrder
from app.models.store_setting import StoreSetting
from app.services.account_code_service import PURPOSE_RESET, send_account_code, verify_account_code
from app.services.auth_service import authenticate, find_user, register_customer, set_password
from app.services.order_service import OrderPriceChanged, create_order
from app.services.email_service import EmailDeliveryError, EmailNotConfigured


def _valid_email(value):
    return isinstance(value, str) and len(value.strip()) <= 254 and re.fullmatch(r"[^\s@]+@[^\s@]+\.[^\s@]+", value.strip()) is not None


def _credentials(payload, include_name=False):
    if not isinstance(payload, dict):
        return None, "A JSON object is required."
    email = payload.get("email")
    password = payload.get("password")
    name = payload.get("name") if include_name else None
    phone = payload.get("phone") if include_name else None
    if not _valid_email(email):
        return None, "Enter a valid email address."
    if not isinstance(password, str) or not 8 <= len(password) <= 256:
        return None, "Password must contain between 8 and 256 characters."
    if include_name and (not isinstance(name, str) or not name.strip() or len(name.strip()) > 120):
        return None, "Name is required and must be at most 120 characters."
    if include_name and (not isinstance(phone, str) or not 7 <= len(phone.strip()) <= 20 or re.fullmatch(r"\+?[0-9 ()-]+", phone.strip()) is None or not 7 <= len(re.sub(r"\D", "", phone)) <= 15):
        return None, "Enter a valid mobile phone number (7 to 20 characters, digits with an optional leading +)."
    return {"email": email.strip().lower(), "password": password, "name": name.strip() if include_name else None, "phone": phone.strip() if include_name else None}, None


def _account_token(user):
    return create_access_token(
        identity=str(user.id),
        additional_claims={"token_version": user.token_version},
    )


def _send_code(user, purpose):
    try:
        send_account_code(user, purpose)
        return True
    except EmailNotConfigured:
        current_app.logger.error(
            "Account email code could not be delivered for user id %s: email provider is not configured.",
            user.id,
        )
        return False
    except EmailDeliveryError:
        current_app.logger.exception(
            "Account email code could not be delivered for user id %s; see provider exception above.",
            user.id,
        )
        return False


def register():
    values, error = _credentials(request.get_json(silent=True), include_name=True)
    if error:
        return jsonify({"error": error, "error_code": "invalid_input"}), 400
    if User.query.filter_by(email=values["email"]).first():
        return jsonify({"error": "An account with this email already exists.", "error_code": "email_exists"}), 409
    try:
        user = register_customer(values["name"], values["email"], values["phone"], values["password"])
    except IntegrityError:
        db.session.rollback()
        return jsonify({"error": "An account with this email already exists.", "error_code": "email_exists"}), 409
    return jsonify({"user": user.public(), "access_token": _account_token(user)}), 201


def login():
    values, error = _credentials(request.get_json(silent=True))
    if error:
        return jsonify({"error": error, "error_code": "invalid_input"}), 400
    user = authenticate(values["email"], values["password"])
    if user is None:
        return jsonify({"error": "Email or password is incorrect.", "error_code": "invalid_credentials"}), 401
    if user.is_banned:
        return jsonify({"error": "This account is suspended. Contact store support.", "error_code": "account_banned"}), 403
    return jsonify({"user": user.public(), "access_token": _account_token(user)}), 200


def request_password_reset():
    payload = request.get_json(silent=True)
    email = payload.get("email") if isinstance(payload, dict) else None
    if not _valid_email(email):
        return jsonify({"error": "Enter a valid email address.", "error_code": "invalid_input"}), 400
    user = User.query.filter_by(email=email.strip().lower()).first()
    if user and not user.is_banned:
        _send_code(user, PURPOSE_RESET)
    return jsonify({"message": "If an eligible account exists, a password reset code has been sent."}), 200


def confirm_password_reset():
    payload = request.get_json(silent=True)
    if not isinstance(payload, dict):
        return jsonify({"error": "A JSON object is required.", "error_code": "invalid_input"}), 400
    email, code, password = payload.get("email"), payload.get("code"), payload.get("new_password")
    if not _valid_email(email) or not isinstance(code, str) or len(code) != 6 or not code.isascii() or not code.isdigit():
        return jsonify({"error": "Enter your email and six-digit reset code.", "error_code": "invalid_input"}), 400
    if not isinstance(password, str) or not 8 <= len(password) <= 256:
        return jsonify({"error": "Password must contain between 8 and 256 characters.", "error_code": "invalid_input"}), 400
    user = User.query.filter_by(email=email.strip().lower()).first()
    if user is None or user.is_banned:
        return jsonify({"error": "The reset code is invalid or expired.", "error_code": "invalid_code"}), 400
    valid, error = verify_account_code(user, PURPOSE_RESET, code)
    if not valid:
        return jsonify({"error": error, "error_code": "invalid_code"}), 400
    set_password(user, password)
    db.session.commit()
    return jsonify({"message": "Password reset. You can now sign in with your new password."}), 200


def current_user():
    try:
        user_id = int(get_jwt_identity())
    except (TypeError, ValueError):
        return jsonify({"error": "Invalid session.", "error_code": "invalid_session"}), 401
    user = find_user(user_id)
    if user is None:
        return jsonify({"error": "Account no longer exists.", "error_code": "account_not_found"}), 401
    return jsonify({"user": user.public()}), 200


def admin_access():
    return jsonify({"status": "ok", "scope": "admin"}), 200


def admin_users():
    users = User.query.order_by(User.created_at.desc()).all()
    return jsonify({"users": [user.public(include_phone=True) for user in users]}), 200


def admin_orders():
    rows = StoreOrder.query.order_by(StoreOrder.created_at.desc()).limit(500).all()
    users = {user.id: user.email for user in User.query.filter(User.id.in_([row.user_id for row in rows])).all()} if rows else {}
    return jsonify({"orders": [{**row.public(), "email": users.get(row.user_id, "") } for row in rows]}), 200


def admin_set_ban(user_id):
    payload = request.get_json(silent=True)
    is_banned = payload.get("is_banned") if isinstance(payload, dict) else None
    if not isinstance(is_banned, bool):
        return jsonify({"error": "is_banned must be true or false.", "error_code": "invalid_input"}), 400
    try:
        current_user_id = int(get_jwt_identity())
    except (TypeError, ValueError):
        current_user_id = None
    user = db.session.get(User, user_id)
    if user is None:
        return jsonify({"error": "Account not found.", "error_code": "account_not_found"}), 404
    if user.id == current_user_id or user.role == "admin":
        return jsonify({"error": "Administrator accounts cannot be banned here.", "error_code": "forbidden"}), 403
    if user.is_banned != is_banned:
        user.is_banned = is_banned
        user.token_version += 1
        db.session.commit()
    return jsonify({"user": user.public()}), 200


def wishlist(action, product_id=None):
    try:
        user_id = int(get_jwt_identity())
    except (TypeError, ValueError):
        return jsonify({"error": "Invalid session.", "error_code": "invalid_session"}), 401
    if action == "get":
        rows = WishlistItem.query.filter_by(user_id=user_id).order_by(WishlistItem.created_at.desc()).all()
        return jsonify({"items": [row.product_snapshot for row in rows]}), 200
    if action == "delete":
        row = db.session.get(WishlistItem, (user_id, product_id))
        if row:
            db.session.delete(row)
            db.session.commit()
        return jsonify({"status": "ok"}), 200
    payload = request.get_json(silent=True)
    products = payload.get("items") if isinstance(payload, dict) else None
    if not isinstance(products, list) or len(products) > 500:
        return jsonify({"error": "items must be a list of up to 500 products.", "error_code": "invalid_input"}), 400
    unique_products = {}
    for product in products:
        if not isinstance(product, dict) or type(product.get("id")) not in (str, int) or not 1 <= len(str(product["id"])) <= 80:
            return jsonify({"error": "Each wishlist item must include a product id.", "error_code": "invalid_input"}), 400
        unique_products[str(product["id"])] = product
    WishlistItem.query.filter_by(user_id=user_id).delete(synchronize_session=False)
    for product_id, product in unique_products.items():
        db.session.add(WishlistItem(user_id=user_id, product_id=product_id, product_snapshot=product))
    db.session.commit()
    return jsonify({"items": list(unique_products.values())}), 200


def save_order():
    commerce_setting = db.session.get(StoreSetting, "prices_checkout_enabled")
    if commerce_setting is not None and commerce_setting.value.lower() == "false":
        return jsonify({"error": "Checkout is currently unavailable.", "error_code": "checkout_disabled"}), 403
    user_id = int(get_jwt_identity())
    payload = request.get_json(silent=True)
    lines = payload.get("lines") if isinstance(payload, dict) else None
    try:
        order, error = create_order(user_id, lines)
    except OrderPriceChanged:
        return jsonify({"error": "A product price changed. Review your order total and try again.", "error_code": "order_price_changed"}), 409
    if error:
        return jsonify({"error": error, "error_code": "invalid_input"}), 400
    return jsonify({"order": order.public()}), 201


def my_orders():
    user_id = int(get_jwt_identity())
    orders = StoreOrder.query.filter_by(user_id=user_id).order_by(StoreOrder.created_at.desc()).all()
    return jsonify({"orders": [order.public() for order in orders]}), 200


def admin_user_activity(user_id):
    user = db.session.get(User, user_id)
    if user is None:
        return jsonify({"error": "Account not found.", "error_code": "account_not_found"}), 404
    wishlist_rows = WishlistItem.query.filter_by(user_id=user_id).order_by(WishlistItem.created_at.desc()).all()
    orders = StoreOrder.query.filter_by(user_id=user_id).order_by(StoreOrder.created_at.desc()).all()
    return jsonify({"user": user.public(), "wishlist": [row.product_snapshot for row in wishlist_rows], "orders": [order.public() for order in orders]}), 200
