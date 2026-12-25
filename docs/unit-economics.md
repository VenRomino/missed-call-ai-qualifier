# Unit economics (per client, AUD/month)

Assumes about 80 missed calls a month and USD 1 = AUD 0.65. From the locked spec (v1.1).

| Line | AUD / month | Notes |
| --- | ---: | --- |
| Revenue | **+120.00** | month to month, no lock-in |
| Twilio `+614` number | -12.70 | US$8.25 |
| Twilio SMS (~240 out + ~100 in) | -20.15 | US$12.36 out + US$0.75 in, all single-segment GSM-7 |
| Voice greeting (~80 x 5 s) | -0.30 | |
| Claude Haiku 5.5 | -0.10 | about 2 calls per lead; US$0.10 / US$0.50 per M tokens (about 10x cheaper than Haiku 4.5) |
| Railway compute + Postgres share | -3.50 | |
| Stripe AU fees | -2.40 | |
| USD FX conversion | -0.85 | on Twilio and Anthropic bills |
| **Direct cost** | **~-41 to -42** | |
| **Net** | **~78 to 79 (~65%)** | |

## Where the code protects the margin

- **GSM-7 sanitizing** keeps every caller-facing text at 1 segment. One emoji would make
  it 3.
- **30-minute dedupe** means a panicked caller who redials 4 times gets 1 text.
- **3-question cap** puts a ceiling on the SMS per lead: 1 first-touch + up to 3
  questions + 1 closing + 1 tradie alert = at most 6 outbound.
- **350 alert / 450 hard cap** per client per month. At the cap, AI questions and
  closings stop, but leads still reach the tradie.
- **No MMS relay** and **no texts to landlines or private numbers**.
