"""Development-only email adapter: writes each message to a file in an outbox folder.

Developers open the file to copy the verification token. Settings validation
refuses this adapter outside APP_ENV=development (DECISIONS.md T3-D3).
"""

import uuid
from datetime import UTC, datetime
from email.message import EmailMessage as MimeMessage
from pathlib import Path

from app.infrastructure.email.base import EmailDeliveryError, EmailMessage

DEVELOPMENT_SENDER = "no-reply@localhost"


class DevelopmentOutboxEmailSender:
    def __init__(self, directory: Path) -> None:
        self._directory = directory

    def send(self, message: EmailMessage) -> None:
        mime = MimeMessage()
        mime["From"] = DEVELOPMENT_SENDER
        mime["To"] = message.recipient
        mime["Subject"] = message.subject
        mime.set_content(message.body)
        # Timestamp first so files sort by time; the UUID avoids collisions.
        stamp = datetime.now(UTC).strftime("%Y%m%dT%H%M%S%fZ")
        path = self._directory / f"{stamp}-{uuid.uuid4().hex}.eml"
        try:
            self._directory.mkdir(parents=True, exist_ok=True)
            path.write_bytes(mime.as_bytes())
        except OSError as exc:
            raise EmailDeliveryError("Could not write to the development email outbox") from exc
