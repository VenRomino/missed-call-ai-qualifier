"""Live smoke test: real Postgres, real Claude, real Twilio. Run it where your keys live
(e.g. `railway run python -m scripts.smoke_test --from +61488XXXXXX --to +614YYYYYYYY`),
so credentials never leave your environment.

Steps (each can be skipped):
  1. DB      write one row to `events`, read it back, then delete it and confirm it's gone
  2. Claude  one qualifier call on a sample thread; prints the parsed lead and token usage
  3. Twilio  one SMS to your own phone; prints local and Twilio-reported segment counts

Costs: one Haiku call (a fraction of a cent) and one SMS (about A$0.08).
"""

import argparse
import sys
import time

from sqlalchemy import select, text

from app.config import get_settings
from app.db import make_engine, make_session_factory
from app.gsm7 import sanitize_gsm7, segment_count
from app.models import Base, Event
from app.phone import mask, normalize_au_mobile
from app.qualifier import ClaudeQualifier
from app.templates import first_touch

SAMPLE_THREAD = [
    ("business", first_touch("Smoke Test Plumbing")),
    ("caller", "hi mate, hot water system is leaking everywhere in Campbelltown"),
]


def check_db(settings) -> bool:
    print("\n[1] Database")
    engine = make_engine(settings.database_url)
    print("    dialect:", engine.dialect.name)
    with engine.connect() as conn:
        conn.execute(text("SELECT 1"))
    Base.metadata.create_all(engine)
    factory = make_session_factory(engine)
    with factory() as db:
        row = Event(kind="smoke_test", detail="written by scripts/smoke_test.py")
        db.add(row)
        db.commit()
        row_id = row.id
    with factory() as db:
        found = db.get(Event, row_id)
        print(f"    wrote and read back events.id={row_id}: {'OK' if found else 'MISSING'}")
        if found is None:
            return False
        db.delete(found)
        db.commit()
    with factory() as db:
        gone = db.scalar(select(Event.id).where(Event.id == row_id)) is None
        print(f"    cleaned up test row: {'OK' if gone else 'STILL THERE'}")
        return gone


def check_claude(settings) -> bool:
    print("\n[2] Claude")
    print(f"    model={settings.qualifier_model} effort={settings.qualifier_effort} "
          f"max_tokens={settings.qualifier_max_tokens}")
    qualifier = ClaudeQualifier(settings)
    started = time.monotonic()
    details = qualifier.extract("Smoke Test Plumbing", "plumber", SAMPLE_THREAD)
    elapsed = time.monotonic() - started
    usage = qualifier.last_usage
    print(f"    latency: {elapsed:.2f}s")
    print(f"    job={details.job_summary!r} suburb={details.suburb!r} urgency={details.urgency!r}")
    print(f"    next_question={details.next_question!r}")
    if usage is None:
        print("    usage: none (the call failed and the fallback was used; see log above)")
        return False
    print(f"    usage: input_tokens={usage.input_tokens} output_tokens={usage.output_tokens}")
    ok = bool(details.job_summary and details.suburb)
    print(f"    extracted job and suburb: {'OK' if ok else 'NO'}")
    return ok


def check_twilio(settings, from_number: str, to_number: str) -> bool:
    print("\n[3] Twilio")
    from twilio.rest import Client as TwilioRestClient

    body = sanitize_gsm7("Smoke test from your missed-call qualifier - if you got this, SMS works. No reply needed.")
    print(f"    to={mask(to_number)} local segment count={segment_count(body)} ({len(body)} chars)")
    client = TwilioRestClient(settings.twilio_account_sid, settings.twilio_auth_token)
    message = client.messages.create(from_=from_number, to=to_number, body=body)
    print(f"    sid={message.sid} status={message.status}")
    for _ in range(10):  # num_segments is filled in once Twilio has processed the message
        time.sleep(2)
        message = client.messages(message.sid).fetch()
        if message.status in ("sent", "delivered", "failed", "undelivered"):
            break
    print(f"    final status={message.status} twilio num_segments={message.num_segments} "
          f"price={message.price} {message.price_unit or ''}")
    if message.error_code:
        print(f"    error {message.error_code}: {message.error_message}")
    return message.status in ("sent", "delivered", "queued", "sending")


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--from", dest="from_number", help="your Twilio +614 number")
    parser.add_argument("--to", dest="to_number", help="your own mobile, to receive the test SMS")
    parser.add_argument("--skip-db", action="store_true")
    parser.add_argument("--skip-claude", action="store_true")
    parser.add_argument("--skip-sms", action="store_true")
    args = parser.parse_args()

    settings = get_settings()
    results = {}
    if not args.skip_db:
        results["db"] = check_db(settings)
    if not args.skip_claude:
        results["claude"] = check_claude(settings)
    if not args.skip_sms:
        if not (args.from_number and args.to_number):
            parser.error("--from and --to are required unless --skip-sms")
        results["twilio"] = check_twilio(
            settings, normalize_au_mobile(args.from_number), normalize_au_mobile(args.to_number))

    print("\nSummary: " + ", ".join(f"{k}={'PASS' if v else 'FAIL'}" for k, v in results.items()))
    return 0 if all(results.values()) else 1


if __name__ == "__main__":
    sys.exit(main())
