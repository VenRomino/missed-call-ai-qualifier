from app.models import Client
from tests.conftest import CALLER, TRADIE, TWILIO_NUMBER, age_conversation, conversations, events


def test_missed_call_greets_hangs_up_and_texts(call, sender, db):
    resp = call()
    assert resp.status_code == 200
    assert resp.headers["content-type"].startswith("application/xml")
    assert 'voice="Polly.Olivia-Neural"' in resp.text
    assert "We're on a job - we're texting you now." in resp.text
    assert "<Hangup />" in resp.text
    assert "<Record" not in resp.text  # no voicemail in the MVP
    assert sender.to(CALLER) == [
        "Hi, it's Glenfield Plumbing - sorry we missed your call! Reply with what you need done "
        "& your suburb so we can get back to you. Reply STOP to opt out."
    ]
    conv = conversations(db)[0]
    assert conv.status == "active" and conv.last_call_at is not None


def test_self_loop_from_tradie_number_never_texts(call, sender, db):
    resp = call(caller=TRADIE)
    assert "<Say" not in resp.text and "<Hangup />" in resp.text
    assert sender.sent == []
    assert events(db) == ["carrier_self_loop"]


def test_unknown_twilio_number_hangs_up(call, sender):
    resp = call(to="+61499999999")
    assert "<Hangup />" in resp.text and sender.sent == []


def test_inactive_client_is_ignored(call, sender, db):
    client = db.query(Client).one()
    client.is_active = False
    db.commit()
    call()
    assert sender.sent == []


def test_landline_and_private_callers_alert_the_tradie(call, sender, db):
    for number in ("+61298765432", "anonymous", "+266696687", ""):
        resp = call(caller=number)
        assert "texting you now" not in resp.text
    alerts = sender.to(TRADIE)
    assert len(alerts) == 4
    assert all(a.startswith("Missed call from Private/Landline number at ") for a in alerts)
    assert all(a.endswith(" - unable to auto-text.") for a in alerts)
    assert events(db).count("untextable_call") == 4


def test_repeat_call_within_30_minutes_is_deduplicated(call, sender, db):
    call()
    call()
    call()
    assert len(sender.to(CALLER)) == 1
    assert events(db).count("dedup_suppressed") == 2


def test_completed_caller_calling_back_after_30_minutes_gets_fresh_thread(call, sender, db):
    call()
    conv = conversations(db)[0]
    conv.status = "completed"
    db.commit()
    age_conversation(db, conv, minutes=31)
    call()
    assert len(sender.to(CALLER)) == 2
    assert len(conversations(db)) == 2


def test_repeat_call_mid_qualification_keeps_the_thread(call, sender, db):
    call()
    age_conversation(db, conversations(db)[0], minutes=45)
    call()
    assert len(sender.to(CALLER)) == 1
    assert "repeat_call_active" in events(db)
    assert len(conversations(db)) == 1


def test_call_next_week_starts_a_new_conversation(call, sender, db):
    call()
    age_conversation(db, conversations(db)[0], days=7)
    call()
    convs = conversations(db)
    assert [c.status for c in convs] == ["expired", "active"]
    assert len(sender.to(CALLER)) == 2


def test_forwarded_from_is_logged_on_self_loop(call, db):
    call(caller=TRADIE, ForwardedFrom=TRADIE)
    from sqlalchemy import select
    from app.models import Event
    assert db.scalar(select(Event.detail)) == TRADIE
