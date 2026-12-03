import unittest
from unittest.mock import patch
from uuid import uuid4

from flask_jwt_extended import create_access_token
from sqlalchemy.exc import SQLAlchemyError

from app import create_app
from app.config import Config
from app.extensions import db
from app.models.user import User


class TestConfig(Config):
    TESTING = True
    SQLALCHEMY_DATABASE_URI = "sqlite://"
    SQLALCHEMY_ENGINE_OPTIONS = {}
    AUTO_CREATE_TABLES = False
    JWT_SECRET_KEY = "isolated-homepage-image-test-secret-12345"


class HeroImageCancellationTests(unittest.TestCase):
    image = "https://res.cloudinary.com/test/image/upload/new.jpg"
    previous_image = "https://res.cloudinary.com/test/image/upload/previous.jpg"
    endpoint = "/api/v1/admin/storefront-settings/hero-image"

    def setUp(self):
        self.app = create_app(TestConfig)
        self.context = self.app.app_context()
        self.context.push()
        db.create_all()
        self.headers = {}
        for role in ("admin", "customer"):
            user = User(name=role, email=f"{role}@example.test", password_hash="unused", role=role)
            db.session.add(user)
            db.session.commit()
            token = create_access_token(identity=str(user.id), additional_claims={"token_version": 0})
            self.headers[role] = {"Authorization": "Bearer " + token}
        self.client = self.app.test_client()

    def tearDown(self):
        db.session.remove()
        db.drop_all()
        self.context.pop()

    def publish(self, operation_id, image=None):
        return self.client.put(self.endpoint, json={
            "image_url": image or self.image, "operation_id": operation_id,
        }, headers=self.headers["admin"])

    def cancel(self, operation_id):
        return self.client.post(self.endpoint + "/cancel", json={
            "operation_id": operation_id,
        }, headers=self.headers["admin"])

    def current_image(self):
        return self.client.get("/api/v1/storefront/settings").get_json()["hero_image_url"]

    def test_cancel_before_publish_blocks_late_save_and_retries(self):
        operation_id = str(uuid4())
        self.assertEqual(self.cancel(operation_id).status_code, 200)
        self.assertEqual(self.publish(operation_id).status_code, 409)
        self.assertEqual(self.publish(operation_id).status_code, 409)
        self.assertIsNone(self.current_image())

    def test_cancel_after_save_restores_previous_image(self):
        self.publish(str(uuid4()), self.previous_image)
        operation_id = str(uuid4())
        self.assertEqual(self.publish(operation_id).status_code, 200)
        self.assertEqual(self.current_image(), self.image)
        response = self.cancel(operation_id)
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.get_json(), {"cancelled": True, "hero_image_url": self.previous_image})
        self.assertEqual(self.current_image(), self.previous_image)

    def test_cancel_first_image_restores_default(self):
        operation_id = str(uuid4())
        self.publish(operation_id)
        self.cancel(operation_id)
        self.assertIsNone(self.current_image())

    def test_repeated_cancel_is_safe_and_new_image_can_be_published(self):
        operation_id = str(uuid4())
        self.publish(operation_id)
        self.cancel(operation_id)
        self.assertEqual(self.cancel(operation_id).status_code, 200)
        self.assertEqual(self.publish(str(uuid4()), self.previous_image).status_code, 200)
        self.assertEqual(self.current_image(), self.previous_image)

    def test_cancel_old_request_preserves_newer_publish(self):
        old_id = str(uuid4())
        self.publish(old_id)
        self.publish(str(uuid4()), self.previous_image)
        self.cancel(old_id)
        self.assertEqual(self.current_image(), self.previous_image)

    def test_restore_skips_other_cancelled_changes(self):
        first_id, second_id = str(uuid4()), str(uuid4())
        self.publish(first_id)
        self.publish(second_id, self.previous_image)
        self.cancel(first_id)
        self.cancel(second_id)
        self.assertIsNone(self.current_image())

    def test_repeated_publish_does_not_replace_original_rollback_image(self):
        self.publish(str(uuid4()), self.previous_image)
        operation_id = str(uuid4())
        self.publish(operation_id)
        self.assertEqual(self.publish(operation_id).status_code, 200)
        self.assertEqual(self.publish(operation_id, self.previous_image).status_code, 409)
        self.cancel(operation_id)
        self.assertEqual(self.current_image(), self.previous_image)

    def test_legacy_publish_without_operation_id_still_works(self):
        response = self.client.put(self.endpoint, json={"image_url": self.image}, headers=self.headers["admin"])
        self.assertEqual(response.status_code, 200)
        self.assertEqual(self.current_image(), self.image)

    def test_cancel_requires_admin_and_valid_id(self):
        payload = {"operation_id": str(uuid4())}
        self.assertEqual(self.client.post(self.endpoint + "/cancel", json=payload).status_code, 401)
        self.assertEqual(self.client.post(self.endpoint + "/cancel", json=payload, headers=self.headers["customer"]).status_code, 403)
        for operation_id in (None, "invalid", 123):
            self.assertEqual(self.cancel(operation_id).status_code, 400)

    def test_failed_cancel_does_not_claim_success_or_partially_restore(self):
        operation_id = str(uuid4())
        self.publish(operation_id)
        with patch.object(db.session, "commit", side_effect=SQLAlchemyError("unavailable")):
            self.assertEqual(self.cancel(operation_id).status_code, 500)
        self.assertEqual(self.current_image(), self.image)
        self.assertEqual(self.cancel(operation_id).status_code, 200)
        self.assertIsNone(self.current_image())


if __name__ == "__main__":
    unittest.main()
