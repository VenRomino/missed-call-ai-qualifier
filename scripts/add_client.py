"""Onboard a tradie: one row in `clients`. The founder runs this; tradies never log in.

Example:
  python -m scripts.add_client --name "Glenfield Plumbing" --trade plumber \
      --twilio-number +61488000111 --tradie-mobile "0412 345 678" --pilot-days 14
"""

import argparse
from datetime import timedelta

from app import rules
from app.config import get_settings
from app.db import make_engine, make_session_factory
from app.gsm7 import gsm7_length, is_gsm7, sanitize_gsm7
from app.models import Base, Client, utcnow
from app.phone import normalize_au_mobile
from app.templates import first_touch


def validate_business_name(name: str) -> str:
    clean = sanitize_gsm7(name)
    if clean != name or not is_gsm7(name):
        raise SystemExit(f"business name has non-GSM-7 characters; use: {clean!r}")
    if gsm7_length(name) > rules.BUSINESS_NAME_MAX_CHARS:
        raise SystemExit(
            f"business name is {gsm7_length(name)} chars; max {rules.BUSINESS_NAME_MAX_CHARS} "
            "so the first SMS stays in one segment"
        )
    return name


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--name", required=True, help="business name as it should appear in SMS")
    parser.add_argument("--trade", required=True, help="e.g. plumber, electrician, air-con")
    parser.add_argument("--twilio-number", required=True)
    parser.add_argument("--tradie-mobile", required=True)
    parser.add_argument("--pilot-days", type=int, default=14)
    args = parser.parse_args()

    name = validate_business_name(args.name)
    client = Client(
        business_sms_name=name,
        trade_type=args.trade,
        twilio_number=normalize_au_mobile(args.twilio_number),
        tradie_mobile=normalize_au_mobile(args.tradie_mobile),
        pilot_ends_at=utcnow() + timedelta(days=args.pilot_days) if args.pilot_days else None,
    )
    engine = make_engine(get_settings().database_url)
    Base.metadata.create_all(engine)
    with make_session_factory(engine)() as db:
        db.add(client)
        db.commit()
        print(f"client {client.id} added. First SMS ({len(first_touch(name))} chars):")
        print("  " + first_touch(name))


if __name__ == "__main__":
    main()
