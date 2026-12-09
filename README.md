# Jethu Fashion backend

Flask API following the repository's `BACKEND_ARCHITECTURE_GUIDE.md`: app factory, shared extensions, versioned blueprints, thin routes, controller and service layers, migrations, and JSON health endpoints. MySQL 8.0.16 or newer is the recommended database.

## Local setup

```bash
cd Backend-jethu
python -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt
python run.py
```

Both `python run.py` and `flask --app run.py run` apply pending migrations before starting the local server when `AUTO_CREATE_TABLES=true`. With `AUTO_CREATE_TABLES=false`, apply migrations explicitly using `flask --app run.py db upgrade`. Production deployments should run that upgrade once before starting web workers.

## Railway deployment

Set Railway's service root directory to `Backend-jethu`. Railway will install dependencies from `requirements.txt`; the `Procfile` applies pending Alembic migrations with `flask --app run.py db upgrade` before starting Gunicorn on Railway's `$PORT`. Add the database, JWT, CORS, and optional Cloudinary/Brevo variables from `.env.example` to the Railway service variables. Database migrations run at each service start and must finish successfully before the API starts. Set `DB_USERNAME`, `DB_PASSWORD`, `DB_HOST`, `DB_PORT`, and `DB_NAME` to the Railway MySQL service values. Do not add a manual `PORT` variable; Railway assigns the web server port automatically. `PORT` is separate from the database port, which belongs in `DB_PORT`.

The API root is `http://localhost:5000/api/v1/`. Liveness is available at `/health`; database readiness is available at `/health/ready`.

## Configuration

- `DB_USERNAME`, `DB_PASSWORD`, `DB_HOST`, `DB_PORT`, `DB_NAME`: MySQL connection values, read separately by `config.py`. The database port defaults to `3306`; local `.env` can override these values.
- `DB_POOL_SIZE`: persistent MySQL connections per worker (default `5`).
- `DB_MAX_OVERFLOW`: temporary connections above the pool size per worker (default `10`).
- `DB_POOL_RECYCLE`: recycle MySQL connections after this many seconds (default `280`).
- `DB_CONNECT_TIMEOUT`: MySQL connection timeout in seconds (default `5`).
- `AUTO_CREATE_TABLES`: run pending Alembic migrations on direct local startup (defaults on outside Railway); production deployments should run migrations as a release step.
- `DB_INIT_MAX_ATTEMPTS` and `DB_INIT_RETRY_SECONDS`: local database connection retry settings.
- `CLOUDINARY_CLOUD_NAME`, `CLOUDINARY_API_KEY`, `CLOUDINARY_API_SECRET`: server-only credentials required for admin product image uploads.
- `CLOUDINARY_URL`: alternative to the three separate Cloudinary values, in `cloudinary://<api_key>:<api_secret>@<cloud_name>` format. A complete set of separate values takes precedence. Credentials stay server-side.
- `CLOUDINARY_PRODUCT_FOLDER`: Cloudinary folder for uploaded product images (default `jethu-fashion/products`).
- `CLOUDINARY_UPLOAD_TIMEOUT_SECONDS`: upload timeout (default `30` seconds).
- `PRODUCT_IMAGE_MAX_BYTES`: maximum product image upload size (default `8` MiB).
- `JWT_SECRET_KEY`: signing secret; set a stable, high-entropy value before enabling authentication or production deployment.
- `FRONTEND_ORIGINS`: comma-separated allowed frontend origins; defaults to `http://localhost:3000`. Include the exact Vercel production origin (and any preview origin you use), such as `https://jethu-fashion.vercel.app`; do not include paths. Local browser testing against Railway also requires `http://localhost:3000` in this list. Changing this variable requires a Railway redeploy.
- `MAX_CONTENT_LENGTH`: maximum request body size in bytes. Defaults to `PRODUCT_IMAGE_MAX_BYTES` plus 64 KiB for multipart headers. If you set it explicitly, leave room above the image limit.
- `BREVO_API_KEY` and `EMAIL_FROM`: Brevo API v3 key and verified sender address for password reset messages. The transactional email REST endpoint uses the API key in the `api-key` header; an SMTP relay key is not interchangeable. Keep the API key only in the backend environment. Brevo rejection status and error code/message are logged server-side without logging the key or recipient.
- `EMAIL_FROM_NAME`: sender display name (default `Jethu Fashion`).
- `EMAIL_OTP_EXPIRES_MINUTES`: one time code lifetime (default 5 minutes).
- `EMAIL_OTP_MAX_ATTEMPTS`: invalid code attempts before a new code is required (default 5).
- `EMAIL_API_TIMEOUT_SECONDS`: Brevo request timeout (default 15 seconds).

