from flask import Blueprint

from app.controllers.product_controller import create_product, delete_product, get_product, get_products, update_product, upload_product_image
from app.middleware import admin_required

products_bp = Blueprint("products", __name__)


@products_bp.get("/products")
def products_list_route():
    return get_products()


@products_bp.get("/products/<slug>")
def product_detail_route(slug):
    return get_product(slug)


@products_bp.post("/products/upload-image")
@admin_required
def product_image_upload_route():
    return upload_product_image()


@products_bp.post("/products")
@admin_required
def product_create_route():
    return create_product()


@products_bp.patch("/products/<product_id>")
@admin_required
def product_update_route(product_id):
    return update_product(product_id)


@products_bp.delete("/products/<product_id>")
@admin_required
def product_delete_route(product_id):
    return delete_product(product_id)
