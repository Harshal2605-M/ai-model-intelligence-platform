"""Email delivery interface (DECISIONS.md T3-D3).

Message bodies can contain single-use tokens, so adapters must never log them.
"""

from dataclasses import dataclass
from typing import Protocol


@dataclass(frozen=True, slots=True)
class EmailMessage:
    recipient: str
    subject: str
    body: str

    def __repr__(self) -> str:
        # Keep tokens in the body out of tracebacks and debug output.
        return f"EmailMessage(subject={self.subject!r})"


class EmailDeliveryError(Exception):
    """The adapter could not hand the message to its transport."""


class EmailSender(Protocol):
    def send(self, message: EmailMessage) -> None:
        """Deliver `message` or raise `EmailDeliveryError`."""
        ...
