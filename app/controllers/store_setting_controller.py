from urllib.parse import urlparse

from flask import jsonify, request
from sqlalchemy.exc import SQLAlchemyError

from app.extensions import db
from app.models.store_setting import StoreSetting

HERO_IMAGE_KEY = "homepage_everyday_edit_image"


def get_storefront_settings():
    setting = db.session.get(StoreSetting, HERO_IMAGE_KEY)
    return jsonify({"hero_image_url": setting.value if setting else None}), 200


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
