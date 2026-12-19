"""The single path every outbound SMS takes.

Order of checks: GSM-7 sanitizing -> opt-out block -> monthly cap -> send -> log -> soft alert.
"""

import logging
from datetime import datetime
from zoneinfo import ZoneInfo

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.deps import Deps
from app.gsm7 import sanitize_gsm7, segment_count
from app.models import Client, Conversation, Message, OptOut
from app.phone import mask

log = logging.getLogger(__name__)


def month_start_utc(now: datetime, tz: str) -> datetime:
    """Start of the current calendar month in the business's time zone, as naive UTC."""
    local = now.replace(tzinfo=ZoneInfo("UTC")).astimezone(ZoneInfo(tz))
    start_local = local.replace(day=1, hour=0, minute=0, second=0, microsecond=0)
    return start_local.astimezone(ZoneInfo("UTC")).replace(tzinfo=None)


def month_outbound_segments(db: Session, client: Client, now: datetime, tz: str) -> int:
    total = db.scalar(
        select(func.coalesce(func.sum(Message.segments), 0)).where(
            Message.client_id == client.id,
            Message.direction == "outbound",
            Message.created_at >= month_start_utc(now, tz),
        )
    )
    return int(total or 0)


def is_opted_out(db: Session, client: Client, number: str) -> bool:
    return db.scalar(
        select(OptOut.id).where(OptOut.client_id == client.id, OptOut.caller_number == number)
    ) is not None


def cap_reached(db: Session, deps: Deps, client: Client, now: datetime) -> bool:
    used = month_outbound_segments(db, client, now, deps.settings.timezone)
    return used >= client.monthly_outbound_cap


def send_sms(
    db: Session,
    deps: Deps,
    client: Client,
    to: str,
    body: str,
    *,
    role: str,
    now: datetime,
    conversation: Conversation | None = None,
    essential: bool = True,
    bypass_opt_out: bool = False,
) -> bool:
    """Send one SMS from the client's Twilio number. Returns False if a guardrail blocked it.

    essential=False marks texts that pause at the monthly hard cap (AI questions, the
    closing thank-you). First-touch texts, tradie lead alerts and opt-out confirmations
    are essential: they are the product, and dedupe already limits them.
    """
    body = sanitize_gsm7(body)
    if role == "caller" and not bypass_opt_out and is_opted_out(db, client, to):
        log.info("blocked SMS to opted-out %s", mask(to))
        return False
    if not essential and cap_reached(db, deps, client, now):
        log.warning("client %s at monthly cap; skipped non-essential SMS", client.id)
        return False

    try:
        sid = deps.sender.send(client.twilio_number, to, body)
    except Exception:
        # e.g. Twilio error 21610 (recipient replied STOP at carrier level). Log and
        # carry on so the rest of the transaction (opt-out rows, status) still commits.
        log.exception("SMS send to %s failed", mask(to))
        return False
    db.add(
        Message(
            conversation_id=conversation.id if conversation else None,
            client_id=client.id,
            direction="outbound",
            recipient_role=role,
            body=body,
            segments=segment_count(body),
            twilio_sid=sid,
            created_at=now,
        )
    )
    if conversation is not None:
        conversation.last_message_at = now
    db.flush()
    _maybe_soft_alert(db, deps, client, now)
    return True


def _maybe_soft_alert(db: Session, deps: Deps, client: Client, now: datetime) -> None:
    tz = deps.settings.timezone
    month = now.replace(tzinfo=ZoneInfo("UTC")).astimezone(ZoneInfo(tz)).strftime("%Y-%m")
    if client.soft_alert_sent_for == month:
        return
    used = month_outbound_segments(db, client, now, tz)
    if used >= client.soft_alert_threshold:
        client.soft_alert_sent_for = month
        deps.alerter.alert(
            f"SMS usage alert: {client.business_sms_name}",
            f"Client {client.id} ({client.business_sms_name}) has used {used} outbound SMS "
            f"segments this month. Soft threshold {client.soft_alert_threshold}, "
            f"hard cap {client.monthly_outbound_cap}.",
        )
