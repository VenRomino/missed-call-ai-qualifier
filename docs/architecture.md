# Architecture

## Request flow

```mermaid
sequenceDiagram
    participant C as Caller
    participant T as Tradie's mobile
    participant TW as Twilio (+614 number)
    participant API as FastAPI on Railway
    participant DB as Postgres
    participant AI as Claude Haiku

    C->>T: calls 04XX number
    T-->>TW: no answer, *61* forward
    TW->>API: POST /webhooks/voice (signed)
    API->>DB: find client by To, self-loop / textable / opt-out checks
    API-->>TW: TwiML <Say> greeting + <Hangup/>
    Note over API: background task
    API->>DB: dedupe (30 min), new conversation
    API->>TW: first-touch SMS (GSM-7, <=160)
    TW->>C: "Hi, it's Glenfield Plumbing - sorry we missed your call!..."
    C->>TW: "burst pipe in liverpool"
    TW->>API: POST /webhooks/sms (signed)
    API-->>TW: empty TwiML (immediately)
    Note over API: background task
    API->>DB: opt-out check, store inbound
    API->>AI: transcript, forced record_lead tool
    AI-->>API: job, suburb, urgency, next_question
    API->>TW: follow-up question (max 3) or closing text
    API->>TW: NEW LEAD summary to tradie
    TW->>T: "NEW LEAD (today): Burst pipe in Liverpool. Call +614..."
```

Every 60 seconds the worker in `app/timeouts.py` sends `PARTIAL LEAD` alerts for threads
that went quiet for 5 minutes after at least one reply, and expires threads older than
24 hours.

## Conversation states

```mermaid
stateDiagram-v2
    [*] --> active: missed call or first text
    active --> completed: job + suburb + urgency, or 3 AI questions used, or hard cap
    active --> timed_out: 5 min quiet after >= 1 reply (partial lead sent)
    active --> expired: 24 h with no completion (silent)
    active --> opted_out: STOP keyword or phrase
    completed --> [*]
    timed_out --> [*]
    expired --> [*]
    opted_out --> [*]
```

Messages that arrive on a `completed` or `timed_out` thread go straight to the tradie,
without Claude. A call more than 30 minutes after a closed thread, or a text more than
24 hours after the thread started, opens a new `conversations` row.

## Design choices

- **Webhooks answer first, then work.** Twilio needs its TwiML back fast. SMS sends and
  the Claude call run in FastAPI background tasks with their own DB transaction, so a slow
  provider can't time out a webhook.
- **One send path.** `outbound.send_sms()` is the only code that calls Twilio. Sanitizing,
  the opt-out block, the monthly cap, segment logging and usage alerts can't be skipped.
- **The model fills fields and code makes decisions.** Claude never decides whether to
  keep talking. The 3-question cap, completion and hand-over are plain Python, tested
  without the model.
- **Multi-tenant from day one.** Every row carries `client_id`, and the client is found by
  the `To` number. Onboarding a tradie means adding one row and buying one Twilio number.
- **Events table.** Things that send no SMS (self-loops, dedupe hits, untextable calls)
  are logged in `events`. That table also gives the pilot metrics, such as caller reply
  rate.
