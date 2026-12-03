from urllib.parse import urlparse
from uuid import UUID, uuid4

from flask import jsonify, request
from sqlalchemy.exc import SQLAlchemyError

from app.extensions import db
from app.models.store_setting import StoreSetting
from app.services.store_setting_service import (
    HERO_IMAGE_KEY, HeroImageChangeConflict, cancel_hero_image, save_hero_image,
)

PRICES_CHECKOUT_KEY = "prices_checkout_enabled"


def _operation_id(value):
    if not isinstance(value, str):
        return None
    try:
        return value if str(UUID(value)) == value else None
    except ValueError:
        return None


def get_storefront_settings():
    setting = db.session.get(StoreSetting, HERO_IMAGE_KEY)
    commerce_setting = db.session.get(StoreSetting, PRICES_CHECKOUT_KEY)
    return jsonify({
        "hero_image_url": setting.value if setting else None,
        "prices_checkout_enabled": commerce_setting.value.lower() != "false" if commerce_setting else True,
    }), 200


def update_prices_checkout():
    payload = request.get_json(silent=True)
    enabled = payload.get("enabled") if isinstance(payload, dict) else None
    if not isinstance(enabled, bool):
        return jsonify({"error": "enabled must be true or false.", "error_code": "invalid_input"}), 400

    setting = db.session.get(StoreSetting, PRICES_CHECKOUT_KEY)
    if setting is None:
        setting = StoreSetting(key=PRICES_CHECKOUT_KEY, value=str(enabled).lower())
        db.session.add(setting)
    else:
        setting.value = str(enabled).lower()
    try:
        db.session.commit()
    except SQLAlchemyError:
        db.session.rollback()
        return jsonify({"error": "The checkout visibility setting could not be saved.", "error_code": "save_failed"}), 500
    return jsonify({"prices_checkout_enabled": enabled}), 200


def update_hero_image():
    payload = request.get_json(silent=True)
    image_url = payload.get("image_url") if isinstance(payload, dict) else None
    if not isinstance(image_url, str) or len(image_url) > 2048:
        return jsonify({"error": "A valid Cloudinary image URL is required.", "error_code": "invalid_input"}), 400

    parsed = urlparse(image_url)
    if parsed.scheme != "https" or parsed.hostname != "res.cloudinary.com":
        return jsonify({"error": "The image must be hosted securely on Cloudinary.", "error_code": "invalid_image_url"}), 400

    operation_id = _operation_id(payload.get("operation_id", str(uuid4())))
    if operation_id is None:
        return jsonify({"error": "A valid image change ID is required.", "error_code": "invalid_input"}), 400
    try:
        saved_url = save_hero_image(image_url, operation_id)
    except HeroImageChangeConflict as error:
        db.session.rollback()
        return jsonify({"error": str(error), "error_code": "image_change_conflict"}), 409
    except SQLAlchemyError:
        db.session.rollback()
        return jsonify({"error": "The storefront image setting could not be saved.", "error_code": "save_failed"}), 500

    return jsonify({"hero_image_url": saved_url}), 200


def cancel_hero_image_change():
    payload = request.get_json(silent=True)
    operation_id = _operation_id(payload.get("operation_id")) if isinstance(payload, dict) else None
    if operation_id is None:
        return jsonify({"error": "A valid image change ID is required.", "error_code": "invalid_input"}), 400
    try:
        image_url = cancel_hero_image(operation_id)
    except SQLAlchemyError:
        db.session.rollback()
        return jsonify({"error": "The image change could not be cancelled. Please try again.", "error_code": "cancel_failed"}), 500
    return jsonify({"hero_image_url": image_url, "cancelled": True}), 200
