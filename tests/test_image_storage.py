import base64
from io import BytesIO
import unittest
from unittest.mock import patch
from uuid import uuid4

from cloudinary.exceptions import AuthorizationRequired
from flask_jwt_extended import create_access_token

from app import create_app
from app.config import Config
from app.extensions import db
from app.models.user import User
from app.services.image_storage_service import ImageStorageNotConfigured, upload_product_image


class TestConfig(Config):
    TESTING = True
    SQLALCHEMY_DATABASE_URI = "sqlite://"
    SQLALCHEMY_ENGINE_OPTIONS = {}
    AUTO_CREATE_TABLES = False
    JWT_SECRET_KEY = "isolated-image-storage-test-secret-12345"
    CLOUDINARY_CLOUD_NAME = "test-cloud"
    CLOUDINARY_API_KEY = "test-key"
    CLOUDINARY_API_SECRET = "test-secret"
    CLOUDINARY_URL = ""


class ImageStorageTests(unittest.TestCase):
    image_url = "https://res.cloudinary.com/test-cloud/image/upload/v1/hero.png"
    png = base64.b64decode("iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAQAAAC1HAwCAAAAC0lEQVR42mP8/x8AAwMCAO+aX1cAAAAASUVORK5CYII=")

    def setUp(self):
        self.app = create_app(TestConfig)
        self.context = self.app.app_context()
        self.context.push()
        db.create_all()
        user = User(name="Admin", email="admin@example.test", password_hash="unused", role="admin")
        db.session.add(user)
        db.session.commit()
        token = create_access_token(identity=str(user.id), additional_claims={"token_version": 0})
        self.headers = {"Authorization": "Bearer " + token}
        self.client = self.app.test_client()
        self.upload = patch("app.services.image_storage_service.uploader.upload", return_value={
            "secure_url": self.image_url, "public_id": "hero",
        })
        self.provider = self.upload.start()

    def tearDown(self):
        self.upload.stop()
        db.session.remove()
        db.drop_all()
        self.context.pop()

    def upload_request(self, data=None):
        return self.client.post("/api/v1/products/upload-image", headers=self.headers,
                                data={"image": (BytesIO(self.png if data is None else data), "hero.png", "image/png")})

    def test_maximum_size_upload_can_be_used_through_product_crud(self):
        size = self.app.config["PRODUCT_IMAGE_MAX_BYTES"]
        # The storage mock accepts PNG-signature bytes without decoding the image.
        data = self.png.ljust(size, b"\0")
        upload = self.upload_request(data)
        self.assertEqual(upload.status_code, 201)
        self.assertEqual(self.upload_request(data + b"\0").get_json()["error_code"], "image_too_large")
        self.provider.assert_called_once()

        endpoint = "/api/v1/products"
        slug = "uploaded-shirt"
        photos = [{"url": upload.get_json()["image_url"], "label": "Front"}]
        created = self.client.post(endpoint, headers=self.headers, json={
            "slug": slug, "name": "Uploaded shirt", "price": 4500,
            "category": "Men", "sizes": ["M"], "images": photos,
        })
        self.assertEqual(created.status_code, 201)
        product = created.get_json()["product"]
        self.assertEqual(self.client.get(f"{endpoint}/{slug}").get_json()["product"]["images"], photos)
        edited = self.client.patch(f"{endpoint}/{product['id']}", headers=self.headers, json={"price": 4900})
        self.assertEqual(edited.status_code, 200)
        self.assertEqual(edited.get_json()["product"]["price"], 4900)
        self.assertEqual(edited.get_json()["product"]["images"], photos)
        self.assertEqual(self.client.delete(f"{endpoint}/{product['id']}", headers=self.headers).status_code, 200)
        self.assertEqual(self.client.get(f"{endpoint}/{slug}").status_code, 404)

    def test_separate_credentials_are_trimmed_and_passed_per_upload(self):
        self.app.config["CLOUDINARY_API_KEY"] = "  test-key\n"
        self.assertEqual(upload_product_image(self.png, "hero.png")["image_url"], self.image_url)
        options = self.provider.call_args.kwargs
        self.assertEqual(options["api_key"], "test-key")
        self.assertEqual(options["api_secret"], "test-secret")
        self.assertEqual(options["cloud_name"], "test-cloud")

    def test_cloudinary_url_works_without_separate_variables(self):
        self.app.config.update(CLOUDINARY_CLOUD_NAME="", CLOUDINARY_API_KEY="", CLOUDINARY_API_SECRET="",
                               CLOUDINARY_URL=" cloudinary://url-key:url%2Fsecret@url-cloud\n")
        upload_product_image(self.png, "hero.png")
        options = self.provider.call_args.kwargs
        self.assertEqual(options["cloud_name"], "url-cloud")
        self.assertEqual(options["api_key"], "url-key")
        self.assertEqual(options["api_secret"], "url/secret")

    def test_partial_separate_variables_do_not_override_complete_url(self):
        self.app.config.update(CLOUDINARY_API_SECRET="", CLOUDINARY_URL="cloudinary://url-key:url-secret@url-cloud")
        upload_product_image(self.png, "hero.png")
        self.assertEqual(self.provider.call_args.kwargs["api_key"], "url-key")

    def test_complete_separate_values_take_precedence(self):
        self.app.config["CLOUDINARY_URL"] = "cloudinary://url-key:url-secret@url-cloud"
        upload_product_image(self.png, "hero.png")
        self.assertEqual(self.provider.call_args.kwargs["cloud_name"], "test-cloud")

    def test_missing_configuration_fails_without_calling_provider(self):
        self.app.config["CLOUDINARY_API_SECRET"] = " \n"
        response = self.upload_request()
        self.assertEqual(response.status_code, 503)
        message = response.get_json()["error"]
        self.assertIn("CLOUDINARY_API_SECRET", message)
        self.assertIn("Railway backend", message)
        self.assertNotIn("test-key", message)
        self.provider.assert_not_called()

    def test_invalid_url_never_leaks_credentials(self):
        self.app.config.update(CLOUDINARY_API_SECRET="", CLOUDINARY_URL="https://key:private-secret@cloud")
        with self.assertRaises(ImageStorageNotConfigured) as caught:
            upload_product_image(self.png, "hero.png")
        self.assertNotIn("private-secret", str(caught.exception))
        self.provider.assert_not_called()

    def test_rejected_credentials_report_configuration_error(self):
        self.provider.side_effect = AuthorizationRequired("sensitive-provider-message")
        response = self.upload_request()
        self.assertEqual(response.status_code, 503)
        self.assertEqual(response.get_json()["error_code"], "image_storage_authentication_failed")
        self.assertNotIn("sensitive-provider-message", response.get_json()["error"])

    def test_upload_then_publish_updates_public_homepage_settings(self):
        response = self.upload_request()
        self.assertEqual(response.status_code, 201)
        response = self.client.put("/api/v1/admin/storefront-settings/hero-image", headers=self.headers,
                                   json={"image_url": response.get_json()["image_url"], "operation_id": str(uuid4())})
        self.assertEqual(response.status_code, 200)
        self.assertEqual(self.client.get("/api/v1/storefront/settings").get_json()["hero_image_url"], self.image_url)

    def test_upload_failure_preserves_current_homepage_image(self):
        self.client.put("/api/v1/admin/storefront-settings/hero-image", headers=self.headers,
                        json={"image_url": self.image_url, "operation_id": str(uuid4())})
        self.app.config["CLOUDINARY_API_SECRET"] = ""
        self.assertEqual(self.upload_request().status_code, 503)
        self.assertEqual(self.client.get("/api/v1/storefront/settings").get_json()["hero_image_url"], self.image_url)


if __name__ == "__main__":
    unittest.main()
