"""SMS gateway. Twilio in production; tests swap in a recording fake."""

from typing import Protocol

from twilio.rest import Client as TwilioRestClient


class SmsSender(Protocol):
    def send(self, from_number: str, to_number: str, body: str) -> str | None:
        """Send one SMS; return the provider message id."""


class TwilioSmsSender:
    def __init__(self, account_sid: str, auth_token: str) -> None:
        self._client = TwilioRestClient(account_sid, auth_token)

    def send(self, from_number: str, to_number: str, body: str) -> str | None:
        message = self._client.messages.create(from_=from_number, to=to_number, body=body)
        return message.sid
