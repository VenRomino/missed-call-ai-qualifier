"""Australian phone number helpers."""

import re

AU_MOBILE_RE = re.compile(r"^\+614\d{8}$")


def is_textable_au_mobile(number: str | None) -> bool:
    """Only Australian mobiles get an SMS. Landlines (+612/3/7/8), private and
    anonymous callers can't receive one, and texting them wastes a billed send."""
    return bool(number) and bool(AU_MOBILE_RE.match(number))


def normalize_au_mobile(raw: str) -> str:
    """Turn '0412 345 678', '61412345678' or '+61 412 345 678' into '+61412345678'."""
    digits = re.sub(r"\D", "", raw)
    if digits.startswith("04") and len(digits) == 10:
        digits = "61" + digits[1:]
    number = "+" + digits
    if not AU_MOBILE_RE.match(number):
        raise ValueError(f"not an Australian mobile number: {raw!r}")
    return number


def mask(number: str | None) -> str:
    """Hide the middle of a phone number in logs."""
    if not number or len(number) < 8:
        return number or "unknown"
    return number[:5] + "***" + number[-3:]
