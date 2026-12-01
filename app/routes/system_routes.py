from flask import Blueprint

from app.controllers.system_controller import api_info

system_bp = Blueprint("system", __name__)


@system_bp.get("/")
def index():
    return api_info()

