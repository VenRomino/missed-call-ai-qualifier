"""Twilio webhook signature validation.

Every webhook is checked against X-Twilio-Signature so a spoofed POST can't make us
send (and pay for) SMS. Behind Railway's proxy the request URL the app sees is not
the one Twilio signed, so the URL is rebuilt from PUBLIC_BASE_URL.
"""

from fastapi import HTTPException, Request
from twilio.request_validator import RequestValidator


def signed_url(request: Request, public_base_url: str) -> str:
    url = public_base_url.rstrip("/") + request.url.path
    if request.url.query:
        url += "?" + request.url.query
    return url


async def twilio_form(request: Request) -> dict[str, str]:
    """Parse the form body and reject it unless Twilio signed it."""
    form = await request.form()
    params = {k: str(v) for k, v in form.items()}
    settings = request.app.state.settings
    if settings.validate_twilio_signature:
        signature = request.headers.get("X-Twilio-Signature", "")
        validator = RequestValidator(settings.twilio_auth_token)
        if not signature or not validator.validate(
            signed_url(request, settings.public_base_url), params, signature
        ):
            raise HTTPException(status_code=403, detail="invalid Twilio signature")
    return params
