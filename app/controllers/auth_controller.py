from datetime import datetime, timezone
import secrets

from flask import current_app, jsonify, request
from flask_jwt_extended import create_access_token, get_jwt, get_jwt_identity
from sqlalchemy.exc import IntegrityError
from werkzeug.security import check_password_hash

from app.extensions import db
from app.models.user import User
from app.models.user_activity import WishlistItem, StoreOrder
from app.services.account_code_service import PURPOSE_RESET, PURPOSE_VERIFY, send_account_code, verify_account_code
from app.services.auth_service import authenticate, find_user, register_customer, set_password
from app.services.email_service import EmailDeliveryError, EmailNotConfigured


def _credentials(payload, include_name=False):
    if not isinstance(payload, dict):
        return None, "A JSON object is required."
    email = payload.get("email")
    password = payload.get("password")
    name = payload.get("name") if include_name else None
    if not isinstance(email, str) or len(email.strip()) > 254 or "@" not in email:
        return None, "Enter a valid email address."
    if not isinstance(password, str) or not 8 <= len(password) <= 256:
        return None, "Password must contain between 8 and 256 characters."
    if include_name and (not isinstance(name, str) or not name.strip() or len(name.strip()) > 120):
        return None, "Name is required and must be at most 120 characters."
    return {"email": email.strip().lower(), "password": password, "name": name.strip() if include_name else None}, None


def _account_token(user):
    return create_access_token(
        identity=str(user.id),
        additional_claims={"token_version": user.token_version},
    )


def _send_code(user, purpose):
    try:
        send_account_code(user, purpose)
        return True
    except (EmailNotConfigured, EmailDeliveryError):
        current_app.logger.warning("Account email code could not be delivered for user id %s.", user.id)
        return False


def register():
    values, error = _credentials(request.get_json(silent=True), include_name=True)
    if error:
        return jsonify({"error": error, "error_code": "invalid_input"}), 400
    if User.query.filter_by(email=values["email"]).first():
        return jsonify({"error": "An account with this email already exists.", "error_code": "email_exists"}), 409
    try:
        user = register_customer(values["name"], values["email"], values["password"])
    except IntegrityError:
        db.session.rollback()
        return jsonify({"error": "An account with this email already exists.", "error_code": "email_exists"}), 409
    if not _send_code(user, PURPOSE_VERIFY):
        return jsonify({"error": "Verification email could not be sent. Check the mail service settings and request a new code.", "error_code": "email_delivery_failed", "email": user.email}), 503
    return jsonify({"status": "verification_required", "email": user.email, "expires_in_minutes": current_app.config["EMAIL_OTP_EXPIRES_MINUTES"]}), 202


def resend_verification():
    payload = request.get_json(silent=True)
    email = payload.get("email") if isinstance(payload, dict) else None
    if not isinstance(email, str) or len(email.strip()) > 254 or "@" not in email:
        return jsonify({"error": "Enter a valid email address.", "error_code": "invalid_input"}), 400
    user = User.query.filter_by(email=email.strip().lower()).first()
    if user and not user.is_verified and not user.is_banned:
        _send_code(user, PURPOSE_VERIFY)
    return jsonify({"message": "If the account is awaiting verification, a new code has been sent."}), 200


def verify_email():
    payload = request.get_json(silent=True)
    email = payload.get("email") if isinstance(payload, dict) else None
    code = payload.get("code") if isinstance(payload, dict) else None
    if not isinstance(email, str) or "@" not in email or not isinstance(code, str) or len(code) != 6 or not code.isdigit():
        return jsonify({"error": "Enter your email and six-digit verification code.", "error_code": "invalid_input"}), 400
    user = User.query.filter_by(email=email.strip().lower()).first()
    if user is None or user.is_banned:
        return jsonify({"error": "The verification code is invalid or expired.", "error_code": "invalid_code"}), 400
    if user.is_verified:
        return jsonify({"error": "This email is already verified. Sign in with your password.", "error_code": "already_verified"}), 409
    valid, error = verify_account_code(user, PURPOSE_VERIFY, code)
    if not valid:
        return jsonify({"error": error, "error_code": "invalid_code"}), 400
    user.is_verified = True
    user.verified_at = datetime.now(timezone.utc)
    db.session.commit()
    return jsonify({"user": user.public(), "access_token": _account_token(user)}), 200


