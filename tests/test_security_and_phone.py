import pytest
from fastapi.testclient import TestClient
from twilio.request_validator import RequestValidator

from app.config import Settings
from app.db import normalize_database_url
from app.main import create_app
from app.models import Base
from app.phone import is_textable_au_mobile, mask, normalize_au_mobile
from tests.conftest import FakeSender, ScriptedQualifier


@pytest.fixture
def strict_http():
    settings = Settings(database_url="sqlite://", run_background_worker=False,
                        twilio_auth_token="secret-token", public_base_url="https://leads.example.com")
    app = create_app(settings, sender=FakeSender(), qualifier=ScriptedQualifier())
    Base.metadata.create_all(app.state.engine)
    return TestClient(app)


PARAMS = {"From": "+61400111222", "To": "+61488000111", "Body": "hi", "NumMedia": "0"}


def test_unsigned_webhook_is_rejected(strict_http):
    assert strict_http.post("/webhooks/sms", data=PARAMS).status_code == 403
    assert strict_http.post("/webhooks/voice", data=PARAMS,
                            headers={"X-Twilio-Signature": "forged"}).status_code == 403


def test_signature_checked_against_public_url(strict_http):
    sig = RequestValidator("secret-token").compute_signature(
        "https://leads.example.com/webhooks/sms", PARAMS)
    assert strict_http.post("/webhooks/sms", data=PARAMS,
                            headers={"X-Twilio-Signature": sig}).status_code == 200


def test_health(strict_http):
    assert strict_http.get("/health").json() == {"status": "ok"}


@pytest.mark.parametrize("number, ok", [
    ("+61412345678", True), ("+61298765432", False), ("+61712345678", False),
    ("anonymous", False), ("", False), (None, False), ("+6141234567", False), ("+14155550100", False),
])
def test_textable_numbers(number, ok):
    assert is_textable_au_mobile(number) is ok


def test_normalize_and_mask():
    assert normalize_au_mobile("0412 345 678") == "+61412345678"
    assert normalize_au_mobile("+61 412-345-678") == "+61412345678"
    with pytest.raises(ValueError):
        normalize_au_mobile("02 9876 5432")
    assert mask("+61412345678") == "+6141***678"


def test_railway_database_url_gets_psycopg_driver():
    assert normalize_database_url("postgres://u:p@h/db") == "postgresql+psycopg://u:p@h/db"
    assert normalize_database_url("postgresql://u:p@h/db") == "postgresql+psycopg://u:p@h/db"
    assert normalize_database_url("sqlite://") == "sqlite://"
