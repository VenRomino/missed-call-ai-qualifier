# Australian telecom notes

## Conditional forwarding (`*61*`)

- Set: `**61*+61488XXXXXX#`. Cancel: `##61#`. Check: `*#61#`.
- Some prepaid plans and MVNOs block conditional forwarding. The MVP onboards postpaid
  Telstra, Optus and Vodafone only.
- **iPhone Live Voicemail** answers the call on the handset before the network's no-answer
  timer runs, so forwarding never fires. Turn it off: Settings > Phone > Live Voicemail.
- The no-answer timer is usually 15 to 20 seconds and differs by carrier.

## Caller ID after forwarding: test before the first pilot

The whole product depends on Twilio seeing the **original caller's** number in `From`.
Behaviour varies by carrier. Before onboarding anyone, run this on Telstra, Optus and
Vodafone:

1. Forward a test handset to the Twilio number.
2. Call it from a second mobile and let it ring out.
3. Check the `events` and `messages` tables:
   - the first text went to the second mobile: OK
   - `carrier_self_loop` was logged: this carrier shows the forwarding number, so this
     setup won't work on it
   - `untextable_call` with an odd `From` (e.g. no `+61`): note the format and adjust
     `app/phone.py`

Also try: a private (hidden) number, a landline, and two calls within 30 minutes.

## Sender ID

The service always sends from the client's dedicated `+614` virtual mobile number.
Alphanumeric sender IDs aren't used because they can't receive replies and, under ACMA's
SMS Sender ID Register, unregistered IDs are marked "Unverified". Buying `+614` numbers
needs an approved Twilio Australia Regulatory Bundle (ABN, address proof, photo ID and a
live business website).

## Opt-out and Twilio

Our webhook handles STOP and the other keywords, records the opt-out per client, and sends
exactly one confirmation. To stop a second confirmation coming from Twilio:

- Put the numbers in a Messaging Service and open **Advanced Opt-Out**.
- Clear or disable Twilio's automatic reply for the STOP keyword group, and keep Twilio's
  own blocking on as a safety net.
- If Twilio has already blocked a number, our confirmation send fails with error 21610.
  The code logs that and still records the opt-out.

Confirm the real behaviour on an Australian number during the carrier tests, because
Twilio's default keyword handling differs by country.

## Voice greeting

`<Say voice="Polly.Olivia-Neural" language="en-AU">` is the Australian English neural
voice. If Twilio rejects that name on the account, set `TWILIO_VOICE=Polly.Olivia`. The
greeting runs about 5 seconds and is billed as a short inbound call.

## MMS

Inbound photos are never relayed (US$0.35 per outbound MMS). The tradie's summary gets
`[Caller sent a photo - call back to view]` instead.
