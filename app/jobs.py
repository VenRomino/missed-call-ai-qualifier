"""Run webhook follow-up work after the HTTP response, in its own DB transaction.

Twilio gets its TwiML back straight away; SMS sends and Claude calls happen here, so a
slow provider can never push a webhook past Twilio's timeout.
"""

import logging
from typing import Callable

from app.deps import Deps
from app.models import Client, utcnow

log = logging.getLogger(__name__)


def run_for_client(deps: Deps, client_id: int, fn: Callable, *args) -> None:
    with deps.session_factory() as db:
        try:
            client = db.get(Client, client_id)
            if client is None:
                return
            fn(db, deps, client, *args, utcnow())
            db.commit()
        except Exception:
            db.rollback()
            log.exception("background job %s failed for client %s", fn.__name__, client_id)
