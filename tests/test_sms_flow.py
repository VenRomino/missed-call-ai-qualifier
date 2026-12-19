from app.models import Client
from app.qualifier import LeadDetails
from tests.conftest import CALLER, TRADIE, conversations, events


def lead(job=None, suburb=None, urgency=None, q=None):
    return LeadDetails(job_summary=job, suburb=suburb, urgency=urgency, next_question=q)


def test_full_qualification_in_one_reply(call, text, qualifier, sender, db):
    qualifier.queue = [lead("Burst pipe", "Liverpool", "today")]
    call()
    text("Burst pipe in Liverpool, need someone today")
    assert sender.to(CALLER)[-1] == (
        "Thanks, passed those details onto Glenfield Plumbing - they'll call you back shortly."
    )
    assert sender.to(TRADIE) == ["NEW LEAD (today): Burst pipe in Liverpool. Call +61400111222"]
    conv = conversations(db)[0]
    assert conv.status == "completed" and conv.ai_turns_used == 0


def test_follow_up_question_then_complete(call, text, qualifier, sender, db):
    qualifier.queue = [
        lead("Blocked drain", "Casula", None, "Thanks! Do you need someone today, this week or a quote?"),
        lead("Blocked drain", "Casula", "this week"),
    ]
    call()
    text("blocked drain in casula")
    assert sender.to(CALLER)[-1].startswith("Thanks! Do you need someone today")
    text("this week is fine")
    assert sender.to(TRADIE) == ["NEW LEAD (this week): Blocked drain in Casula. Call +61400111222"]
    conv = conversations(db)[0]
    assert conv.ai_turns_used == 1 and conv.status == "completed"
    # The qualifier saw the whole thread, first-touch included.
    speakers = [s for s, _ in qualifier.transcripts[-1]]
    assert speakers == ["business", "caller", "business", "caller"]


def test_three_reply_cap_hands_over_whatever_we_have(call, text, qualifier, sender, db):
    qualifier.queue = [lead(q="What do you need done?")] * 4
    call()
    for reply in ("hi", "hello", "um", "are you there"):
        text(reply)
    conv = conversations(db)[0]
    assert conv.ai_turns_used == 3
    assert conv.status == "completed"
    ai_questions = [b for b in sender.to(CALLER) if b == "What do you need done?"]
    assert len(ai_questions) == 3
    assert sender.to(TRADIE) == [
        "NEW LEAD (urgency unknown): Details incomplete in Suburb unknown. Call +61400111222"
    ]


def test_messages_after_completion_are_forwarded_raw(call, text, qualifier, sender):
    qualifier.queue = [lead("Hot water system", "Prestons", "quote")]
    call()
    text("hot water quote prestons")
    calls_before = len(qualifier.transcripts)
    text("also the gate code is 1234")
    assert len(qualifier.transcripts) == calls_before  # Claude not invoked
    assert sender.to(TRADIE)[-1] == "From +61400111222: also the gate code is 1234"


def test_photo_is_noted_not_relayed(call, text, qualifier, sender):
    qualifier.queue = [lead("Leaking tap", "Moorebank", "today")]
    call()
    text("see photo", num_media=1)
    assert sender.to(TRADIE)[-1].endswith("[Caller sent a photo - call back to view]")


def test_tradie_reply_is_ignored(call, text, qualifier, sender, db):
    call()
    text("on my way to them now", caller=TRADIE)
    assert qualifier.transcripts == []
    assert "tradie_reply_ignored" in events(db)
    assert sender.to(TRADIE) == []


def test_text_without_missed_call_starts_a_conversation(text, qualifier, sender, db):
    qualifier.queue = [lead("Gas leak smell", "Ingleburn", "today")]
    text("smell gas in ingleburn, need help today")
    assert sender.to(TRADIE) == ["NEW LEAD (today): Gas leak smell in Ingleburn. Call +61400111222"]
    assert conversations(db)[0].status == "completed"


def test_qualifier_crash_falls_back_to_plain_question(call, text, qualifier, sender, db):
    def boom(*args):
        raise RuntimeError("anthropic down")
    qualifier.extract = boom
    call()
    text("need a plumber")
    assert sender.to(CALLER)[-1] == "Thanks! What do you need done?"
    assert conversations(db)[0].ai_turns_used == 1


def test_hard_cap_stops_ai_but_still_alerts_tradie(call, text, qualifier, sender, db):
    client = db.query(Client).one()
    client.monthly_outbound_cap = 1  # first-touch uses it up
    db.commit()
    call()
    text("burst pipe")
    assert qualifier.transcripts == []
    assert sender.to(TRADIE) == ["NEW LEAD (urgency unknown): burst pipe in Suburb unknown. Call +61400111222"]
    assert "cap_reached_handover" in events(db)
    assert not any("passed those details" in b for b in sender.to(CALLER))


def test_soft_alert_fires_once_a_month(call, text, qualifier, sender, db, app, caplog):
    client = db.query(Client).one()
    client.soft_alert_threshold = 2
    db.commit()
    qualifier.queue = [lead("Leak", "Glenfield", "today")]
    call()
    with caplog.at_level("WARNING"):
        text("leak glenfield today")
        call(caller="+61400999888")
    alerts = [r for r in caplog.records if "ADMIN ALERT" in r.getMessage()]
    assert len(alerts) == 1
    db.expire_all()
    assert db.query(Client).one().soft_alert_sent_for is not None
