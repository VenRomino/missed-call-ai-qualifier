"""Every SMS and voice line the system sends, word for word from the locked spec."""

from datetime import datetime
from zoneinfo import ZoneInfo

from app.gsm7 import truncate_gsm7

TRADIE_SMS_MAX = 306  # tradie-facing texts may use 2 segments, never more


def first_touch(business: str) -> str:
    return (
        f"Hi, it's {business} - sorry we missed your call! Reply with what you need done "
        f"& your suburb so we can get back to you. Reply STOP to opt out."
    )


def closing(business: str) -> str:
    return f"Thanks, passed those details onto {business} - they'll call you back shortly."


def opt_out_confirmation() -> str:
    return "You have been unsubscribed and will receive no further messages."


def photo_note() -> str:
    return "[Caller sent a photo - call back to view]"


def new_lead(urgency: str | None, job: str | None, suburb: str | None, caller: str, has_photo: bool) -> str:
    text = (
        f"NEW LEAD ({urgency or 'urgency unknown'}): {job or 'Details incomplete'} "
        f"in {suburb or 'Suburb unknown'}. Call {caller}"
    )
    if has_photo:
        text += " " + photo_note()
    return truncate_gsm7(text, TRADIE_SMS_MAX)


def partial_lead(job: str | None, suburb: str | None, caller: str, has_photo: bool) -> str:
    text = (
        f"PARTIAL LEAD: {job or 'Details incomplete'} in {suburb or 'Suburb unknown'}. "
        f"Caller stopped replying - call {caller}"
    )
    if has_photo:
        text += " " + photo_note()
    return truncate_gsm7(text, TRADIE_SMS_MAX)


def forwarded_reply(caller: str, body: str, has_photo: bool) -> str:
    text = f"From {caller}: {body}"
    if has_photo:
        text += " " + photo_note()
    return truncate_gsm7(text, TRADIE_SMS_MAX)


def untextable_alert(when_utc: datetime, tz: str) -> str:
    local = when_utc.replace(tzinfo=ZoneInfo("UTC")).astimezone(ZoneInfo(tz))
    stamp = local.strftime("%-I:%M%p %a %-d %b").replace("AM", "am").replace("PM", "pm")
    return f"Missed call from Private/Landline number at {stamp} - unable to auto-text."


def voice_greeting(business: str) -> str:
    return f"Hi, you've reached {business}. We're on a job - we're texting you now."


def voice_greeting_no_text(business: str) -> str:
    """For callers we can't or mustn't text (private, landline, opted out)."""
    return f"Hi, you've reached {business}. We're on a job - please try again shortly."
