"""Inbound SMS handling: the 3-reply qualification loop."""

import logging
from datetime import datetime, timedelta

from sqlalchemy import select
from sqlalchemy.orm import Session

from app import rules, templates
from app.calls import is_expired, latest_conversation, log_event
from app.deps import Deps
from app.models import Client, Conversation, Message, OptOut
from app.opt_out import detect_opt_out
from app.outbound import cap_reached, is_opted_out, send_sms
from app.qualifier import FALLBACK_QUESTIONS, LeadDetails

log = logging.getLogger(__name__)


def transcript_for(db: Session, conv: Conversation) -> list[tuple[str, str]]:
    rows = db.scalars(
        select(Message)
        .where(Message.conversation_id == conv.id, Message.recipient_role == "caller")
        .order_by(Message.created_at, Message.id)
    )
    return [("caller" if m.direction == "inbound" else "business", m.body) for m in rows]


def open_conversation(db: Session, client: Client, caller: str, now: datetime) -> Conversation:
    """The caller's conversation from the last 24h, or a fresh one (e.g. they texted
    the number directly, or the old thread expired)."""
    conv = latest_conversation(db, client, caller)
    if conv is not None and not is_expired(conv, now) and conv.status != "expired":
        return conv
    if conv is not None and conv.status == "active":
        conv.status = "expired"
    conv = Conversation(client_id=client.id, caller_number=caller, status="active",
                        created_at=now, last_message_at=now)
    db.add(conv)
    db.flush()
    return conv


def merge(conv: Conversation, details: LeadDetails) -> None:
    conv.job_summary = details.job_summary or conv.job_summary
    conv.suburb = details.suburb or conv.suburb
    conv.urgency = details.urgency or conv.urgency


def complete(db: Session, deps: Deps, client: Client, conv: Conversation, now: datetime) -> None:
    send_sms(db, deps, client, conv.caller_number, templates.closing(client.business_sms_name),
             role="caller", now=now, conversation=conv, essential=False)
    send_sms(db, deps, client, client.tradie_mobile,
             templates.new_lead(conv.urgency, conv.job_summary, conv.suburb, conv.caller_number, conv.has_photo),
             role="tradie", now=now, conversation=conv)
    conv.status = "completed"


def qualify(db: Session, deps: Deps, client: Client, conv: Conversation) -> LeadDetails:
    if deps.qualifier is None:
        return LeadDetails(next_question=FALLBACK_QUESTIONS["job_summary"])
    try:
        return deps.qualifier.extract(client.business_sms_name, client.trade_type, transcript_for(db, conv))
    except Exception:
        log.exception("qualifier failed; using fallback question")
        return LeadDetails(next_question=FALLBACK_QUESTIONS["job_summary"])


def handle_opt_out(db: Session, deps: Deps, client: Client, caller: str, body: str,
                   keyword: str, now: datetime) -> None:
    conv = latest_conversation(db, client, caller)
    if conv is not None and not is_expired(conv, now):
        db.add(Message(conversation_id=conv.id, client_id=client.id, direction="inbound",
                       recipient_role="caller", body=body, segments=1, created_at=now))
        conv.status = "opted_out"
    if is_opted_out(db, client, caller):
        return  # already unsubscribed: one confirmation only, ever
    db.add(OptOut(client_id=client.id, caller_number=caller, keyword=keyword, created_at=now))
    db.flush()
    log_event(db, client, "opted_out", caller, detail=keyword)
    send_sms(db, deps, client, caller, templates.opt_out_confirmation(), role="caller",
             now=now, conversation=conv, bypass_opt_out=True)


def handle_inbound_sms(
    db: Session, deps: Deps, client: Client, caller: str, body: str, num_media: int, now: datetime
) -> None:
    keyword = detect_opt_out(body)
    if keyword:
        handle_opt_out(db, deps, client, caller, body, keyword, now)
        return
    if is_opted_out(db, client, caller):
        log_event(db, client, "message_from_opted_out", caller)
        return

    conv = open_conversation(db, client, caller, now)
    db.add(Message(conversation_id=conv.id, client_id=client.id, direction="inbound",
                   recipient_role="caller", body=body, segments=1, created_at=now))
    conv.last_message_at = now
    if num_media > 0:
        conv.has_photo = True  # never relay MMS (US$0.35 each); tell the tradie instead

    if conv.status != "active":
        # Thread already finished (completed or timed out): pass the text straight on.
        send_sms(db, deps, client, client.tradie_mobile,
                 templates.forwarded_reply(caller, body, num_media > 0),
                 role="tradie", now=now, conversation=conv)
        log_event(db, client, "reply_forwarded_raw", caller)
        return

    if cap_reached(db, deps, client, now):
        # Hard cap: no more Claude calls or questions. Hand over what we have.
        conv.job_summary = conv.job_summary or body[:60]
        log_event(db, client, "cap_reached_handover", caller)
        complete(db, deps, client, conv, now)
        return

    details = qualify(db, deps, client, conv)
    merge(conv, details)

    if (conv.job_summary and conv.suburb and conv.urgency) or conv.ai_turns_used >= rules.MAX_AI_REPLIES:
        complete(db, deps, client, conv, now)
        return

    question = details.next_question or FALLBACK_QUESTIONS["job_summary"]
    if send_sms(db, deps, client, caller, question, role="caller", now=now,
                conversation=conv, essential=False):
        conv.ai_turns_used += 1
