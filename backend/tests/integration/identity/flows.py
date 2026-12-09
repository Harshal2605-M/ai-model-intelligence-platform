"""Reusable flows for identity integration tests (HTTP calls and the bootstrap CLI)."""

import io
import uuid
from dataclasses import dataclass
from http.cookies import SimpleCookie

import httpx
from sqlalchemy import Engine, select
from sqlalchemy.orm import Session as DbSession
from sqlalchemy.orm import sessionmaker

from app.infrastructure.email import InMemoryEmailSender
from app.modules.identity import cli
from app.modules.identity.models import PlatformRole
from tests.helpers import cheap_password_hasher

API = "/api/v1"
AUTH = f"{API}/auth"
PASSWORD = "a long enough passphrase"
COOKIE = "refresh_token"


@dataclass(frozen=True)
class Session:
    access_token: str
    refresh_token: str

    @property
    def auth_header(self) -> dict[str, str]:
        return {"Authorization": f"Bearer {self.access_token}"}


def bearer(access_token: str) -> dict[str, str]:
    return {"Authorization": f"Bearer {access_token}"}


def token_from_email(outbox: InMemoryEmailSender, index: int = -1) -> str:
    """The verification token is the paragraph after the first line of the body."""
    return outbox.sent[index].body.split("\n\n")[1].strip()


def set_cookie(response: httpx.Response) -> SimpleCookie:
    cookie: SimpleCookie = SimpleCookie()
    cookie.load(response.headers["set-cookie"])
    return cookie


async def register(
    client: httpx.AsyncClient, email: str, password: str = PASSWORD, full_name: str = "Ada"
) -> httpx.Response:
    return await client.post(
        f"{AUTH}/register", json={"email": email, "password": password, "full_name": full_name}
    )


async def register_verified(
    client: httpx.AsyncClient, outbox: InMemoryEmailSender, email: str, password: str = PASSWORD
) -> str:
    """Register and verify; return the user id."""
    response = await register(client, email, password)
    assert response.status_code == 201, response.text
    verified = await client.post(f"{AUTH}/verify-email", json={"token": token_from_email(outbox)})
    assert verified.status_code == 200, verified.text
    return str(response.json()["data"]["id"])


async def login(client: httpx.AsyncClient, email: str, password: str = PASSWORD) -> Session:
    response = await client.post(f"{AUTH}/login", json={"email": email, "password": password})
    assert response.status_code == 200, response.text
    return Session(
        access_token=response.json()["data"]["access_token"],
        refresh_token=set_cookie(response)[COOKIE].value,
    )


async def refresh_with(client: httpx.AsyncClient, refresh_token: str) -> httpx.Response:
    """Refresh presenting exactly this token (the client's cookie jar is bypassed)."""
    client.cookies.clear()
    return await client.post(f"{AUTH}/refresh", headers={"Cookie": f"{COOKIE}={refresh_token}"})


ADMIN_EMAIL = "admin@example.com"


def run_bootstrap(
    engine: Engine,
    *,
    email: str = ADMIN_EMAIL,
    password: str = PASSWORD,
    full_name: str = "Admin",
    prompt_answers: list[str] | None = None,
) -> tuple[int, str, str]:
    stdout, stderr = io.StringIO(), io.StringIO()
    answers = iter(prompt_answers or [])
    args = ["bootstrap-admin", "--email", email, "--full-name", full_name]
    if prompt_answers is None:
        args.append("--password-stdin")
    code = cli.main(
        args,
        session_factory=sessionmaker(engine, expire_on_commit=False),
        password_hasher=cheap_password_hasher(),
        stdin=io.StringIO(password + "\n"),
        stdout=stdout,
        stderr=stderr,
        prompt=lambda _: next(answers),
    )
    return code, stdout.getvalue(), stderr.getvalue()


def role_id(db: DbSession, name: str) -> uuid.UUID:
    return db.scalars(select(PlatformRole.id).where(PlatformRole.name == name)).one()
