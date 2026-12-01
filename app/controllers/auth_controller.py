from flask import jsonify, request
from flask_jwt_extended import create_access_token, get_jwt_identity
from sqlalchemy.exc import IntegrityError

from app.services.auth_service import authenticate, find_user, register_customer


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


def register():
    values, error = _credentials(request.get_json(silent=True), include_name=True)
    if error:
        return jsonify({"error": error, "error_code": "invalid_input"}), 400
    try:
        # Public registration deliberately ignores any submitted role field.
        user = register_customer(values["name"], values["email"], values["password"])
    except IntegrityError:
        from app.extensions import db
        db.session.rollback()
        return jsonify({"error": "An account with this email already exists.", "error_code": "email_exists"}), 409
    token = create_access_token(identity=str(user.id))
    return jsonify({"user": user.public(), "access_token": token}), 201


def login():
    values, error = _credentials(request.get_json(silent=True))
    if error:
        return jsonify({"error": error, "error_code": "invalid_input"}), 400
    user = authenticate(values["email"], values["password"])
    if user is None:
        return jsonify({"error": "Email or password is incorrect.", "error_code": "invalid_credentials"}), 401
    token = create_access_token(identity=str(user.id))
    return jsonify({"user": user.public(), "access_token": token}), 200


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
    from app.models.user import User

    users = User.query.order_by(User.created_at.desc()).all()
    return jsonify({"users": [user.public() for user in users]}), 200
