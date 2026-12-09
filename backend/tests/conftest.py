import io
import json
import logging
from collections.abc import AsyncIterator, Callable, Iterator
from typing import Any

import httpx
import pytest
from fastapi import FastAPI

from app.config import Settings
from app.core.logging import JsonFormatter
from app.main import close_app_resources, create_app
from tests.helpers import add_test_routes, api_client, make_settings


@pytest.fixture(scope="session", autouse=True)
def _detach_app_log_handler_at_exit() -> Iterator[None]:
    """`configure_logging` binds its handler to the current `sys.stdout`, which during
    tests is pytest's capture stream. Pytest closes that stream at session end, but
    Testcontainers still logs from an exit hook afterwards; detach the handler first."""
    yield
    root = logging.getLogger()
    for handler in list(root.handlers):
        if handler.get_name() == "app.json":
            root.removeHandler(handler)


@pytest.fixture
def anyio_backend() -> str:
    return "asyncio"


@pytest.fixture
def settings() -> Settings:
    return make_settings()


@pytest.fixture
def app(settings: Settings) -> Iterator[FastAPI]:
    application = create_app(settings)
    add_test_routes(application)
    yield application
    # The in-process client does not run the lifespan, so release pools here.
    close_app_resources(application)


@pytest.fixture
async def client(app: FastAPI) -> AsyncIterator[httpx.AsyncClient]:
    async with api_client(app) as test_client:
        yield test_client


@pytest.fixture
def captured_logs() -> Iterator[Callable[[], list[dict[str, Any]]]]:
    """Capture JSON log lines exactly as the application's formatter renders them."""
    stream = io.StringIO()
    handler = logging.StreamHandler(stream)
    handler.setFormatter(JsonFormatter())
    root = logging.getLogger()
    root.addHandler(handler)

    def read() -> list[dict[str, Any]]:
        return [json.loads(line) for line in stream.getvalue().splitlines() if line]

    try:
        yield read
    finally:
        root.removeHandler(handler)
