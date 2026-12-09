"""Operator commands for identity. Not exposed over HTTP (DECISIONS.md T3-D12).

Create the first platform administrator (run from `backend/`):

    python -m app.modules.identity.cli bootstrap-admin --email admin@example.com --full-name "Ada"

The password is read from an interactive prompt (entered twice), or from one line
of standard input with `--password-stdin`. It is never accepted as an argument,
because arguments are visible in shell history and process listings.
"""

import argparse
import getpass
import sys
from collections.abc import Callable, Sequence
from typing import TextIO

from pydantic import TypeAdapter, ValidationError

from app.config import get_settings
from app.core.logging import configure_logging
from app.core.security import MAX_PASSWORD_LENGTH, MIN_PASSWORD_LENGTH, PasswordHasher
from app.infrastructure.database import SessionFactory, create_db_engine, create_session_factory
from app.modules.identity.schemas import FullName, NormalizedEmail
from app.modules.identity.service import BootstrapRefusedError, bootstrap_platform_admin
from app.modules.reporting.service import AuditService

_EMAIL = TypeAdapter(NormalizedEmail)
_FULL_NAME = TypeAdapter(FullName)


class CliInputError(Exception):
    """Invalid operator input. The message is safe to print."""


def _parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(prog="python -m app.modules.identity.cli")
    commands = parser.add_subparsers(dest="command", required=True)
    bootstrap = commands.add_parser(
        "bootstrap-admin",
        help="Create the first PLATFORM_ADMIN. Refuses if one already exists.",
    )
    bootstrap.add_argument("--email", required=True)
    bootstrap.add_argument("--full-name", required=True)
    bootstrap.add_argument(
        "--password-stdin",
        action="store_true",
        help="Read the password from the first line of standard input.",
    )
    return parser


def _read_password(*, from_stdin: bool, stdin: TextIO, prompt: Callable[[str], str]) -> str:
    if from_stdin:
        password = stdin.readline().rstrip("\r\n")
    else:
        password = prompt("Password: ")
        if prompt("Repeat password: ") != password:
            raise CliInputError("Passwords do not match.")
    if not MIN_PASSWORD_LENGTH <= len(password) <= MAX_PASSWORD_LENGTH:
        raise CliInputError(
            f"Password must be {MIN_PASSWORD_LENGTH} to {MAX_PASSWORD_LENGTH} characters."
        )
    return password


def _validated(adapter: TypeAdapter[str], value: str, label: str) -> str:
    try:
        return adapter.validate_python(value)
    except ValidationError:
        raise CliInputError(f"Invalid {label}.") from None


def main(
    argv: Sequence[str] | None = None,
    *,
    session_factory: SessionFactory | None = None,
    password_hasher: PasswordHasher | None = None,
    stdin: TextIO = sys.stdin,
    stdout: TextIO = sys.stdout,
    stderr: TextIO = sys.stderr,
    prompt: Callable[[str], str] = getpass.getpass,
) -> int:
    """Run a command; return the process exit code. Tests inject the collaborators."""
    args = _parser().parse_args(argv)
    try:
        email = _validated(_EMAIL, args.email, "email address")
        full_name = _validated(_FULL_NAME, args.full_name, "full name")
        password = _read_password(from_stdin=args.password_stdin, stdin=stdin, prompt=prompt)
    except CliInputError as exc:
        print(f"error: {exc}", file=stderr)
        return 2

    engine = None
    if session_factory is None:
        settings = get_settings()
        configure_logging(debug=settings.debug)
        engine = create_db_engine(settings, application_name="ai-model-cli")
        session_factory = create_session_factory(engine)
    try:
        with session_factory() as session:
            user = bootstrap_platform_admin(
                session=session,
                password_hasher=password_hasher or PasswordHasher(),
                audit=AuditService(),
                email=email,
                password=password,
                full_name=full_name,
            )
    except BootstrapRefusedError as exc:
        print(f"error: {exc}", file=stderr)
        return 1
    finally:
        if engine is not None:
            engine.dispose()
    print(f"Platform administrator created (user id {user.id}).", file=stdout)
    return 0


if __name__ == "__main__":
    sys.exit(main())
