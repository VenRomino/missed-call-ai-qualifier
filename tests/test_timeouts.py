from datetime import timedelta

from app.models import utcnow
from app.qualifier import LeadDetails
from app.timeouts import run_timeouts
from tests.conftest import CALLER, TRADIE, age_conversation, conversations


def tick(app, db, minutes=0, hours=0):
    result = run_timeouts(db, app.state.deps, utcnow() + timedelta(minutes=minutes, hours=hours))
    db.commit()
    return result


def test_partial_lead_after_five_quiet_minutes(app, call, text, qualifier, sender, db):
    qualifier.queue = [LeadDetails(job_summary="Leaking tap", next_question="What suburb are you in?")]
    call()
    text("leaking tap")
    assert tick(app, db, minutes=4)["partial_alerts"] == 0
    assert tick(app, db, minutes=6)["partial_alerts"] == 1
    assert sender.to(TRADIE) == [
        "PARTIAL LEAD: Leaking tap in Suburb unknown. Caller stopped replying - call +61400111222"
    ]
    conv = conversations(db)[0]
    assert conv.status == "timed_out" and conv.partial_alert_sent
    assert tick(app, db, minutes=20)["partial_alerts"] == 0  # sent once only


def test_no_partial_alert_if_caller_never_replied(app, call, sender, db):
    call()
    tick(app, db, minutes=30)
    assert sender.to(TRADIE) == []
    assert tick(app, db, hours=25)["expired"] == 1
    assert sender.to(TRADIE) == []
    assert conversations(db)[0].status == "expired"


def test_reply_after_timeout_is_forwarded_raw(app, call, text, qualifier, sender, db):
    qualifier.queue = [LeadDetails(job_summary="Leaking tap", next_question="What suburb are you in?")]
    call()
    text("leaking tap")
    tick(app, db, minutes=6)
    calls_before = len(qualifier.transcripts)
    text("sorry, Campbelltown")
    assert len(qualifier.transcripts) == calls_before
    assert sender.to(TRADIE)[-1] == "From +61400111222: sorry, Campbelltown"


def test_expired_thread_restarts_on_new_text(app, call, text, qualifier, db):
    call()
    age_conversation(db, conversations(db)[0], hours=25)
    tick(app, db)
    text("hi, still need a plumber")
    convs = conversations(db)
    assert [c.status for c in convs][0] == "expired"
    assert len(convs) == 2
