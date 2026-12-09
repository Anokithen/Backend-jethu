"""Isolated customer/admin journeys and regression checks; no live data or email."""
from datetime import timedelta
import importlib.util
from pathlib import Path
from unittest import TestCase
from unittest.mock import patch

from alembic.migration import MigrationContext
from alembic.operations import Operations
from flask_jwt_extended import create_access_token
from sqlalchemy import create_engine, inspect, text
from sqlalchemy.engine import make_url
from sqlalchemy.exc import IntegrityError
from werkzeug.security import generate_password_hash

from app import create_app
from app.config import Config
from app.extensions import db
from app.models.user import User
from app.models.user_activity import StoreOrder


class TestConfig(Config):
    TESTING = True
    SQLALCHEMY_DATABASE_URI = "sqlite://"
    SQLALCHEMY_ENGINE_OPTIONS = {}
    AUTO_CREATE_TABLES = False
    JWT_SECRET_KEY = "isolated-complete-store-qa-secret-12345"
    FRONTEND_ORIGINS = ["https://shop.example.test"]


class StoreQATests(TestCase):
    def setUp(self):
        self.app = create_app(TestConfig)
        self.context = self.app.app_context()
        self.context.push()
        db.create_all()
        self.client = self.app.test_client()
        self.admin = User(name="QA Admin", email="admin@example.test", password_hash=generate_password_hash("Test-password-123"), role="admin")
        db.session.add(self.admin)
        db.session.commit()
        self.admin_headers = self.headers(self.admin)
        response = self.client.post("/api/v1/auth/register", json=self.credentials())
        self.assertEqual(response.status_code, 201)
        self.customer_headers = {"Authorization": "Bearer " + response.json["access_token"]}
        self.customer_id = response.json["user"]["id"]
        self.product = self.client.post("/api/v1/products", headers=self.admin_headers, json={
            "slug": "qa-saree", "name": "QA Saree", "category": "Women", "productType": "Saree",
            "price": 4900, "sizes": ["S", "M"], "image": "https://example.test/photo.webp",
        }).json["product"]

    def tearDown(self):
        db.session.remove()
        db.drop_all()
        self.context.pop()

    def credentials(self, **changes):
        return {"name": "QA Customer", "email": "customer@example.test", "phone": "+94 77 123 4567", "password": "Test-password-123", **changes}

    def headers(self, user, **changes):
        return {"Authorization": "Bearer " + create_access_token(identity=str(user.id), additional_claims={"token_version": user.token_version}, **changes)}

    def order(self, **changes):
        return self.client.post("/api/v1/auth/orders", headers=self.customer_headers, json={"lines": [{"id": self.product["id"], "size": "S", "quantity": 2, "price": 1, "name": "Spoofed", **changes}]})

    def test_registration_login_and_database_role_authorization(self):
        self.assertEqual(self.client.post("/api/v1/auth/register", json=self.credentials()).status_code, 409)
        signup = self.client.post("/api/v1/auth/register", json=self.credentials(email="second@example.test", role="admin"))
        self.assertEqual(signup.json["user"]["role"], "customer")
        login = self.client.post("/api/v1/auth/login", json=self.credentials(email=" CUSTOMER@example.test "))
        self.assertEqual(login.status_code, 200)
        self.assertNotIn("password_hash", login.json["user"])
        self.assertEqual(self.client.get("/api/v1/auth/admin/users", headers=self.customer_headers).status_code, 403)
        self.assertEqual(self.client.get("/api/v1/auth/admin/users").status_code, 401)
        self.assertEqual(self.client.get("/api/v1/auth/admin/users", headers=self.admin_headers).status_code, 200)
        self.assertEqual(self.client.post("/api/v1/auth/login", json=self.credentials(password="wrong-password")).status_code, 401)

    def test_invalid_registration_inputs_return_400(self):
        for changes in ({"email": "@"}, {"email": "name@@example.test"}, {"email": "a b@example.test"}, {"email": "name@"}, {"phone": "077+1234567"}, {"phone": "(------)"}, {"name": " "}, {"password": "short"}):
            with self.subTest(changes=changes):
                self.assertEqual(self.client.post("/api/v1/auth/register", json=self.credentials(**changes)).status_code, 400)

    def test_admin_product_crud_and_public_visibility(self):
        path = "/api/v1/products/" + self.product["id"]
        self.assertEqual(self.client.get("/api/v1/products/qa-saree").json["product"]["id"], self.product["id"])
        self.assertEqual(self.client.patch(path, headers=self.customer_headers, json={"price": 1}).status_code, 403)
        changed = self.client.patch(path, headers=self.admin_headers, json={"price": 5500, "createdAt": "2099-01-01"})
        self.assertEqual(changed.status_code, 200)
        self.assertEqual(changed.json["product"]["createdAt"], self.product["createdAt"])
        self.assertTrue(changed.json["product"]["createdAt"].endswith("+00:00"))
        self.assertEqual(self.client.get("/api/v1/products/qa-saree").json["product"]["price"], 5500)
        self.assertEqual(self.client.delete(path, headers=self.admin_headers).status_code, 200)
        self.assertEqual(self.client.get("/api/v1/products/qa-saree").status_code, 404)

    def test_invalid_slugs_and_oversized_prices_do_not_reach_database(self):
        for changes in ({"slug": "bad/path"}, {"slug": "bad\\path"}, {"slug": "bad\npath"}, {"slug": "."}, {"slug": ".."}, {"color": "#zzzzzz"}, {"price": 2**63}):
            self.assertEqual(self.client.patch("/api/v1/products/" + self.product["id"], headers=self.admin_headers, json=changes).status_code, 400)

    def test_orders_use_current_product_price_and_trusted_snapshot(self):
        response = self.order()
        self.assertEqual(response.status_code, 201)
        self.assertEqual(response.json["order"]["total"], 9800)
        self.assertEqual(response.json["order"]["lines"][0]["name"], "QA Saree")
        self.assertTrue(response.json["order"]["created"].endswith("+00:00"))
        self.assertEqual(len(self.client.get("/api/v1/auth/orders", headers=self.customer_headers).json["orders"]), 1)
        self.assertEqual(len(self.client.get("/api/v1/auth/orders", headers=self.admin_headers).json["orders"]), 0)

    def test_admin_can_create_change_and_remove_discounts(self):
        self.assertEqual(self.product["discountPercent"], 0)
        response = self.client.post("/api/v1/products", headers=self.admin_headers, json={
            "name": "Discounted QA Shirt", "category": "Men", "price": 999,
            "image": "https://example.test/shirt.webp", "discountPercent": 50,
        })
        self.assertEqual(response.status_code, 201)
        product = response.json["product"]
        path = "/api/v1/products/" + product["id"]
        public = self.client.get("/api/v1/products/" + product["slug"]).json["product"]
        self.assertEqual((public["price"], public["discountPercent"]), (999, 50))
        self.assertEqual(self.client.patch(path, headers=self.customer_headers, json={"discountPercent": 100}).status_code, 403)
        for invalid in (True, -1, 101, 2.5, "15", None):
            with self.subTest(invalid=invalid):
                response = self.client.patch(path, headers=self.admin_headers, json={"discountPercent": invalid})
                self.assertEqual(response.status_code, 400)
        self.assertEqual(self.client.patch(path, headers=self.admin_headers, json={"price": 1000}).json["product"]["discountPercent"], 50)
        self.assertEqual(self.client.patch(path, headers=self.admin_headers, json={"discountPercent": 0}).json["product"]["discountPercent"], 0)

    def test_checkout_uses_rounded_discounted_prices_and_preserves_order_history(self):
        path = "/api/v1/products/" + self.product["id"]
        self.client.patch(path, headers=self.admin_headers, json={"price": 999, "discountPercent": 50})
        response = self.order(expectedPrice=999)
        self.assertEqual(response.status_code, 409)
        self.assertEqual(response.json["error_code"], "order_price_changed")
        self.assertEqual(StoreOrder.query.count(), 0)
        response = self.order(expectedPrice=500, price=1)
        self.assertEqual(response.status_code, 201)
        order = response.json["order"]
        self.assertEqual((order["lines"][0]["price"], order["total"]), (500, 1000))
        self.client.patch(path, headers=self.admin_headers, json={"discountPercent": 100})
        self.assertEqual(self.order(expectedPrice=0).json["order"]["total"], 0)
        self.client.patch(path, headers=self.admin_headers, json={"discountPercent": 0})
        self.assertEqual(self.order().json["order"]["total"], 1998)
        orders = self.client.get("/api/v1/auth/orders", headers=self.customer_headers).json["orders"]
        self.assertEqual(next(item for item in orders if item["id"] == order["id"]), order)

    def test_invalid_sizes_deleted_products_and_non_integer_quantities_are_rejected(self):
        for changes in ({"quantity": True}, {"quantity": 1.5}, {"quantity": "2"}, {"quantity": 100}, {"quantity": 0}, {"size": "XL"}, {"size": None}, {"id": "missing"}):
            with self.subTest(changes=changes):
                self.assertEqual(self.order(**changes).status_code, 400)
        self.assertEqual(StoreOrder.query.count(), 0)

    def test_order_limits_empty_orders_and_disabled_checkout(self):
        line = {"id": self.product["id"], "size": "S", "quantity": 60}
        for lines in ([], None, [line, line], [line] * 101):
            self.assertEqual(self.client.post("/api/v1/auth/orders", headers=self.customer_headers, json={"lines": lines}).status_code, 400)
        self.client.put("/api/v1/admin/storefront-settings/prices-checkout", headers=self.admin_headers, json={"enabled": False})
        self.assertEqual(self.order().status_code, 403)
        self.assertFalse(self.client.get("/api/v1/storefront/settings").json["prices_checkout_enabled"])

    def test_duplicate_wishlist_ids_are_deduplicated_without_a_500(self):
        response = self.client.put("/api/v1/auth/wishlist", headers=self.customer_headers, json={"items": [self.product, self.product]})
        self.assertEqual(response.status_code, 200)
        self.assertEqual(len(response.json["items"]), 1)
        self.assertEqual(len(self.client.get("/api/v1/auth/wishlist", headers=self.customer_headers).json["items"]), 1)
        self.assertEqual(self.client.get("/api/v1/auth/wishlist", headers=self.admin_headers).json["items"], [])
        for invalid in ({"id": True}, {"id": ""}, {"id": "a" * 81}):
            self.assertEqual(self.client.put("/api/v1/auth/wishlist", headers=self.customer_headers, json={"items": [invalid]}).status_code, 400)

    def test_suspension_revokes_sessions_and_cannot_ban_admin(self):
        path = f"/api/v1/auth/admin/users/{self.customer_id}/ban"
        self.assertEqual(self.client.patch(path, headers=self.admin_headers, json={"is_banned": True}).status_code, 200)
        self.assertEqual(self.client.get("/api/v1/auth/me", headers=self.customer_headers).status_code, 401)
        self.assertEqual(self.client.post("/api/v1/auth/login", json=self.credentials()).status_code, 403)
        self.assertEqual(self.client.patch(f"/api/v1/auth/admin/users/{self.admin.id}/ban", headers=self.admin_headers, json={"is_banned": True}).status_code, 403)

    def test_password_reset_invalidates_old_token_and_code_cannot_be_reused(self):
        with patch("app.services.account_code_service.secrets.randbelow", return_value=123456), patch("app.services.account_code_service.send_transactional_email") as email:
            self.assertEqual(self.client.post("/api/v1/auth/password-reset/request", json={"email": "customer@example.test"}).status_code, 200)
            email.assert_called_once()
        reset = {"email": "customer@example.test", "code": "123456", "new_password": "Changed-password-456"}
        self.assertEqual(self.client.post("/api/v1/auth/password-reset/confirm", json=reset).status_code, 200)
        self.assertEqual(self.client.get("/api/v1/auth/me", headers=self.customer_headers).status_code, 401)
        self.assertEqual(self.client.post("/api/v1/auth/password-reset/confirm", json=reset).status_code, 400)
        self.assertEqual(self.client.post("/api/v1/auth/login", json=self.credentials(password=reset["new_password"])).status_code, 200)

    def test_health_cors_expired_token_and_unknown_route(self):
        self.assertEqual(self.client.get("/health").status_code, 200)
        self.assertEqual(self.client.get("/health/ready").status_code, 200)
        response = self.client.get("/api/v1/products", headers={"Origin": "https://shop.example.test"})
        self.assertEqual(response.headers["Access-Control-Allow-Origin"], "https://shop.example.test")
        self.assertEqual(response.headers["X-Content-Type-Options"], "nosniff")
        self.assertEqual(self.client.get("/api/v1/missing").status_code, 404)
        self.assertEqual(self.client.get("/api/v1/auth/me", headers=self.headers(self.admin, expires_delta=timedelta(seconds=-1))).status_code, 401)

    def test_product_date_migration_preserves_existing_rows(self):
        path = Path(__file__).resolve().parents[1] / "migrations/versions/0009_product_created_at.py"
        spec = importlib.util.spec_from_file_location("product_date_migration", path)
        migration = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(migration)
        engine = create_engine("sqlite://")
        with engine.begin() as connection:
            connection.execute(text("CREATE TABLE products (id VARCHAR(80) PRIMARY KEY)"))
            connection.execute(text("INSERT INTO products (id) VALUES ('existing')"))
            with Operations.context(MigrationContext.configure(connection)):
                migration.upgrade()
            self.assertIn("created_at", {column["name"] for column in inspect(connection).get_columns("products")})
            self.assertEqual(connection.execute(text("SELECT id, created_at FROM products")).one(), ("existing", None))
        engine.dispose()

    def test_product_discount_migration_defaults_existing_rows_and_enforces_range(self):
        path = Path(__file__).resolve().parents[1] / "migrations/versions/0010_product_discounts.py"
        spec = importlib.util.spec_from_file_location("product_discount_migration", path)
        migration = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(migration)
        engine = create_engine("sqlite://")
        with engine.begin() as connection:
            connection.execute(text("CREATE TABLE products (id VARCHAR(80) PRIMARY KEY, price INTEGER NOT NULL)"))
            connection.execute(text("INSERT INTO products VALUES ('existing', 4900)"))
            with Operations.context(MigrationContext.configure(connection)):
                migration.upgrade()
                self.assertEqual(connection.execute(text("SELECT price, discount_percent FROM products")).one(), (4900, 0))
                with self.assertRaises(IntegrityError):
                    connection.execute(text("UPDATE products SET discount_percent = 101"))
                migration.downgrade()
                self.assertEqual(connection.execute(text("SELECT * FROM products")).one(), ("existing", 4900))
        engine.dispose()

    def test_database_url_keeps_special_password_characters(self):
        spec = importlib.util.spec_from_file_location("qa_config", Path(__file__).resolve().parents[1] / "app/config.py")
        module = importlib.util.module_from_spec(spec)
        with patch.dict("os.environ", {"DB_PASSWORD": "p@ss:/?#%", "DB_HOST": "localhost", "DB_PORT": "3306"}):
            spec.loader.exec_module(module)
        url = make_url(module.Config.SQLALCHEMY_DATABASE_URI)
        self.assertEqual(url.password, "p@ss:/?#%")
        self.assertEqual(url.host, "localhost")
