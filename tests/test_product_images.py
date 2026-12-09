import importlib.util
from pathlib import Path
import unittest
from uuid import uuid4

from alembic.migration import MigrationContext
from alembic.operations import Operations
from flask_jwt_extended import create_access_token
import sqlalchemy as sa

from app import create_app
from app.config import Config
from app.extensions import db
from app.models.product import Product
from app.models.user import User


class TestConfig(Config):
    TESTING = True
    SQLALCHEMY_DATABASE_URI = "sqlite://"
    SQLALCHEMY_ENGINE_OPTIONS = {}
    AUTO_CREATE_TABLES = False
    JWT_SECRET_KEY = "isolated-product-gallery-test-secret-12345"


class ProductGalleryTests(unittest.TestCase):
    photos = [{"url": f"https://example.test/{view}.webp", "label": view.title()} for view in ("front", "back", "left", "right")]

    def setUp(self):
        self.app = create_app(TestConfig)
        self.context = self.app.app_context()
        self.context.push()
        db.create_all()
        self.headers = {}
        for role in ("admin", "customer"):
            user = User(name=role, email=f"{role}@example.test", password_hash="unused", role=role)
            db.session.add(user)
            db.session.flush()
            token = create_access_token(identity=str(user.id), additional_claims={"token_version": 0})
            self.headers[role] = {"Authorization": "Bearer " + token}
        db.session.commit()
        self.client = self.app.test_client()

    def tearDown(self):
        db.session.remove()
        db.drop_all()
        self.context.pop()

    def payload(self, **changes):
        return {"slug": "piece-" + uuid4().hex, "name": "Everyday shirt", "category": "Men", "price": 4900, "images": self.photos, **changes}

    def create(self, **changes):
        return self.client.post("/api/v1/products", json=self.payload(**changes), headers=self.headers["admin"])

    def test_blank_and_missing_slugs_generate_distinct_urls_for_the_same_name(self):
        name = "பட்டு சேலை"
        payload = self.payload(name=name)
        del payload["slug"]
        first = self.client.post("/api/v1/products", json=payload, headers=self.headers["admin"])
        second = self.create(name=name, slug="")
        self.assertEqual(first.status_code, 201)
        self.assertEqual(second.status_code, 201)
        first_product = first.get_json()["product"]
        second_product = second.get_json()["product"]
        self.assertEqual(first_product["slug"], "பட்டு-சேலை")
        self.assertTrue(second_product["slug"].startswith("பட்டு-சேலை-"))
        for saved in (first_product, second_product):
            detail = self.client.get("/api/v1/products/" + saved["slug"])
            self.assertEqual(detail.get_json()["product"]["id"], saved["id"])
        rejection = self.create(name="Different item", slug=first_product["slug"])
        self.assertEqual(rejection.status_code, 409)
        self.assertEqual(rejection.get_json()["error_code"], "slug_exists")

    def test_automatic_slug_collisions_keep_the_slug_within_column_length(self):
        name = "A" * 160
        first = self.create(name=name, slug="")
        second = self.create(name=name, slug="")
        self.assertEqual(first.status_code, 201)
        self.assertEqual(second.status_code, 201)
        first_slug = first.get_json()["product"]["slug"]
        second_slug = second.get_json()["product"]["slug"]
        self.assertEqual(len(first_slug), 160)
        self.assertEqual(len(second_slug), 160)
        self.assertNotEqual(first_slug, second_slug)

    def test_all_views_persist_in_order_and_the_first_is_the_cover(self):
        response = self.create()
        self.assertEqual(response.status_code, 201)
        saved = response.get_json()["product"]
        self.assertEqual(saved["image"], self.photos[0]["url"])
        self.assertEqual(saved["images"], self.photos)
        db.session.expire_all()
        detail = self.client.get("/api/v1/products/" + saved["slug"]).get_json()["product"]
        listing = self.client.get("/api/v1/products").get_json()["products"][0]
        self.assertEqual(detail["images"], self.photos)
        self.assertEqual(listing["images"], self.photos)

    def test_reordering_removing_and_relabelling_views_updates_the_cover(self):
        product = self.create().get_json()["product"]
        images = [{**self.photos[1], "label": "Back detail"}, self.photos[0]]
        response = self.client.patch("/api/v1/products/" + product["id"], json={"images": images}, headers=self.headers["admin"])
        self.assertEqual(response.status_code, 200)
        saved = response.get_json()["product"]
        self.assertEqual(saved["images"], images)
        self.assertEqual(saved["image"], self.photos[1]["url"])
        response = self.client.patch("/api/v1/products/" + product["id"], json={"price": 5000}, headers=self.headers["admin"])
        self.assertEqual(response.get_json()["product"]["images"], images)

    def test_old_products_and_legacy_creates_expose_a_single_photo_gallery(self):
        legacy = Product(id="legacy", slug="legacy", name="Legacy piece", category="Men", price=100, image="https://example.test/legacy.jpg")
        db.session.add(legacy)
        db.session.commit()
        expected = [{"url": legacy.image, "label": "Product view"}]
        self.assertEqual(self.client.get("/api/v1/products/legacy").get_json()["product"]["images"], expected)
        payload = self.payload(image=legacy.image)
        payload.pop("images")
        response = self.client.post("/api/v1/products", json=payload, headers=self.headers["admin"])
        self.assertEqual(response.status_code, 201)
        self.assertEqual(response.get_json()["product"]["images"], expected)

    def test_legacy_cover_edits_preserve_the_other_gallery_photos(self):
        product = self.create().get_json()["product"]
        endpoint = "/api/v1/products/" + product["id"]
        response = self.client.patch(endpoint, json={"image": self.photos[2]["url"]}, headers=self.headers["admin"])
        saved = response.get_json()["product"]
        self.assertEqual(saved["images"], [self.photos[2], self.photos[0], self.photos[1], self.photos[3]])
        response = self.client.patch(endpoint, json={"image": "https://example.test/new.webp"}, headers=self.headers["admin"])
        self.assertEqual(response.get_json()["product"]["images"][1:], saved["images"][1:])

    def test_gallery_validates_capacity_duplicates_urls_labels_and_cover_consistency(self):
        invalid = [None, {}, [], self.photos * 3, [self.photos[0], self.photos[0]], ["https://example.test/a.webp"],
                   [{"url": "javascript:alert(1)", "label": "Front"}], [{"url": "https://", "label": "Front"}],
                   [{"url": "https://example.test/a.webp", "label": " "}], [{"url": "https://example.test/a.webp", "label": "x" * 81}],
                   [{"url": "https://example.test/a.webp", "label": None}], [{"url": "https://example.test/a.webp", "extra": True}],
                   [{"url": "https://private:secret@example.test/a.webp", "label": "Front"}]]
        for images in invalid:
            with self.subTest(images=images):
                response = self.create(images=images)
                self.assertEqual(response.status_code, 400)
                self.assertEqual(response.get_json()["error_code"], "invalid_input")
        self.assertEqual(self.create(image=self.photos[1]["url"]).status_code, 400)
        self.assertEqual(self.create(image=self.photos[0]["url"]).status_code, 201)
        ten = [{"url": f"https://example.test/{index}.webp", "label": f"View {index}"} for index in range(10)]
        self.assertEqual(self.create(images=ten).status_code, 201)

    def test_invalid_gallery_edit_leaves_existing_photos_unchanged(self):
        product = self.create().get_json()["product"]
        endpoint = "/api/v1/products/" + product["id"]
        self.assertEqual(self.client.patch(endpoint, json={"images": []}, headers=self.headers["admin"]).status_code, 400)
        self.assertEqual(self.client.get("/api/v1/products/" + product["slug"]).get_json()["product"]["images"], self.photos)

    def test_gallery_writes_remain_admin_only(self):
        product = self.create().get_json()["product"]
        for headers, expected in (({}, 401), (self.headers["customer"], 403)):
            self.assertEqual(self.client.post("/api/v1/products", json=self.payload(), headers=headers).status_code, expected)
            self.assertEqual(self.client.patch("/api/v1/products/" + product["id"], json={"images": self.photos[:2]}, headers=headers).status_code, expected)


