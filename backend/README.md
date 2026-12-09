# Backend

FastAPI backend for the AI Model Intelligence & Reliability Platform. See the
repository `CLAUDE.md` and `docs/` for the approved design.

## Setup (Python 3.12, uv)

Run from `backend/`:

```bash
uv venv --python 3.12 .venv
uv pip sync requirements/dev.txt --python .venv
```

Activate the environment (`.venv\Scripts\activate` on Windows, `source .venv/bin/activate` elsewhere).

Dependencies are declared in `requirements/base.in` (runtime) and `requirements/dev.in`
(tooling) and pinned for every platform (the Docker image is Linux) with:

```bash
uv pip compile requirements/base.in --python-version 3.12 --universal -o requirements/base.txt
uv pip compile requirements/dev.in --python-version 3.12 --universal -o requirements/dev.txt
```

## Configuration

Settings are read from environment variables and from the repository-level `.env`
(copy `.env.example`). Required: `SECRET_KEY`, `DATABASE_URL` (`postgresql+psycopg://`)
and `REDIS_URL` (`redis://` or `rediss://`). Outside `APP_ENV=development`, startup
fails if `DEBUG=true` or `SECRET_KEY` is a placeholder or shorter than 32 characters.
Also outside development, `AUTH_REQUIRE_EMAIL_VERIFICATION` must be true and
`EMAIL_BACKEND=development_outbox` is refused.

## Authentication (T3)

- Register, verify email, then log in. With `EMAIL_BACKEND=development_outbox` each email
  is written as a `.eml` file to `EMAIL_OUTBOX_DIR` (on the host `./storage/email-outbox`;
  in Compose `docker compose exec backend ls /tmp/email-outbox`). Copy the token from it
  into `POST /api/v1/auth/verify-email`.
- Login returns a short-lived Bearer access token in the body and sets the refresh token
  as an HttpOnly cookie limited to `/api/v1/auth`. `POST /auth/refresh` rotates it.
- Rate limits use Redis; if Redis is down, auth endpoints return 503 (fail closed).
- Create the first platform administrator (once; refuses if one exists):

  ```bash
  python -m app.modules.identity.cli bootstrap-admin --email admin@example.com --full-name "Admin"
  # or, non-interactively:
  printf '%s
' "$ADMIN_PASSWORD" | python -m app.modules.identity.cli bootstrap-admin       --email admin@example.com --full-name "Admin" --password-stdin
  # in Compose:
  docker compose exec backend python -m app.modules.identity.cli bootstrap-admin --email ... --full-name ...
  ```

## Local infrastructure (Docker Compose)

From the repository root, after `cp .env.example .env` and setting `POSTGRES_PASSWORD`
(and the matching password in `DATABASE_URL`):

```bash
docker compose up --build -d   # postgres + redis -> migrate (alembic upgrade head) -> backend
docker compose ps              # services report "healthy"
docker compose down            # add -v to also delete the database and Redis volumes
```

Ports are published on 127.0.0.1 only. If 5432, 6379 or 8000 are taken, set
`POSTGRES_PORT`, `REDIS_PORT` or `BACKEND_PORT` in `.env`.

## Run the API on the host

```bash
docker compose up -d postgres redis
alembic upgrade head
uvicorn app.main:create_app --factory --no-access-log
```

- Liveness: `GET /api/v1/health/live` (never checks dependencies).
- Readiness: `GET /api/v1/health/ready` (200 when PostgreSQL and Redis respond, else 503).

## Database migrations (Alembic)

`migrations/env.py` reads `DATABASE_URL` from the application settings; `alembic.ini`
holds no credentials. ORM models inherit from `app.infrastructure.database.Base`, and
their modules must be imported in `app/model_registry.py` so autogenerate and the
migration drift test can see them.

```bash
alembic revision --autogenerate -m "describe the change"   # review the generated file!
alembic upgrade head
alembic downgrade -1
```

Request handlers get a session via the `DbSession` dependency. It never commits:
services call `session.commit()` explicitly; errors roll back; the session is always closed.

## OpenAPI snapshot

`docs/api/openapi.json` is generated from the application and reviewed like code:

```bash
python -m app.openapi_export          # regenerate after an intended API change; review the diff
python -m app.openapi_export --check  # exit 1 if the snapshot is out of date
```

`tests/contract/test_openapi_snapshot.py` fails when the snapshot and the application differ.

## Quality checks

```bash
ruff check .
ruff format --check .
mypy app
pytest                        # integration tests need Docker (Testcontainers)
pytest -m "not integration"   # fast suite without Docker
```

Integration tests start disposable PostgreSQL and Redis containers. Without Docker they
are skipped with a reason; set `REQUIRE_INTEGRATION_TESTS=1` (CI) to make that a failure.
