"""Email adapters and their selection from settings (app/infrastructure/email)."""

from email import message_from_bytes
from pathlib import Path

import pytest

from app.infrastructure.email import (
    DevelopmentOutboxEmailSender,
    EmailDeliveryError,
    EmailMessage,
    InMemoryEmailSender,
    create_email_sender,
)
from tests.helpers import make_settings

MESSAGE = EmailMessage(recipient="ada@example.com", subject="Verify", body="token: secret-123")


def test_in_memory_sender_keeps_messages() -> None:
    sender = InMemoryEmailSender()

    sender.send(MESSAGE)

    assert sender.sent == [MESSAGE]


def test_message_repr_hides_body_and_recipient() -> None:
    assert "secret-123" not in repr(MESSAGE)
    assert "ada@example.com" not in repr(MESSAGE)


def test_outbox_writes_one_readable_eml_file(tmp_path: Path) -> None:
    DevelopmentOutboxEmailSender(tmp_path / "outbox").send(MESSAGE)

    files = list((tmp_path / "outbox").glob("*.eml"))
    assert len(files) == 1
    parsed = message_from_bytes(files[0].read_bytes())
    assert parsed["To"] == "ada@example.com"
    assert parsed["Subject"] == "Verify"
    assert "secret-123" in parsed.get_payload()


def test_outbox_failure_raises_delivery_error(tmp_path: Path) -> None:
    blocker = tmp_path / "not-a-directory"
    blocker.write_text("x")

    with pytest.raises(EmailDeliveryError):
        DevelopmentOutboxEmailSender(blocker).send(MESSAGE)


def test_no_email_backend_by_default() -> None:
    assert create_email_sender(make_settings()) is None


def test_development_outbox_selected_in_development(tmp_path: Path) -> None:
    settings = make_settings(email_backend="development_outbox", email_outbox_dir=tmp_path)

    assert isinstance(create_email_sender(settings), DevelopmentOutboxEmailSender)
