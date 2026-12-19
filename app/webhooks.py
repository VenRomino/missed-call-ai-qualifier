"""Twilio webhooks: /webhooks/voice (forwarded missed calls) and /webhooks/sms."""

import logging

from fastapi import APIRouter, Depends, Request, Response
from sqlalchemy import select
from twilio.twiml.messaging_response import MessagingResponse
from twilio.twiml.voice_response import VoiceResponse

from app.models import Client
from app.security import twilio_form

log = logging.getLogger(__name__)
router = APIRouter(prefix="/webhooks")


def xml(twiml) -> Response:
    return Response(content=str(twiml), media_type="application/xml")


def find_client(request: Request, twilio_number: str) -> Client | None:
    with request.app.state.session_factory() as db:
        return db.scalar(
            select(Client).where(Client.twilio_number == twilio_number, Client.is_active.is_(True))
        )


@router.post("/voice")
async def voice(request: Request, form: dict = Depends(twilio_form)) -> Response:
    resp = VoiceResponse()
    client = find_client(request, form.get("To", ""))
    if client is None:
        log.warning("voice webhook for unknown number")
    resp.hangup()
    return xml(resp)


@router.post("/sms")
async def sms(request: Request, form: dict = Depends(twilio_form)) -> Response:
    client = find_client(request, form.get("To", ""))
    if client is None:
        log.warning("sms webhook for unknown number")
    return xml(MessagingResponse())
