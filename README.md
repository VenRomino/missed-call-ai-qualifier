# Missed-call AI lead qualifier

A missed-call text-back service for Australian tradies. When a plumber can't answer
because they're under a house, the call forwards to a Twilio number. Within seconds the
caller gets a text in the business's name. A short Claude Haiku SMS conversation then
collects the job, the suburb and how urgent it is, and the plumber gets a one-line lead
summary by SMS.

There's no app, dashboard or login for the tradie. Everything arrives as a normal text
message.

```
Caller rings 0412... -> no answer -> *61* forward -> Twilio +614 number
   -> "Hi, you've reached Glenfield Plumbing. We're on a job - we're texting you now."
   -> SMS: "Hi, it's Glenfield Plumbing - sorry we missed your call! Reply with what you need..."
   <- "burst pipe in liverpool"
   -> "Thanks! Do you need someone today, this week, or just a quote?"
   <- "today"
   -> "Thanks, passed those details onto Glenfield Plumbing - they'll call you back shortly."
Tradie's phone: "NEW LEAD (today): Burst pipe in Liverpool. Call +61400111222"
```

Stack: Python 3.12, FastAPI, SQLAlchemy 2 on PostgreSQL (Railway), Twilio Programmable
Voice + SMS, and the Anthropic API (`claude-haiku-5-5`).

## Engineering problems worth reading about

The spec is short. Most of the work is in the guardrails around it:

| Problem | What could go wrong | What the code does |
| --- | --- | --- |
| **SMS encoding** | One emoji or curly quote switches an SMS from GSM-7 (160 chars) to UCS-2 (70 chars), so a 150-char text bills as 3 segments. LLMs love typographic punctuation. | Every outbound body goes through `sanitize_gsm7()` (`app/gsm7.py`). The business name is capped at 28 GSM-7 chars at onboarding, so the first text is at most 160. Tests check the maths. |
| **Carrier caller ID** | After `*61*` forwarding, some carriers show the tradie's own number as the caller. The system would then text the tradie as a "lead", and could loop. | The first check on both webhooks is `From == tradie_mobile` (`carrier_self_loop` / `tradie_reply_ignored`). Twilio's `ForwardedFrom` is logged for the carrier tests. |
| **Untextable callers** | Private numbers and landlines can't receive SMS, but Twilio still bills the attempt. | Only `^\+614\d{8}$` is texted. Anything else gets a different voice line and an alert to the tradie. |
| **Spam Act 2003 opt-outs** | Matching any "stop" would unsubscribe "my tap won't stop leaking". Matching only exact `STOP` misses "please stop texting me". | Exact keywords on the whole message, plus explicit phrases with word boundaries (`app/opt_out.py`). One confirmation per number. Every later text and call is blocked. |
| **LLM cost and latency** | An open-ended chat can loop, run up tokens and SMS, or wander off-script. | Code decides when the conversation ends, not the model: at most 3 AI questions, low effort with a `max_tokens` cap, a forced `record_lead` tool call, and output validated in code with deterministic fallback questions. Claude runs in a background task, so a slow API never delays Twilio's webhook. |
| **Prompt injection by SMS** | Callers can type anything. | Caller text is sent as a quoted transcript, never as instructions. The model can only fill four fields, and the code validates and length-limits each one. |
| **Stranded leads** | A caller answers once and goes quiet, so the plumber never hears about it. | A worker runs every 60 seconds and sends a `PARTIAL LEAD` after 5 quiet minutes, then closes the thread. Silent threads expire after 24 hours. |
| **Runaway SMS spend** | A bot or spam loop texting the number thousands of times. | 30-minute cooldown per caller, a 350-segment monthly alert to the founder, and a 450-segment hard cap that pauses AI questions while still passing leads to the tradie. |
| **Spoofed webhooks** | Anyone who finds the URL could POST fake calls and run up SMS charges. | `X-Twilio-Signature` is validated on every request, against the public URL, because Railway's proxy changes the URL the app sees. |

## How it's organised

```
app/
  main.py          app factory, lifespan worker, /health
  webhooks.py      /webhooks/voice and /webhooks/sms (fast: TwiML first, work after)
  calls.py         missed-call handling: self-loop, untextable, dedupe, first-touch
  conversation.py  inbound SMS: opt-out, 3-reply qualification, completion, raw forward
  qualifier.py     Claude Haiku call, tool schema, output validation, fallbacks
  timeouts.py      5-minute partial leads and 24-hour expiry
  outbound.py      the only path to send an SMS: sanitize, opt-out, cap, log, alert
  opt_out.py       keyword and phrase detection
  gsm7.py          GSM-7 sanitizer and segment counting
  templates.py     every SMS and voice line, word for word from the spec
  rules.py         every numeric rule in one place
  models.py        clients, conversations, messages, opt_outs, events
scripts/           init_db, add_client (onboarding), dump_schema
sql/schema.sql     generated PostgreSQL DDL
docs/              architecture, telecom notes, unit economics
tests/             83 pytest tests, no network or credentials needed
```

