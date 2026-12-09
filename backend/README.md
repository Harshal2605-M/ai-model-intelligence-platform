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
their modules must be imported in `migrations/env.py` so autogenerate can see them.

```bash
alembic revision --autogenerate -m "describe the change"   # review the generated file!
alembic upgrade head
alembic downgrade -1
```

Request handlers get a session via the `DbSession` dependency. It never commits:
services call `session.commit()` explicitly; errors roll back; the session is always closed.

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
