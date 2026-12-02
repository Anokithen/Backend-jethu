def register_routes(app):
    from app.routes.auth_routes import auth_bp
    from app.routes.system_routes import system_bp
    from app.routes.product_routes import products_bp
    from app.routes.store_setting_routes import store_settings_bp

    app.register_blueprint(system_bp, url_prefix="/api/v1")
    app.register_blueprint(auth_bp, url_prefix="/api/v1/auth")
    app.register_blueprint(products_bp, url_prefix="/api/v1")
    app.register_blueprint(store_settings_bp, url_prefix="/api/v1")

