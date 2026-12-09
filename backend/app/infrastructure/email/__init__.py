"""Email delivery adapters and the factory that selects one from settings."""

from app.config import Settings
from app.infrastructure.email.base import EmailDeliveryError, EmailMessage, EmailSender
from app.infrastructure.email.development import DevelopmentOutboxEmailSender
from app.infrastructure.email.memory import InMemoryEmailSender

__all__ = [
    "DevelopmentOutboxEmailSender",
    "EmailDeliveryError",
    "EmailMessage",
    "EmailSender",
    "InMemoryEmailSender",
    "create_email_sender",
]


def create_email_sender(settings: Settings) -> EmailSender | None:
    """Return the configured adapter, or None when no provider is configured.

    With None, features that must send email respond 503 instead of silently
    dropping messages.
    """
    if settings.email_backend == "development_outbox":
        # Settings validation already rejects this outside development; checked
        # again so a future code path cannot bypass it.
        if not settings.is_development:
            raise RuntimeError("The development email outbox is only allowed in development")
        return DevelopmentOutboxEmailSender(settings.email_outbox_dir)
    return None
