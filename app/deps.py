"""The services each request and background job needs, bundled so tests can swap them."""

from dataclasses import dataclass
from typing import Any

from sqlalchemy.orm import sessionmaker

from app.alerts import AdminAlerter
from app.config import Settings
from app.sms import SmsSender


@dataclass
class Deps:
    settings: Settings
    session_factory: sessionmaker
    sender: SmsSender
    alerter: AdminAlerter
    qualifier: Any = None
