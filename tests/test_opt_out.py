import pytest

from app.opt_out import detect_opt_out
from tests.conftest import CALLER, TWILIO_NUMBER, conversations, events


@pytest.mark.parametrize("body", ["STOP", "stop", " Stop. ", "STOPALL", "Unsubscribe", "CANCEL",
                                  "end", "QUIT!"])
def test_exact_keywords(body):
    assert detect_opt_out(body) is not None


@pytest.mark.parametrize("body", ["please stop texting me", "Stop messaging this number",
                                  "stop sms", "I want to opt out", "opt-out", "Do not text me again",
                                  "dont text me", "Don't text me", "Don’t text me"])
def test_explicit_phrases(body):
    assert detect_opt_out(body) is not None


@pytest.mark.parametrize("body", ["my tap won't stop leaking", "The water won't stop",
                                  "can you cancel the quote and come today", "pipe at the end of the yard",
                                  "stopcock is broken", "Liverpool, today please"])
def test_leads_are_not_false_positive_opt_outs(body):
    assert detect_opt_out(body) is None


def test_stop_unsubscribes_with_one_confirmation(call, text, sender, db):
    call()
    text("STOP")
    text("stop")  # second STOP: no second confirmation
    confirmations = [b for b in sender.to(CALLER) if "unsubscribed" in b]
    assert len(confirmations) == 1
    assert conversations(db)[-1].status == "opted_out"
    assert "opted_out" in events(db)


def test_opted_out_caller_is_never_texted_again(call, text, sender, http, db):
    call()
    text("stop texting me")
    before = len(sender.sent)
    text("hello?")
    # A later missed call: greeting must not promise a text, and none is sent.
    resp = http.post("/webhooks/voice", data={"From": CALLER, "To": TWILIO_NUMBER})
    assert "texting you now" not in resp.text
    assert len(sender.sent) == before
    assert "message_from_opted_out" in events(db)
    assert "call_from_opted_out" in events(db)


def test_leaking_tap_is_treated_as_a_lead(call, text, qualifier, sender):
    call()
    text("my tap won't stop leaking")
    assert qualifier.transcripts, "message should reach the qualifier"
    assert not any("unsubscribed" in b for b in sender.to(CALLER))


def test_opt_out_survives_failed_confirmation(call, text, sender, db):
    call()
    sender.fail_for.add(CALLER)  # e.g. Twilio already blocked the number (error 21610)
    text("STOP")
    assert conversations(db)[-1].status == "opted_out"
    assert "opted_out" in events(db)


def test_opt_out_confirmation_is_strictly_factual():
    # Spam Act 2003: the confirmation must not carry marketing. Pin the exact wording.
    from app.templates import opt_out_confirmation
    assert opt_out_confirmation() == "You have been unsubscribed and will receive no further messages."