Public account registration creates customer accounts only. The request's `role` field is ignored. An administrator account can only be created by the database provisioning command below; there is no public administrator registration endpoint.

## Database and administrator setup

Set `DB_USERNAME`, `DB_PASSWORD`, `DB_HOST`, `DB_NAME`, and a stable random `JWT_SECRET_KEY`. Create the MySQL database named by `DB_NAME`, then apply the versioned schema:

```bash
cd Backend-jethu
flask --app run.py db upgrade
```

Provision the first administrator through the database command. Supply credentials from your deployment secret manager or protected shell environment; do not commit them to the repository:

```bash
export ADMIN_EMAIL='store-admin@example.com'
export ADMIN_PASSWORD='use-a-unique-password-of-at-least-12-characters'
export ADMIN_NAME='Store Administrator'
flask --app run.py seed-admin
unset ADMIN_PASSWORD
```

The command hashes the password, assigns the `admin` role in the database, and refuses to overwrite an existing account. Admin authorization checks load the current role from the database for each protected request. Customer sign-up cannot choose a role.

## Account API

- `POST /api/v1/auth/register` — creates an active customer account and returns an access token. Accepts `name`, `email`, and `password`; any submitted role is ignored.
- `POST /api/v1/auth/login` — returns an access token for a valid, active account.
- `POST /api/v1/auth/password-reset/request` and `/password-reset/confirm` — request a code and submit `{email, code, new_password}`.
- `GET /api/v1/auth/me` — returns the authenticated account.
- `GET /api/v1/auth/admin` — verifies admin access from the database.
- `GET /api/v1/auth/admin/users` — admin-only account list without password hashes.
- `GET /api/v1/auth/admin/users/<id>/activity` — admin-only saved wishlist and order history for an account.
- `PATCH /api/v1/auth/admin/users/<id>/ban` — admin-only `{is_banned: true|false}`; revokes existing access tokens.
- `GET|PUT /api/v1/auth/wishlist` and `DELETE /api/v1/auth/wishlist/<product_id>` — signed-in customer wishlist.
- `GET|POST /api/v1/auth/orders` — signed-in customer order history and demo order recording. Checkout remains a demonstration and does not process payment.
- `GET /api/v1/auth/admin/orders` — admin-only order summaries for the dashboard.

Apply migrations with `flask --app run.py db upgrade`. Migration `0005_remove_email_verification` activates existing accounts that were waiting for verification. Signup and login no longer send or require verification email; Brevo is only needed for password reset. Set a Brevo API key and verified sender before using password reset.

Set `NEXT_PUBLIC_API_BASE_URL` in the frontend to the API base URL, such as `http://localhost:5000/api/v1`. Account, wishlist, and demo order history require the API to be running. Product endpoints are available in the backend and the storefront uses them for catalogue management.

For local development, install backend requirements, run the migration, provision an administrator using the command above, and start the API on port 5000. Start the frontend with `NEXT_PUBLIC_API_BASE_URL=http://localhost:5000/api/v1`. Public frontend sign-up does not offer an administrator role and the backend always assigns `customer`; only a database administrator/seed operation can assign `admin`.


## Product API

