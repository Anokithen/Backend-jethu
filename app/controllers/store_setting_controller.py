from urllib.parse import urlparse
from uuid import UUID, uuid4

from flask import jsonify, request
from sqlalchemy.exc import SQLAlchemyError

from app.extensions import db
from app.models.store_setting import StoreSetting
from app.services.store_setting_service import (
    HeroImageChangeConflict, cancel_hero_images, get_hero_images, save_hero_images,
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
    image_urls = get_hero_images()
    commerce_setting = db.session.get(StoreSetting, PRICES_CHECKOUT_KEY)
    return jsonify({
        "hero_image_url": image_urls[0] if image_urls else None,
        "hero_image_urls": image_urls,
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
    if not isinstance(payload, dict):
        return jsonify({"error": "Homepage images are required.", "error_code": "invalid_input"}), 400
    image_urls = payload.get("image_urls", [payload.get("image_url")])
    if not isinstance(image_urls, list) or not 1 <= len(image_urls) <= 10:
        return jsonify({"error": "Choose between 1 and 10 homepage images.", "error_code": "invalid_input"}), 400
    for image_url in image_urls:
        if (not isinstance(image_url, str) or not image_url.isascii() or len(image_url) > 2048
                or any(character.isspace() or ord(character) < 32 for character in image_url)):
            return jsonify({"error": "Valid Cloudinary image URLs are required.", "error_code": "invalid_input"}), 400
        try:
            parsed = urlparse(image_url)
            valid = (parsed.scheme == "https" and parsed.hostname == "res.cloudinary.com"
                     and not parsed.username and not parsed.password and parsed.port in (None, 443)
                     and parsed.path not in ("", "/"))
        except ValueError:
            valid = False
        if not valid:
            return jsonify({"error": "Every image must be hosted securely on Cloudinary.", "error_code": "invalid_image_url"}), 400
    if len(set(image_urls)) != len(image_urls):
        return jsonify({"error": "Choose different images for each slide.", "error_code": "invalid_input"}), 400

    operation_id = _operation_id(payload.get("operation_id", str(uuid4())))
    if operation_id is None:
        return jsonify({"error": "A valid image change ID is required.", "error_code": "invalid_input"}), 400
    try:
        saved_urls = save_hero_images(image_urls, operation_id)
    except HeroImageChangeConflict as error:
        db.session.rollback()
        return jsonify({"error": str(error), "error_code": "image_change_conflict"}), 409
    except SQLAlchemyError:
        db.session.rollback()
        return jsonify({"error": "The storefront image setting could not be saved.", "error_code": "save_failed"}), 500

    return jsonify({"hero_image_url": saved_urls[0], "hero_image_urls": saved_urls}), 200


def cancel_hero_image_change():
    payload = request.get_json(silent=True)
    operation_id = _operation_id(payload.get("operation_id")) if isinstance(payload, dict) else None
    if operation_id is None:
        return jsonify({"error": "A valid image change ID is required.", "error_code": "invalid_input"}), 400
    try:
        image_urls = cancel_hero_images(operation_id)
    except SQLAlchemyError:
        db.session.rollback()
        return jsonify({"error": "The image change could not be cancelled. Please try again.", "error_code": "cancel_failed"}), 500
    return jsonify({"hero_image_url": image_urls[0] if image_urls else None,
                    "hero_image_urls": image_urls, "cancelled": True}), 200
