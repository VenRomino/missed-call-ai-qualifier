"""Background checks, run every 60 seconds by the worker in app.main.

1. Partial leads: the caller answered at least once, we asked a follow-up, and they
   went quiet for 5 minutes. Send the tradie what we have so no lead is stranded.
2. Session expiry: active conversations older than 24 hours are closed silently, so a
   call next week starts a fresh thread.
"""

import asyncio
import logging
from datetime import datetime, timedelta

from sqlalchemy import select
from sqlalchemy.orm import Session

from app import rules, templates
from app.deps import Deps
from app.models import Client, Conversation, utcnow
from app.outbound import send_sms

log = logging.getLogger(__name__)


def run_timeouts(db: Session, deps: Deps, now: datetime) -> dict[str, int]:
    stale = db.scalars(
        select(Conversation).where(
            Conversation.status == "active",
            Conversation.ai_turns_used >= 1,
            Conversation.partial_alert_sent.is_(False),
            Conversation.last_message_at < now - timedelta(minutes=rules.PARTIAL_LEAD_TIMEOUT_MINUTES),
        )
    ).all()
    for conv in stale:
        client = db.get(Client, conv.client_id)
        if client is None or not client.is_active:
            continue
        send_sms(
            db, deps, client, client.tradie_mobile,
            templates.partial_lead(conv.job_summary, conv.suburb, conv.caller_number, conv.has_photo),
            role="tradie", now=now, conversation=conv,
        )
        conv.partial_alert_sent = True
        conv.status = "timed_out"

    expired = db.scalars(
        select(Conversation).where(
            Conversation.status == "active",
            Conversation.created_at < now - timedelta(hours=rules.SESSION_EXPIRY_HOURS),
        )
    ).all()
    for conv in expired:
        conv.status = "expired"

    return {"partial_alerts": len(stale), "expired": len(expired)}


def run_once(deps: Deps) -> dict[str, int]:
    with deps.session_factory() as db:
        try:
            result = run_timeouts(db, deps, utcnow())
            db.commit()
            return result
        except Exception:
            db.rollback()
            raise


async def worker_loop(deps: Deps) -> None:
    interval = deps.settings.worker_interval_seconds
    log.info("timeout worker started (every %ss)", interval)
    while True:
        try:
            result = await asyncio.to_thread(run_once, deps)
            if any(result.values()):
                log.info("timeout worker: %s", result)
        except Exception:
            log.exception("timeout worker run failed")
        await asyncio.sleep(interval)
