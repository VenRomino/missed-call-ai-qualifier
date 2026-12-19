"""Twilio webhooks: /webhooks/voice (forwarded missed calls) and /webhooks/sms."""

import logging

from fastapi import APIRouter, BackgroundTasks, Depends, Request, Response
from sqlalchemy import select
from twilio.twiml.messaging_response import MessagingResponse
from twilio.twiml.voice_response import VoiceResponse

from app import templates
from app.calls import handle_missed_call, log_event
from app.conversation import handle_inbound_sms
from app.deps import Deps
from app.jobs import run_for_client
from app.models import Client
from app.outbound import is_opted_out
from app.phone import is_textable_au_mobile
from app.security import twilio_form

log = logging.getLogger(__name__)
router = APIRouter(prefix="/webhooks")


def xml(twiml) -> Response:
    return Response(content=str(twiml), media_type="application/xml")


def get_deps(request: Request) -> Deps:
    return request.app.state.deps


@router.post("/voice")
async def voice(
    background: BackgroundTasks,
    form: dict = Depends(twilio_form),
    deps: Deps = Depends(get_deps),
) -> Response:
    caller = form.get("From", "")
    resp = VoiceResponse()
    with deps.session_factory() as db:
        client = db.scalar(select(Client).where(
            Client.twilio_number == form.get("To", ""), Client.is_active.is_(True)))
        if client is None:
            log.warning("voice webhook for unknown or inactive number")
            resp.hangup()
            return xml(resp)

        # Guardrail 1: some carriers present the tradie's own number on a forwarded call.
        if caller == client.tradie_mobile:
            log_event(db, client, "carrier_self_loop", caller, detail=form.get("ForwardedFrom"))
            db.commit()
            resp.hangup()
            return xml(resp)

        will_text = is_textable_au_mobile(caller) and not is_opted_out(db, client, caller)
        name, client_id = client.business_sms_name, client.id

    line = templates.voice_greeting(name) if will_text else templates.voice_greeting_no_text(name)
    resp.say(line, voice=deps.settings.twilio_voice, language="en-AU")
    resp.hangup()  # no voicemail recording in the MVP
    background.add_task(run_for_client, deps, client_id, handle_missed_call, caller)
    return xml(resp)


@router.post("/sms")
async def sms(
    background: BackgroundTasks,
    form: dict = Depends(twilio_form),
    deps: Deps = Depends(get_deps),
) -> Response:
    sender = form.get("From", "")
    with deps.session_factory() as db:
        client = db.scalar(select(Client).where(
            Client.twilio_number == form.get("To", ""), Client.is_active.is_(True)))
        if client is None:
            log.warning("sms webhook for unknown or inactive number")
            return xml(MessagingResponse())

        # Guardrail 1: the tradie replying to a lead alert lands on this number too.
        if sender == client.tradie_mobile:
            log_event(db, client, "tradie_reply_ignored", sender)
            db.commit()
            return xml(MessagingResponse())
        client_id = client.id

    num_media = int(form.get("NumMedia", "0") or 0)
    background.add_task(run_for_client, deps, client_id, handle_inbound_sms,
                        sender, form.get("Body", ""), num_media)
    return xml(MessagingResponse())
