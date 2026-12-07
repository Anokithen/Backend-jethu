import os
import time
from pathlib import Path

import click
from flask_migrate import upgrade as migrate_upgrade
from flask import Flask, jsonify
from flask.cli import run_command
from sqlalchemy import inspect, text
from sqlalchemy.exc import InterfaceError, OperationalError

from app.config import Config
from app.extensions import cors, db, jwt, migrate


def initialize_database(app):
    """Apply pending migrations before starting a local development server."""
    if not app.config.get("AUTO_CREATE_TABLES", False):
        return

    attempts = app.config["DB_INIT_MAX_ATTEMPTS"]
    for attempt in range(1, attempts + 1):
        try:
            with app.app_context():
                db.session.execute(text("SELECT 1"))
            break
        except (InterfaceError, OperationalError):
            if attempt == attempts:
                app.logger.exception("Database connection failed during initialization")
                raise
            app.logger.warning(
                "Database is not reachable yet (attempt %s/%s); retrying.",
                attempt,
                attempts,
            )
            time.sleep(app.config["DB_INIT_RETRY_SECONDS"])

    with app.app_context():
        migrate_upgrade()


def create_app(config_class=Config):
    app = Flask(__name__)
    app.config.from_object(config_class)

    db.init_app(app)
    jwt.init_app(app)
    @jwt.token_in_blocklist_loader
    def token_is_revoked(_header, payload):
        try:
            from app.models.user import User
            user = db.session.get(User, int(payload.get("sub")))
            return user is None or user.is_banned or payload.get("token_version") != user.token_version
        except (TypeError, ValueError):
            return True

    @jwt.revoked_token_loader
    def revoked_token(_header, _payload):
        return jsonify({"error": "This session is no longer active.", "error_code": "session_revoked"}), 401

    @jwt.unauthorized_loader
    def missing_token(_reason):
        return jsonify({"error": "Authentication required.", "error_code": "unauthorized"}), 401
    migrate.init_app(app, db, directory=Path(app.root_path).parent / "migrations")
    cors.init_app(
        app,
        resources={r"/api/*": {"origins": app.config["FRONTEND_ORIGINS"]}},
        methods=["GET", "POST", "PUT", "PATCH", "DELETE", "OPTIONS"],
        allow_headers=["Authorization", "Content-Type"],
    )

    from app import models  # noqa: F401
    from app.routes import register_routes

    register_routes(app)

    @app.cli.command("seed-admin")
    @click.option("--email", envvar="ADMIN_EMAIL", required=True, help="Email for the initial administrator.")
    @click.option("--password", envvar="ADMIN_PASSWORD", required=True, help="Initial administrator password.")
    @click.option("--name", envvar="ADMIN_NAME", default="Store Administrator", show_default=True)
    def seed_admin(email, password, name):
        """Create the initial administrator directly in the database."""
        from werkzeug.security import generate_password_hash
        from app.models.user import User

        normalized_email = email.strip().lower()
        if len(password) < 12:
            raise click.ClickException("ADMIN_PASSWORD must contain at least 12 characters.")
        if User.query.filter_by(email=normalized_email).first():
            raise click.ClickException("An account with this email already exists; no account was changed.")
        from datetime import datetime, timezone
        user = User(name=name.strip(), email=normalized_email, password_hash=generate_password_hash(password), role="admin", is_verified=True, verified_at=datetime.now(timezone.utc))
        db.session.add(user)
        db.session.commit()
        click.echo(f"Administrator created in the database for {normalized_email}.")

    @app.get("/health")
    def health():
        return jsonify({"status": "ok"}), 200

    @app.get("/health/ready")
    def readiness():
        try:
            db.session.execute(text("SELECT 1"))
            inspector = inspect(db.engine)
            tables = db.metadata.tables
            columns = inspector.get_multi_columns(filter_names=list(tables))
            if any(
                set(table.columns.keys()) - {column["name"] for column in columns.get((table.schema, table.name), [])}
                for table in tables.values()
            ):
                return jsonify({"status": "not_ready", "error": "Database migrations are required."}), 503
        except Exception:
            app.logger.exception("Database readiness check failed")
            return jsonify({"status": "not_ready"}), 503
        return jsonify({"status": "ready"}), 200

    @app.errorhandler(404)
    def not_found(_error):
        return jsonify({"error": "The requested resource was not found.", "error_code": "not_found"}), 404

    @app.errorhandler(413)
    def request_too_large(_error):
        return jsonify({"error": "The uploaded file is too large.", "error_code": "request_too_large"}), 413

    @app.errorhandler(500)
    def internal_error(_error):
        db.session.rollback()
        app.logger.exception("Unhandled application error")
        return jsonify({"error": "An unexpected error occurred.", "error_code": "internal_error"}), 500

    @app.after_request
    def security_headers(response):
        response.headers.setdefault("X-Content-Type-Options", "nosniff")
        response.headers.setdefault("X-Frame-Options", "DENY")
        response.headers.setdefault("Referrer-Policy", "no-referrer")
        return response

    # Flask CLI loads the factory without executing run.py's __main__ block.
    context = click.get_current_context(silent=True)
    if context is not None and context.command is run_command:
        initialize_database(app)
    return app