- `GET /api/v1/products` — public catalogue; optional `category=Women|Men|Accessories|Kids`, `q=`, and `productType=` filters; returns `{ "products": [...] }`. A clothing type limits results to Women and can be combined with name search.
- `GET /api/v1/products/<slug>` — public product detail; returns `{ "product": ... }`.
- `POST /api/v1/products` — administrator only; creates a product and returns `{ "product": ... }` (201).
- `PATCH /api/v1/products/<id>` — administrator only; updates supplied fields.
- `DELETE /api/v1/products/<id>` — administrator only.

Product JSON uses storefront field names (`colorName`, `isNew`, `bestSeller`, `createdAt`). Prices are whole-number LKR values between 0 and 100,000,000; images must be HTTP(S) URLs. Categories are `Women`, `Men`, `Accessories`, and `Kids`. Apply migrations with `flask --app run.py db upgrade` before serving product endpoints. Demo orders persist in the signed-in account, but no payment or live fulfilment is processed.

When creating a product, leave `slug` blank or omit it to generate the product URL from its name. The API adds a suffix if the generated slug is already in use. An explicit slug must be unique. Deploy this API before the frontend that submits blank slugs. No database migration is required for automatic slugs.

### QA fixes and deployment

Apply migration `0009_product_created_at` before deploying this frontend/backend pair. It adds a nullable creation timestamp for Newest sorting. Existing products retain null dates; new products receive server-controlled UTC dates. Client-provided `createdAt` values are ignored during creates and edits.

Product responses include `discountPercent`. Administrators can set it on create or update to a whole percentage from 0 to 100. A value of 0 removes the discount. Omitting it on create defaults to 0, and omitting it on update keeps the saved discount. The `price` field remains the regular price. The sale unit price is rounded to the nearest whole rupee, with halves rounded up. Apply migration `0010_product_discounts` with `flask --app run.py db upgrade` before deploying the discount editor. Existing products start with a 0% discount.

Demo orders now derive names, prices, categories and images from the current database catalogue. Each line must reference an existing product, select an available size, and use a whole-number quantity from 1 to 99. Duplicate lines cannot bypass the per-product/size limit. Unknown/deleted products and oversized totals return a validation error. Browser snapshots and prices do not determine the saved total.

Orders save the discounted unit price in each line and use it to calculate the total. A client can send an optional `expectedPrice` with each line. If it differs from the current unit price, checkout returns `409 order_price_changed` so the customer can review the updated total before placing the order.

Run isolated regression coverage with `.venv/bin/python -m unittest discover -s tests -v`. Tests use in-memory SQLite and mock external email/image services; they do not verify a deployed MySQL instance or live provider credentials.

Women's products also expose `productType`: `Saree`, `Top`, `Salwar`, `Modern Dress`, `Frock`, `Skirt`, `Blouses`, `T-shirt`, or `Jeans`. The API accepts surrounding whitespace/case differences and stores the canonical label. Creating a women's product or moving a product into Women requires a type. Other categories must leave it empty/null; moving a product out of Women clears its previous type. Legacy unclassified women's products return `productType: null`, remain in the unfiltered catalogue, and support partial updates that omit the type. Explicitly updating a women's type requires a supported choice.

Migration `0007_product_type` adds a nullable `products.product_type` column and a category/type index without guessing or rewriting existing classifications. Deploy this backend and run `flask --app run.py db upgrade` before deploying the frontend clothing-type selector. No new environment variables are required.

Administrators can upload product photos from the product editor. The browser sends the image to `POST /api/v1/products/upload-image` with the administrator access token; the backend validates JPEG, PNG, and WebP files up to 8 MiB and uploads them to Cloudinary. Configure the Cloudinary credentials in the backend `.env`; the API secret stays server-side. The response contains the Cloudinary HTTPS image URL, which the editor uses for the product preview.

### Product photo galleries

Products support an ordered `images` array of 1–10 distinct photos. Each entry contains `url` (HTTP(S), up to 2048 characters) and `label` (1–80 characters), for example:

