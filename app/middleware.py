from functools import wraps

from flask import jsonify
from flask_jwt_extended import get_jwt_identity, verify_jwt_in_request

from app.services.auth_service import find_user


def admin_required(view):
    """Authorize using the persisted role rather than a client claim."""
    @wraps(view)
    def wrapped(*args, **kwargs):
        verify_jwt_in_request()
        try:
            user = find_user(int(get_jwt_identity()))
        except (TypeError, ValueError):
            user = None
        if user is None:
            return jsonify({"error": "Authentication required.", "error_code": "unauthorized"}), 401
        if user.is_banned or not user.is_verified:
            return jsonify({"error": "This account cannot access the admin area.", "error_code": "forbidden"}), 403
        if user.role != "admin":
            return jsonify({"error": "Administrator access required.", "error_code": "forbidden"}), 403
        return view(*args, **kwargs)
    return wrapped
