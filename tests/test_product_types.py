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
from app.controllers.product_controller import WOMEN_PRODUCT_TYPES
from app.extensions import db
from app.models.product import Product
from app.models.user import User


class TestConfig(Config):
    TESTING = True
    SQLALCHEMY_DATABASE_URI = "sqlite://"
    SQLALCHEMY_ENGINE_OPTIONS = {}
    AUTO_CREATE_TABLES = False
    JWT_SECRET_KEY = "isolated-product-type-test-secret-12345"


class ProductTypeTests(unittest.TestCase):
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
        return {"slug": "piece-" + uuid4().hex, "name": "Everyday piece", "category": "Women",
                "productType": "Saree", "price": 4900, "image": "https://example.test/photo.webp", **changes}

    def create(self, **changes):
        return self.client.post("/api/v1/products", json=self.payload(**changes), headers=self.headers["admin"])

    def test_all_nine_types_persist_in_public_list_and_detail(self):
        for product_type in WOMEN_PRODUCT_TYPES:
            with self.subTest(product_type=product_type):
                response = self.create(productType=product_type)
                self.assertEqual(response.status_code, 201)
                product = response.get_json()["product"]
                self.assertEqual(product["productType"], product_type)
                public = self.client.get("/api/v1/products/" + product["slug"]).get_json()["product"]
                self.assertEqual(public["productType"], product_type)
        self.assertEqual(len(self.client.get("/api/v1/products").get_json()["products"]), 9)

    def test_missing_empty_or_invalid_womens_type_is_rejected(self):
        missing = self.payload()
        missing.pop("productType")
        self.assertEqual(self.client.post("/api/v1/products", json=missing, headers=self.headers["admin"]).status_code, 400)
        for value in (None, "", " ", "Shoes", 1, [], {"type": "Saree"}):
            with self.subTest(value=value):
                response = self.create(productType=value)
                self.assertEqual(response.status_code, 400)
                self.assertEqual(response.get_json()["error_code"], "invalid_input")

    def test_type_is_normalized_and_combines_with_category_and_search(self):
        saree = self.create(productType="  saree  ", name="Silk evening saree").get_json()["product"]
        self.create(productType="Top", name="Cotton top")
        response = self.client.get("/api/v1/products", query_string={"category": "Women", "productType": "SAREE", "q": "silk"})
        self.assertEqual(response.status_code, 200)
        self.assertEqual([product["id"] for product in response.get_json()["products"]], [saree["id"]])
        self.assertEqual(saree["productType"], "Saree")
        for query in ({"productType": "Shoes"}, {"category": "Men", "productType": "Saree"}):
            self.assertEqual(self.client.get("/api/v1/products", query_string=query).status_code, 400)

    def test_mens_type_persists_and_filters_within_the_category(self):
        response = self.create(category="Men", productType=" t-SHIRT ")
        self.assertEqual(response.status_code, 201)
        tee = response.get_json()["product"]
        self.assertEqual(tee["productType"], "T-shirt")
        self.create(category="Men", productType="Shirt")
        self.create(category="Women", productType="T-shirt")
        listing = self.client.get("/api/v1/products?category=Men&productType=T-shirt")
        self.assertEqual([item["id"] for item in listing.get_json()["products"]], [tee["id"]])

    def test_editing_the_type_changes_the_public_filter(self):
        product = self.create().get_json()["product"]
        response = self.client.patch("/api/v1/products/" + product["id"], json={"productType": "Blouses"}, headers=self.headers["admin"])
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.get_json()["product"]["productType"], "Blouses")
        self.assertEqual(len(self.client.get("/api/v1/products?productType=Saree").get_json()["products"]), 0)
        self.assertEqual(len(self.client.get("/api/v1/products?productType=Blouses").get_json()["products"]), 1)

    def test_non_womens_products_cannot_keep_a_womens_type(self):
        self.assertEqual(self.create(category="Men").status_code, 400)
        product = self.create().get_json()["product"]
        response = self.client.patch("/api/v1/products/" + product["id"], json={"category": "Men"}, headers=self.headers["admin"])
        self.assertEqual(response.status_code, 200)
        self.assertIsNone(response.get_json()["product"]["productType"])
        self.assertEqual(self.create(category="Kids", productType=None).status_code, 201)

    def test_moving_a_product_to_women_requires_a_type(self):
        product = self.create(category="Men", productType=None).get_json()["product"]
        endpoint = "/api/v1/products/" + product["id"]
        self.assertEqual(self.client.patch(endpoint, json={"category": "Women"}, headers=self.headers["admin"]).status_code, 400)
        self.assertEqual(self.client.patch(endpoint, json={"category": "Women", "productType": "Jeans"}, headers=self.headers["admin"]).status_code, 200)

    def test_legacy_unclassified_products_remain_visible_and_support_partial_edits(self):
        legacy = Product(id="legacy", slug="legacy", name="Legacy piece", category="Women", price=100, image="https://example.test/legacy.jpg")
        db.session.add(legacy)
        db.session.commit()
        self.assertIsNone(self.client.get("/api/v1/products/legacy").get_json()["product"]["productType"])
        self.assertEqual(len(self.client.get("/api/v1/products?category=Women").get_json()["products"]), 1)
        response = self.client.patch("/api/v1/products/legacy", json={"price": 200}, headers=self.headers["admin"])
        self.assertEqual(response.status_code, 200)
        self.assertIsNone(response.get_json()["product"]["productType"])

    def test_product_writes_still_require_admin_access(self):
        product = self.create().get_json()["product"]
        for headers, expected in (({}, 401), (self.headers["customer"], 403)):
            self.assertEqual(self.client.post("/api/v1/products", json=self.payload(), headers=headers).status_code, expected)
            self.assertEqual(self.client.patch("/api/v1/products/" + product["id"], json={"productType": "Top"}, headers=headers).status_code, expected)

    def test_malformed_category_is_a_validation_error(self):
        for category in ([], {}, None):
            self.assertEqual(self.create(category=category).status_code, 400)


class ProductTypeMigrationTests(unittest.TestCase):
    def test_upgrade_preserves_existing_products_and_downgrade_removes_only_the_new_field(self):
        path = Path(__file__).parents[1] / "migrations/versions/0007_product_type.py"
        spec = importlib.util.spec_from_file_location("product_type_migration", path)
        migration = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(migration)
        engine = sa.create_engine("sqlite://")
        try:
            with engine.begin() as connection:
                connection.execute(sa.text("CREATE TABLE products (id VARCHAR(80) PRIMARY KEY, category VARCHAR(40), name VARCHAR(160))"))
                connection.execute(sa.text("INSERT INTO products VALUES ('legacy', 'Women', 'Legacy saree')"))
                with Operations.context(MigrationContext.configure(connection)):
                    migration.upgrade()
                    row = connection.execute(sa.text("SELECT name, product_type FROM products WHERE id='legacy'")).one()
                    self.assertEqual(row.name, "Legacy saree")
                    self.assertIsNone(row.product_type)
                    self.assertIn("ix_products_category_type", [index["name"] for index in sa.inspect(connection).get_indexes("products")])
                    migration.downgrade()
                    self.assertEqual(connection.execute(sa.text("SELECT name FROM products WHERE id='legacy'")).scalar_one(), "Legacy saree")
                    self.assertNotIn("product_type", [column["name"] for column in sa.inspect(connection).get_columns("products")])
        finally:
            engine.dispose()


if __name__ == "__main__":
    unittest.main()
