"""Fixed business rules from the locked MVP spec (00_locked_mvp_spec.md, v1.1).

Kept in one place so every guardrail is easy to find, review and test.
"""

DEDUP_COOLDOWN_MINUTES = 30          # repeat calls inside this window get no new first-touch SMS
MAX_AI_REPLIES = 3                   # Claude-written questions per conversation
AI_REPLY_MAX_CHARS = 155             # every AI reply must fit one GSM-7 segment with headroom
PARTIAL_LEAD_TIMEOUT_MINUTES = 5     # caller went quiet mid-qualification -> partial lead to tradie
SESSION_EXPIRY_HOURS = 24            # conversations older than this are closed
BUSINESS_NAME_MAX_CHARS = 28         # keeps the first-touch SMS at <= 160 chars

DEFAULT_MONTHLY_OUTBOUND_CAP = 450   # hard circuit breaker: non-essential SMS paused
DEFAULT_SOFT_ALERT_THRESHOLD = 350   # founder gets an alert

URGENCY_VALUES = ("today", "this week", "quote")
