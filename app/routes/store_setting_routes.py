from flask import Blueprint

from app.controllers.store_setting_controller import cancel_hero_image_change, get_storefront_settings, update_hero_image, update_prices_checkout
from app.middleware import admin_required

store_settings_bp = Blueprint("store_settings", __name__)


@store_settings_bp.get("/storefront/settings")
def storefront_settings_route():
    return get_storefront_settings()


@store_settings_bp.put("/admin/storefront-settings/hero-image")
@admin_required
def update_hero_image_route():
    return update_hero_image()


@store_settings_bp.post("/admin/storefront-settings/hero-image/cancel")
@admin_required
def cancel_hero_image_route():
    return cancel_hero_image_change()


@store_settings_bp.put("/admin/storefront-settings/prices-checkout")
@admin_required
def update_prices_checkout_route():
    return update_prices_checkout()
