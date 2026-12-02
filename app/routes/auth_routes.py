from flask import Blueprint
from flask_jwt_extended import jwt_required

from app.controllers.auth_controller import (admin_access, admin_users, admin_orders, admin_set_ban, admin_user_activity,
    current_user, login, register, resend_verification, verify_email,
    request_password_reset, confirm_password_reset, wishlist, save_order, my_orders)
from app.middleware import admin_required

auth_bp = Blueprint("auth", __name__)


@auth_bp.post("/register")
def register_route():
    return register()


@auth_bp.post("/login")
def login_route():
    return login()

@auth_bp.post("/verification/resend")
def resend_verification_route(): return resend_verification()

@auth_bp.post("/verification/confirm")
def verify_email_route(): return verify_email()

@auth_bp.post("/password-reset/request")
def request_password_reset_route(): return request_password_reset()

@auth_bp.post("/password-reset/confirm")
def confirm_password_reset_route(): return confirm_password_reset()


@auth_bp.get("/me")
@jwt_required()
def current_user_route():
    return current_user()

@auth_bp.get("/wishlist")
@jwt_required()
def get_wishlist_route(): return wishlist("get")

@auth_bp.put("/wishlist")
@jwt_required()
def put_wishlist_route(): return wishlist("put")

@auth_bp.delete("/wishlist/<string:product_id>")
@jwt_required()
def delete_wishlist_route(product_id): return wishlist("delete", product_id)

@auth_bp.get("/orders")
@jwt_required()
def my_orders_route(): return my_orders()

@auth_bp.post("/orders")
@jwt_required()
def save_order_route(): return save_order()


@auth_bp.get("/admin")
@admin_required
def admin_route():
    return admin_access()


@auth_bp.get("/admin/users")
@admin_required
def admin_users_route():
    return admin_users()

@auth_bp.get("/admin/orders")
@admin_required
def admin_orders_route(): return admin_orders()

@auth_bp.get("/admin/users/<int:user_id>/activity")
@admin_required
def admin_user_activity_route(user_id): return admin_user_activity(user_id)

@auth_bp.patch("/admin/users/<int:user_id>/ban")
@admin_required
def admin_set_ban_route(user_id): return admin_set_ban(user_id)
