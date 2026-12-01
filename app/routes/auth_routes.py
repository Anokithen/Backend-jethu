from flask import Blueprint
from flask_jwt_extended import jwt_required

from app.controllers.auth_controller import admin_access, admin_users, current_user, login, register
from app.middleware import admin_required

auth_bp = Blueprint("auth", __name__)


@auth_bp.post("/register")
def register_route():
    return register()


@auth_bp.post("/login")
def login_route():
    return login()


@auth_bp.get("/me")
@jwt_required()
def current_user_route():
    return current_user()


@auth_bp.get("/admin")
@admin_required
def admin_route():
    return admin_access()


@auth_bp.get("/admin/users")
@admin_required
def admin_users_route():
    return admin_users()
