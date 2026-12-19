from datetime import timedelta

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import select

from app.config import Settings
from app.main import create_app
from app.models import Base, Client, Conversation, Event, Message, utcnow
from app.qualifier import LeadDetails

TWILIO_NUMBER = "+61488000111"
TRADIE = "+61412345678"
CALLER = "+61400111222"


class FakeSender:
    def __init__(self):
        self.sent: list[tuple[str, str]] = []
        self.fail_for: set[str] = set()

    def send(self, from_number, to_number, body):
        if to_number in self.fail_for:
            raise RuntimeError("provider refused")
        self.sent.append((to_number, body))
        return f"SM{len(self.sent)}"

    def to(self, number):
        return [b for t, b in self.sent if t == number]


class ScriptedQualifier:
    """Returns queued LeadDetails in order; records every transcript it saw."""

    def __init__(self):
        self.queue: list[LeadDetails] = []
        self.transcripts = []

    def extract(self, business, trade, transcript):
        self.transcripts.append(list(transcript))
        if not self.queue:
            return LeadDetails(next_question="Thanks! What suburb are you in?")
        return self.queue.pop(0)


@pytest.fixture
def settings():
    return Settings(
        database_url="sqlite://",
        validate_twilio_signature=False,
        run_background_worker=False,
        twilio_auth_token="test-token",
        public_base_url="https://leads.example.com",
    )


@pytest.fixture
def sender():
    return FakeSender()


@pytest.fixture
def qualifier():
    return ScriptedQualifier()


@pytest.fixture
def app(settings, sender, qualifier):
    application = create_app(settings, sender=sender, qualifier=qualifier)
    Base.metadata.create_all(application.state.engine)
    with application.state.deps.session_factory() as db:
        db.add(Client(business_sms_name="Glenfield Plumbing", trade_type="plumber",
                      twilio_number=TWILIO_NUMBER, tradie_mobile=TRADIE))
        db.commit()
    return application


@pytest.fixture
def http(app):
    return TestClient(app)


@pytest.fixture
def db(app):
    with app.state.deps.session_factory() as session:
        yield session


@pytest.fixture
def call(http):
    def _call(caller=CALLER, to=TWILIO_NUMBER, **extra):
        return http.post("/webhooks/voice", data={"From": caller, "To": to, **extra})
    return _call


@pytest.fixture
def text(http):
    def _text(body, caller=CALLER, to=TWILIO_NUMBER, num_media=0):
        return http.post("/webhooks/sms", data={"From": caller, "To": to, "Body": body,
                                               "NumMedia": str(num_media)})
    return _text


def conversations(db, caller=CALLER):
    db.expire_all()
    return db.scalars(select(Conversation).where(Conversation.caller_number == caller)
                      .order_by(Conversation.id)).all()


def events(db):
    db.expire_all()
    return [e.kind for e in db.scalars(select(Event).order_by(Event.id))]


def age_conversation(db, conv, **delta):
    """Move a conversation's clocks back in time."""
    d = timedelta(**delta)
    conv.created_at -= d
    if conv.last_call_at:
        conv.last_call_at -= d
    if conv.last_message_at:
        conv.last_message_at -= d
    db.commit()
