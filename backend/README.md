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
(tooling) and pinned with:

```bash
uv pip compile requirements/base.in --python-version 3.12 -o requirements/base.txt
uv pip compile requirements/dev.in --python-version 3.12 -o requirements/dev.txt
```

## Configuration

Settings are read from environment variables and from the repository-level `.env`
(copy `.env.example`). `SECRET_KEY` is required. Outside `APP_ENV=development`, startup
fails if `DEBUG=true` or `SECRET_KEY` is a placeholder or shorter than 32 characters.

## Run

```bash
uvicorn app.main:create_app --factory --no-access-log
```

Liveness: `GET /api/v1/health/live`.

## Quality checks

```bash
ruff check .
ruff format --check .
mypy app
pytest
```
