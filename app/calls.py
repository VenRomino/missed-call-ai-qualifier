"""Missed-call handling: the work done after Twilio receives a forwarded call."""

import logging
from datetime import datetime, timedelta

from sqlalchemy import select
from sqlalchemy.orm import Session

from app import rules, templates
from app.deps import Deps
from app.models import Client, Conversation, Event
from app.outbound import is_opted_out, send_sms
from app.phone import is_textable_au_mobile, mask

log = logging.getLogger(__name__)


def log_event(db: Session, client: Client | None, kind: str, caller: str | None, detail: str | None = None) -> None:
    db.add(Event(client_id=client.id if client else None, kind=kind, caller_number=caller, detail=detail))
    log.info("event=%s client=%s caller=%s", kind, client.id if client else None, mask(caller))


def latest_conversation(db: Session, client: Client, caller: str) -> Conversation | None:
    return db.scalar(
        select(Conversation)
        .where(Conversation.client_id == client.id, Conversation.caller_number == caller)
        .order_by(Conversation.created_at.desc(), Conversation.id.desc())
        .limit(1)
    )


def is_expired(conv: Conversation, now: datetime) -> bool:
    return conv.created_at < now - timedelta(hours=rules.SESSION_EXPIRY_HOURS)


def handle_missed_call(db: Session, deps: Deps, client: Client, caller: str, now: datetime) -> None:
    if caller == client.tradie_mobile:  # also checked in the webhook; never text the tradie as a lead
        log_event(db, client, "carrier_self_loop", caller)
        return

    if not is_textable_au_mobile(caller):
        log_event(db, client, "untextable_call", caller)
        send_sms(
            db, deps, client, client.tradie_mobile,
            templates.untextable_alert(now, deps.settings.timezone),
            role="tradie", now=now,
        )
        return

    if is_opted_out(db, client, caller):
        log_event(db, client, "call_from_opted_out", caller)
        return

    conv = latest_conversation(db, client, caller)
    if conv is not None and conv.last_call_at is not None and \
            conv.last_call_at >= now - timedelta(minutes=rules.DEDUP_COOLDOWN_MINUTES):
        conv.last_call_at = now
        log_event(db, client, "dedup_suppressed", caller)
        return

    if conv is not None and conv.status == "active":
        if is_expired(conv, now):
            conv.status = "expired"
        else:
            # Mid-qualification and they rang again: keep the thread, don't restart it.
            conv.last_call_at = now
            log_event(db, client, "repeat_call_active", caller)
            return

    conv = Conversation(client_id=client.id, caller_number=caller, status="active",
                        last_call_at=now, created_at=now)
    db.add(conv)
    db.flush()
    send_sms(db, deps, client, caller, templates.first_touch(client.business_sms_name),
             role="caller", now=now, conversation=conv)
