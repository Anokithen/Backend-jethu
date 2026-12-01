# Jethu Fashion backend

Flask API starter following the repository's `BACKEND_ARCHITECTURE_GUIDE.md`: app factory, shared extensions, versioned blueprints, thin routes, controller layer, and JSON health endpoints.

## Local setup

```bash
cd Backend-jethu
python -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt
flask --app run.py run --debug
```

The API root is `http://localhost:5000/api/v1/`. Liveness is available at `/health`; database readiness is available at `/health/ready`.

## Configuration

- `DATABASE_URL`: SQLAlchemy URL; defaults to a local SQLite database.
- `JWT_SECRET_KEY`: signing secret; set a stable, high-entropy value before enabling authentication or production deployment.
- `FRONTEND_ORIGINS`: comma-separated allowed frontend origins; defaults to `http://localhost:3000`.
- `MAX_CONTENT_LENGTH`: maximum request body size in bytes; defaults to 8 MiB.

Public account registration creates customer accounts only. The request's `role` field is ignored. An administrator account can only be created by the database provisioning command below; there is no public administrator registration endpoint.

## Database and administrator setup

Set `DATABASE_URL` and a stable random `JWT_SECRET_KEY`, then apply the versioned schema:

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

- `POST /api/v1/auth/register` — creates a customer. Accepts `name`, `email`, and `password`; any submitted role is ignored.
- `POST /api/v1/auth/login` — returns an access token and safe user record.
- `GET /api/v1/auth/me` — returns the authenticated account.
- `GET /api/v1/auth/admin` — verifies admin access from the database.
- `GET /api/v1/auth/admin/users` — admin-only account list without password hashes.

Set `NEXT_PUBLIC_API_BASE_URL` in the frontend to the API base URL, such as `http://localhost:5000/api/v1`. Account sign-in and sign-up require the API to be running. Product CRUD and demo orders are still frontend-local and are not server-enforced yet.

For local development, install backend requirements, run the migration, provision an administrator using the command above, and start the API on port 5000. Start the frontend with `NEXT_PUBLIC_API_BASE_URL=http://localhost:5000/api/v1`. Public frontend sign-up does not offer an administrator role and the backend always assigns `customer`; only a database administrator/seed operation can assign `admin`.

