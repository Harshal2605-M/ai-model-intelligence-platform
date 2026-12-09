"""Export the OpenAPI document to the reviewed snapshot `docs/api/openapi.json`.

Run from `backend/`:

    python -m app.openapi_export           # regenerate the snapshot
    python -m app.openapi_export --check   # exit 1 if the snapshot is out of date (CI)

The document is built from the real application with fixed settings, so the
output does not depend on the developer's environment or `.env`. No database or
Redis connection is made: clients are created lazily and never used.
"""

import argparse
import json
import sys
from collections.abc import Sequence
from pathlib import Path
from typing import Any

from app.config import Settings
from app.main import close_app_resources, create_app

SNAPSHOT_PATH = Path(__file__).resolve().parents[2] / "docs" / "api" / "openapi.json"

# Only values that appear in the document (title, path prefix) matter. The
# connection URLs point at nothing; they are required by Settings, never used.
_EXPORT_SETTINGS: dict[str, Any] = {
    "app_name": "AI Model Intelligence & Reliability Platform",
    "app_env": "development",
    "debug": False,
    "api_v1_prefix": "/api/v1",
    "secret_key": "openapi-export-only-value-not-used-for-signing",
    "database_url": "postgresql+psycopg://openapi:unused@127.0.0.1:1/openapi",
    "redis_url": "redis://127.0.0.1:1/0",
}


def build_openapi_document() -> dict[str, Any]:
    app = create_app(Settings(_env_file=None, **_EXPORT_SETTINGS))
    try:
        return app.openapi()
    finally:
        close_app_resources(app)


def render_openapi_document(document: dict[str, Any]) -> str:
    """Stable text form: key order as generated (route order), 2-space indent, final newline."""
    return json.dumps(document, indent=2, ensure_ascii=False) + "\n"


def main(argv: Sequence[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="python -m app.openapi_export")
    parser.add_argument(
        "--check", action="store_true", help="Fail if the snapshot differs; write nothing."
    )
    args = parser.parse_args(argv)
    rendered = render_openapi_document(build_openapi_document())
    if args.check:
        current = SNAPSHOT_PATH.read_text(encoding="utf-8") if SNAPSHOT_PATH.exists() else ""
        if current != rendered:
            print(
                f"{SNAPSHOT_PATH} is out of date; run `python -m app.openapi_export`.",
                file=sys.stderr,
            )
            return 1
        return 0
    SNAPSHOT_PATH.parent.mkdir(parents=True, exist_ok=True)
    SNAPSHOT_PATH.write_text(rendered, encoding="utf-8", newline="\n")
    print(f"Wrote {SNAPSHOT_PATH}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
