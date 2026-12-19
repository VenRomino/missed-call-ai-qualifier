"""Spam Act 2003 opt-out detection.

Two kinds of match:
  * the whole message is a keyword (STOP, STOPALL, UNSUBSCRIBE, CANCEL, END, QUIT)
  * the message contains an explicit phrase ("stop texting", "opt out", "don't text" ...)

A bare "stop" inside a sentence is NOT an opt-out: "my tap won't stop leaking" is a lead.
"""

import re

EXACT_KEYWORDS = {"stop", "stopall", "unsubscribe", "cancel", "end", "quit"}
PHRASES = (
    "stop texting",
    "stop messaging",
    "stop sms",
    "opt out",
    "opt-out",
    "do not text",
    "dont text",
)
_PHRASE_RES = [(p, re.compile(r"(?<![a-z])" + re.escape(p) + r"(?![a-z])")) for p in PHRASES]


def _normalize(body: str) -> str:
    text = body.lower().replace("’", "").replace("'", "")
    return " ".join(text.split())


def detect_opt_out(body: str) -> str | None:
    """Return the keyword or phrase that matched, or None."""
    text = _normalize(body)
    bare = text.strip(" .!?,")
    if bare in EXACT_KEYWORDS:
        return bare.upper()
    for phrase, pattern in _PHRASE_RES:
        if pattern.search(text):
            return phrase
    return None
