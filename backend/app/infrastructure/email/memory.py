"""In-memory email adapter for tests: messages are kept in a list, never sent."""

from app.infrastructure.email.base import EmailMessage


class InMemoryEmailSender:
    def __init__(self) -> None:
        self.sent: list[EmailMessage] = []

    def send(self, message: EmailMessage) -> None:
        self.sent.append(message)
