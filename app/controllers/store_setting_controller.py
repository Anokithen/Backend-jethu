from urllib.parse import urlparse

from flask import jsonify, request
from sqlalchemy.exc import SQLAlchemyError

from app.extensions import db
from app.models.store_setting import StoreSetting

HERO_IMAGE_KEY = "homepage_everyday_edit_image"
PRICES_CHECKOUT_KEY = "prices_checkout_enabled"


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

    setting = db.session.get(StoreSetting, HERO_IMAGE_KEY)
    if setting is None:
        setting = StoreSetting(key=HERO_IMAGE_KEY, value=image_url)
        db.session.add(setting)
    else:
        setting.value = image_url
    try:
        db.session.commit()
    except SQLAlchemyError:
        db.session.rollback()
        return jsonify({"error": "The storefront image setting could not be saved.", "error_code": "save_failed"}), 500

    return jsonify({"hero_image_url": setting.value}), 200
