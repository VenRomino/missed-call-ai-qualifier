"""GSM-7 encoding guardrails.

One emoji or curly quote switches an SMS from GSM-7 (160 chars per segment) to UCS-2
(70 chars), so a 150-char message would bill as 3 segments instead of 1. Every
outbound SMS goes through sanitize_gsm7() first.
"""

import math
import unicodedata

GSM7_BASIC = set(
    "@£$¥èéùìòÇ\nØø\rÅåΔ_ΦΓΛΩΠΨΣΘΞÆæßÉ !\"#¤%&'()*+,-./0123456789:;<=>?"
    "¡ABCDEFGHIJKLMNOPQRSTUVWXYZÄÖÑÜ§¿abcdefghijklmnopqrstuvwxyzäöñüà"
)
GSM7_EXTENDED = set("^{}\\[~]|€\f")  # each costs 2 characters (escape + char)

REPLACEMENTS = {
    "—": "-",   # em dash
    "–": "-",   # en dash
    "‒": "-",
    "−": "-",
    "‘": "'",
    "’": "'",
    "‚": "'",
    "′": "'",
    "“": '"',
    "”": '"',
    "„": '"',
    "…": "...",
    " ": " ",
    "•": "-",
    "\t": " ",
}

SINGLE_SEGMENT_GSM7 = 160
MULTI_SEGMENT_GSM7 = 153
SINGLE_SEGMENT_UCS2 = 70
MULTI_SEGMENT_UCS2 = 67


def _is_gsm7_char(ch: str) -> bool:
    return ch in GSM7_BASIC or ch in GSM7_EXTENDED


def sanitize_gsm7(text: str) -> str:
    """Return text that encodes as GSM-7: swap typographic punctuation for plain
    equivalents, strip accents GSM-7 lacks, and drop emojis and anything else."""
    out = []
    for ch in text:
        ch = REPLACEMENTS.get(ch, ch)
        if all(_is_gsm7_char(c) for c in ch):
            out.append(ch)
            continue
        # e.g. 'á' -> 'a' + combining accent -> keep the 'a'
        base = "".join(
            c for c in unicodedata.normalize("NFKD", ch) if _is_gsm7_char(c)
        )
        out.append(base)
    cleaned = "".join(out)
    # Emoji removal can leave double spaces behind.
    while "  " in cleaned:
        cleaned = cleaned.replace("  ", " ")
    return cleaned.strip()


def is_gsm7(text: str) -> bool:
    return all(_is_gsm7_char(ch) for ch in text)


def gsm7_length(text: str) -> int:
    """Length in GSM-7 septets (extended characters count twice)."""
    return sum(2 if ch in GSM7_EXTENDED else 1 for ch in text)


def segment_count(text: str) -> int:
    """How many billable SMS segments Twilio will send for this body."""
    if not text:
        return 1
    if is_gsm7(text):
        n = gsm7_length(text)
        return 1 if n <= SINGLE_SEGMENT_GSM7 else math.ceil(n / MULTI_SEGMENT_GSM7)
    units = len(text.encode("utf-16-le")) // 2
    return 1 if units <= SINGLE_SEGMENT_UCS2 else math.ceil(units / MULTI_SEGMENT_UCS2)


def truncate_gsm7(text: str, limit: int) -> str:
    """Cut text to at most `limit` GSM-7 characters, on a word boundary where possible."""
    if gsm7_length(text) <= limit:
        return text
    cut = ""
    for ch in text:
        if gsm7_length(cut + ch) > limit - 3:
            break
        cut += ch
    if " " in cut:
        cut = cut[: cut.rfind(" ")]
    return cut.rstrip(" ,;:-") + "..."