More detail: [docs/architecture.md](docs/architecture.md),
[docs/telecom-notes.md](docs/telecom-notes.md), [docs/unit-economics.md](docs/unit-economics.md).

## Run it locally

```bash
python3.12 -m venv .venv && source .venv/bin/activate
pip install -r requirements-dev.txt
pytest                      # 83 tests, ~2 seconds

cp .env.example .env        # fill in keys; DATABASE_URL can stay sqlite for a quick try
python -m scripts.init_db
python -m scripts.add_client --name "Glenfield Plumbing" --trade plumber \
    --twilio-number +61488000111 --tradie-mobile "0412 345 678"
uvicorn app.main:app --reload
```

To drive the webhooks by hand, set `VALIDATE_TWILIO_SIGNATURE=false` locally (never in
production) and post form data:

```bash
curl -X POST localhost:8000/webhooks/voice -d From=+61400111222 -d To=+61488000111
curl -X POST localhost:8000/webhooks/sms -d From=+61400111222 -d To=+61488000111 \
     -d "Body=burst pipe in liverpool" -d NumMedia=0
```

## Live smoke test

Run it where your keys are (for example with `railway run`), so they never leave your
environment:

```bash
railway run python -m scripts.smoke_test --from +61488XXXXXX --to +614YYYYYYYY
```

It writes, reads back and deletes one `events` row; makes one Claude call and prints the
parsed lead and token usage; and sends one SMS to your phone, printing the local and
Twilio-reported segment counts. Use `--skip-db`, `--skip-claude` or `--skip-sms` to run a
part on its own. It exits non-zero if any part fails.

## Deploy on Railway

1. Create a project from this repo and add the PostgreSQL plugin (`DATABASE_URL` is injected).
2. Set the variables from `.env.example`. `PUBLIC_BASE_URL` must be the exact HTTPS URL
   Twilio will call.
3. `railway.json` runs `init_db` and then uvicorn, with a `/health` check and **one
   replica**. The timeout worker runs in-process, so a second replica would send duplicate
   partial-lead alerts.
4. In Twilio, for each `+614` number, set:
   - Voice, "A call comes in": `POST https://<app>/webhooks/voice`
   - Messaging, "A message comes in": `POST https://<app>/webhooks/sms`
5. Set up Twilio Advanced Opt-Out so carrier-level STOP handling doesn't send a second
   confirmation alongside ours (see [telecom notes](docs/telecom-notes.md#opt-out-and-twilio)).

## Onboarding a tradie

`scripts/add_client.py` checks that the business name is GSM-7 and no more than 28
characters, normalises both numbers to `+614...`, and prints the exact first text the
callers will get. On the tradie's phone:

- dial `**61*<twilio number>#` to forward unanswered calls (and `##61#` to undo)
- iPhone: Settings > Phone > Live Voicemail > Off, or the phone catches the call before
  the network forwards it
- postpaid Telstra, Optus or Vodafone only for the MVP

## Claude model and SDK

The qualifier uses `claude-haiku-5-5` through `anthropic>=2.20`. Things to know:

- **No sampling parameters.** SDK 2.x sends API version `2026-10-21`, which rejects
  `temperature`, `top_p` and `top_k` on every model. Consistency comes from the forced
  `record_lead` tool, the enum for urgency and the checks in code.
- **Thinking.** Haiku 5.5 thinks by default and thinking counts against `max_tokens`.
  With a forced tool call the response goes straight to the tool call, so
  `QUALIFIER_EFFORT=low` and `QUALIFIER_MAX_TOKENS=300` leave plenty of headroom.
- **Blocks are read by type.** Any `thinking` block before the `tool_use` block is skipped.
- **Fallbacks.** A `refusal` (Haiku 5.5 has no server-side fallback), a `max_tokens`
  cut-off, a missing tool call or any API error all send a deterministic question
  instead. A half-finished tool call is never trusted.
- Settings use a `QUALIFIER_` prefix so they don't clash with `CLAUDE_*` variables set by
  developer tools.

## Known limits (MVP)

- Two texts from the same caller arriving within a second can both reach Claude. That's
  acceptable at pilot volume, and a row lock on the conversation would fix it.
- The worker is in-process: one replica only.
- No voicemail and no call recording, by design.
- Tested against SQLite in CI. Postgres DDL is generated from the same models, but run a
  smoke test on Railway Postgres before the first pilot.

## Data handling

The service stores only what's needed to route a lead: caller number, job summary, suburb,
urgency and message text. Phone numbers are masked in logs. Secrets live in environment
variables only, and `.env` is git-ignored. The prompt tells Claude never to ask for
payment, Medicare, licence or medical details.
