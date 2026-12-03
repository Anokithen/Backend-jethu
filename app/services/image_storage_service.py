from io import BytesIO
from urllib.parse import unquote, urlsplit

from flask import current_app
from cloudinary import uploader
from cloudinary.exceptions import AuthorizationRequired
from werkzeug.utils import secure_filename


class ImageStorageNotConfigured(Exception):
    pass


class ImageStorageError(Exception):
    pass


class ImageStorageAuthenticationError(ImageStorageError):
    pass


def _credentials():
    names = {
        "cloud_name": "CLOUDINARY_CLOUD_NAME",
        "api_key": "CLOUDINARY_API_KEY",
        "api_secret": "CLOUDINARY_API_SECRET",
    }
    credentials = {key: (current_app.config.get(name) or "").strip() for key, name in names.items()}
    if all(credentials.values()):
        return credentials

    configured_url = (current_app.config.get("CLOUDINARY_URL") or "").strip()
    if configured_url:
        try:
            parsed = urlsplit(configured_url)
            if (parsed.scheme == "cloudinary" and parsed.hostname and parsed.username and parsed.password
                    and parsed.port is None and parsed.path in ("", "/") and not parsed.query and not parsed.fragment):
                return {"cloud_name": parsed.hostname, "api_key": unquote(parsed.username), "api_secret": unquote(parsed.password)}
        except ValueError:
            pass
        raise ImageStorageNotConfigured("CLOUDINARY_URL has an invalid format. Copy the API environment variable from your Cloudinary console into the backend service variables, then redeploy the backend.")

    missing = ", ".join(name for key, name in names.items() if not credentials[key])
    raise ImageStorageNotConfigured(
        f"Image uploads are unavailable. Set {missing} on the Railway backend service, "
        "or set CLOUDINARY_URL, then redeploy the backend. Local .env and Vercel variables do not configure Railway."
    )


def _image_format(data):
    if data.startswith(b"\xff\xd8\xff"):
        return "jpg"
    if data.startswith(b"\x89PNG\r\n\x1a\n"):
        return "png"
    if len(data) >= 12 and data[:4] == b"RIFF" and data[8:12] == b"WEBP":
        return "webp"
    return None


def upload_product_image(data, filename):
    credentials = _credentials()

    image_format = _image_format(data)
    if image_format is None:
        raise ValueError("The uploaded file is not a supported JPEG, PNG, or WebP image.")

    stream = BytesIO(data)
    stream.name = secure_filename(filename) or f"product-image.{image_format}"
    try:
        result = uploader.upload(
            stream,
            folder=current_app.config["CLOUDINARY_PRODUCT_FOLDER"],
            resource_type="image",
            allowed_formats=["jpg", "png", "webp"],
            timeout=current_app.config["CLOUDINARY_UPLOAD_TIMEOUT_SECONDS"],
            **credentials,
        )
    except AuthorizationRequired as exc:
        current_app.logger.warning("Cloudinary rejected the configured image storage credentials.")
        raise ImageStorageAuthenticationError from exc
    except Exception as exc:
        current_app.logger.warning("Cloudinary product image upload failed.")
        raise ImageStorageError from exc

    secure_url = result.get("secure_url") if isinstance(result, dict) else None
    if not isinstance(secure_url, str) or not secure_url.startswith("https://"):
        raise ImageStorageError
    return {"image_url": secure_url, "public_id": result.get("public_id")}