```json
{
  "images": [
    {"url": "https://res.cloudinary.com/example/image/upload/front.webp", "label": "Front"},
    {"url": "https://res.cloudinary.com/example/image/upload/back.webp", "label": "Back"},
    {"url": "https://res.cloudinary.com/example/image/upload/left.webp", "label": "Left side"},
    {"url": "https://res.cloudinary.com/example/image/upload/right.webp", "label": "Right side"}
  ]
}
```

Create or patch a product with this array after uploading the individual files. The first entry becomes the legacy `image` cover URL used by catalogue cards, carts, and orders. If both `image` and `images` are supplied, the cover must match the first photo. Patch the complete array to reorder, relabel, remove, or replace photos. Updates that omit photo fields preserve the gallery. Administrator authorization is required for all product writes; public list and detail responses include the gallery.

Legacy products with no gallery return one photo using their existing cover and the label `Product view`. Older clients can still send `image` alone. On an existing gallery, selecting another existing photo as `image` moves it to the front; a new cover replaces the first photo while preserving the remaining views.

Deploy this backend and apply migration `0008_product_images` (`flask --app run.py db upgrade`) before deploying the frontend gallery editor. The migration adds the nullable JSON `products.images` column and preserves all existing covers. Railway's existing startup command runs pending migrations. No new credentials or environment variables are needed.

If the live admin editor reports image storage is not configured, add `CLOUDINARY_CLOUD_NAME`, `CLOUDINARY_API_KEY`, and `CLOUDINARY_API_SECRET` (or `CLOUDINARY_URL`) to the **Railway backend service's Variables**, then redeploy that service. Values in a local `.env` or in Vercel are not automatically available to Railway. Never use `NEXT_PUBLIC_` for Cloudinary secrets. After configuration is deployed, click **RETRY UPLOAD**, wait for the uploaded preview, then click **PUBLISH HOMEPAGE IMAGE**. A failed upload never enables publishing, and Cancel remains available.

- `GET /api/v1/storefront/settings` — returns the ordered `hero_image_urls` slideshow list, plus `hero_image_url` (the first image or null) for older clients.
- `PUT /api/v1/admin/storefront-settings/hero-image` — administrator-only; accepts `{ "image_urls": ["<Cloudinary HTTPS URL>", "..."], "operation_id": "<UUID>" }` and returns the saved ordered `hero_image_urls` and first `hero_image_url`. Choose 1–10 distinct images, with URLs up to 2048 ASCII characters each. The legacy `image_url` field still saves a single image. Both settings are stored atomically in the existing MySQL `store_settings` table; no schema migration is needed.
- Image publishing optionally accepts an `operation_id` (canonical UUID). Retrying the same operation is safe. The admin image editor uses this ID to support cancellation.
- `POST /api/v1/admin/storefront-settings/hero-image/cancel` — administrator-only; accepts `{ "operation_id": "<UUID>" }` and returns `{ "cancelled": true, "hero_image_urls": ["<previous images>"], "hero_image_url": "<first previous URL or null>" }`. It blocks a delayed publish with that ID and restores the complete previous slideshow if that operation already saved. Cancelling an older operation preserves any newer published slideshow. An empty list restores the default homepage image. Existing single-image cancellation records remain supported.

Deploy the backend before the frontend when enabling the slideshow and image cancellation. Cancellation records and the publish lock use the existing `store_settings` table; no new migration or configuration is required. The browser aborts cancelled uploads; an upload already being processed by Cloudinary may finish, but uploading alone does not change the homepage image.

### MySQL deployment

Install requirements, set `DB_USERNAME`, `DB_PASSWORD`, `DB_HOST`, `DB_NAME`, and a stable `JWT_SECRET_KEY` in the deployment environment, then run `flask --app run.py db upgrade` once as the release migration step before starting web workers. `run.py` supports `PORT` and `FLASK_DEBUG`; use Gunicorn for production rather than enabling Flask debug mode. Set `FRONTEND_ORIGINS` to the deployed frontend origin. Use a dedicated least-privilege database user. MySQL tables use InnoDB and `utf8mb4`; the migration uses enforced check constraints available in MySQL 8.0.16 and later.
