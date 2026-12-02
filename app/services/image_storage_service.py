from io import BytesIO

from flask import current_app
from werkzeug.utils import secure_filename


class ImageStorageNotConfigured(Exception):
    pass


class ImageStorageError(Exception):
    pass


def _image_format(data):
    if data.startswith(b"\xff\xd8\xff"):
        return "jpg"
    if data.startswith(b"\x89PNG\r\n\x1a\n"):
        return "png"
    if len(data) >= 12 and data[:4] == b"RIFF" and data[8:12] == b"WEBP":
        return "webp"
    return None


def upload_product_image(data, filename):
    cloud_name = current_app.config["CLOUDINARY_CLOUD_NAME"]
    api_key = current_app.config["CLOUDINARY_API_KEY"]
    api_secret = current_app.config["CLOUDINARY_API_SECRET"]
    if not all((cloud_name, api_key, api_secret)):
        raise ImageStorageNotConfigured

    image_format = _image_format(data)
    if image_format is None:
        raise ValueError("The uploaded file is not a supported JPEG, PNG, or WebP image.")

    stream = BytesIO(data)
    stream.name = secure_filename(filename) or f"product-image.{image_format}"
    try:
        import cloudinary
        from cloudinary import uploader

        cloudinary.config(
            cloud_name=cloud_name,
            api_key=api_key,
            api_secret=api_secret,
            secure=True,
        )
        result = uploader.upload(
            stream,
            folder=current_app.config["CLOUDINARY_PRODUCT_FOLDER"],
            resource_type="image",
            allowed_formats=["jpg", "png", "webp"],
            timeout=current_app.config["CLOUDINARY_UPLOAD_TIMEOUT_SECONDS"],
        )
    except Exception as exc:
        current_app.logger.warning("Cloudinary product image upload failed.")
        raise ImageStorageError from exc

    secure_url = result.get("secure_url") if isinstance(result, dict) else None
    if not isinstance(secure_url, str) or not secure_url.startswith("https://"):
        raise ImageStorageError
    return {"image_url": secure_url, "public_id": result.get("public_id")}
