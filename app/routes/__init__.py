def register_routes(app):
    from app.routes.auth_routes import auth_bp
    from app.routes.system_routes import system_bp

    app.register_blueprint(system_bp, url_prefix="/api/v1")
    app.register_blueprint(auth_bp, url_prefix="/api/v1/auth")