def login():
    values, error = _credentials(request.get_json(silent=True))
    if error:
        return jsonify({"error": error, "error_code": "invalid_input"}), 400
    user = authenticate(values["email"], values["password"])
    if user is None:
        return jsonify({"error": "Email or password is incorrect.", "error_code": "invalid_credentials"}), 401
    if user.is_banned:
        return jsonify({"error": "This account is suspended. Contact store support.", "error_code": "account_banned"}), 403
    if not user.is_verified:
        return jsonify({"error": "Verify your email before signing in.", "error_code": "email_not_verified", "email": user.email}), 403
    return jsonify({"user": user.public(), "access_token": _account_token(user)}), 200


def request_password_reset():
    payload = request.get_json(silent=True)
    email = payload.get("email") if isinstance(payload, dict) else None
    if not isinstance(email, str) or len(email.strip()) > 254 or "@" not in email:
        return jsonify({"error": "Enter a valid email address.", "error_code": "invalid_input"}), 400
    user = User.query.filter_by(email=email.strip().lower()).first()
    if user and user.is_verified and not user.is_banned:
        _send_code(user, PURPOSE_RESET)
    return jsonify({"message": "If an eligible account exists, a password reset code has been sent."}), 200


def confirm_password_reset():
    payload = request.get_json(silent=True)
    if not isinstance(payload, dict):
        return jsonify({"error": "A JSON object is required.", "error_code": "invalid_input"}), 400
    email, code, password = payload.get("email"), payload.get("code"), payload.get("new_password")
    if not isinstance(email, str) or "@" not in email or not isinstance(code, str) or len(code) != 6 or not code.isdigit():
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
    return jsonify({"users": [user.public() for user in users]}), 200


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
    for product in products:
        if not isinstance(product, dict) or not isinstance(product.get("id"), (str, int)):
            return jsonify({"error": "Each wishlist item must include a product id.", "error_code": "invalid_input"}), 400
    WishlistItem.query.filter_by(user_id=user_id).delete(synchronize_session=False)
    for product in products:
        db.session.add(WishlistItem(user_id=user_id, product_id=str(product["id"]), product_snapshot=product))
    db.session.commit()
    return jsonify({"items": products}), 200


def save_order():
    user_id = int(get_jwt_identity())
    payload = request.get_json(silent=True)
    lines = payload.get("lines") if isinstance(payload, dict) else None
    if not isinstance(lines, list) or not lines or len(lines) > 100:
        return jsonify({"error": "An order must contain between 1 and 100 items.", "error_code": "invalid_input"}), 400
    safe_lines, total = [], 0
    for line in lines:
        if not isinstance(line, dict):
            return jsonify({"error": "Invalid order item.", "error_code": "invalid_input"}), 400
        try:
            quantity = int(line.get("quantity", 1))
            price = int(line.get("price"))
        except (TypeError, ValueError):
            return jsonify({"error": "Order prices and quantities must be whole numbers.", "error_code": "invalid_input"}), 400
        if quantity < 1 or quantity > 99 or price < 0 or price > 100_000_000:
            return jsonify({"error": "Order quantity or price is out of range.", "error_code": "invalid_input"}), 400
        category = line.get("category", "")
        safe_lines.append({"id": str(line.get("id", ""))[:80], "name": str(line.get("name", "Item"))[:160], "category": str(category)[:40], "size": str(line.get("size", ""))[:20], "price": price, "quantity": quantity, "image": str(line.get("image", ""))[:2048]})
        total += price * quantity
    order = StoreOrder(id=secrets.token_urlsafe(18), user_id=user_id, total=total, lines=safe_lines, status="demo")
    db.session.add(order)
    db.session.commit()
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