class ProductGalleryMigrationTests(unittest.TestCase):
    def test_upgrade_and_downgrade_preserve_the_existing_cover(self):
        path = Path(__file__).parents[1] / "migrations/versions/0008_product_images.py"
        spec = importlib.util.spec_from_file_location("product_gallery_migration", path)
        migration = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(migration)
        engine = sa.create_engine("sqlite://")
        try:
            with engine.begin() as connection:
                connection.execute(sa.text("CREATE TABLE products (id VARCHAR(80) PRIMARY KEY, image VARCHAR(2048))"))
                connection.execute(sa.text("INSERT INTO products VALUES ('legacy', 'https://example.test/legacy.webp')"))
                with Operations.context(MigrationContext.configure(connection)):
                    migration.upgrade()
                    row = connection.execute(sa.text("SELECT image, images FROM products WHERE id='legacy'")).one()
                    self.assertEqual(row.image, "https://example.test/legacy.webp")
                    self.assertIsNone(row.images)
                    migration.downgrade()
                    self.assertEqual(connection.execute(sa.text("SELECT image FROM products WHERE id='legacy'")).scalar_one(), "https://example.test/legacy.webp")
                    self.assertNotIn("images", [column["name"] for column in sa.inspect(connection).get_columns("products")])
        finally:
            engine.dispose()


if __name__ == "__main__":
    unittest.main()
