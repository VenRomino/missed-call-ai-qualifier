"""FastAPI app factory."""

import asyncio
import logging
from contextlib import asynccontextmanager

from fastapi import FastAPI
from sqlalchemy import text

from app.alerts import AdminAlerter
from app.config import Settings, get_settings
from app.db import make_engine, make_session_factory
from app.deps import Deps
from app.qualifier import ClaudeQualifier, Qualifier
from app.sms import SmsSender, TwilioSmsSender
from app.timeouts import worker_loop
from app.webhooks import router as webhook_router

logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s %(message)s")


def create_app(
    settings: Settings | None = None,
    *,
    sender: SmsSender | None = None,
    qualifier: Qualifier | None = None,
) -> FastAPI:
    settings = settings or get_settings()
    engine = make_engine(settings.database_url)
    session_factory = make_session_factory(engine)
    deps = Deps(
        settings=settings,
        session_factory=session_factory,
        sender=sender or TwilioSmsSender(settings.twilio_account_sid, settings.twilio_auth_token),
        alerter=AdminAlerter(settings),
        qualifier=qualifier or ClaudeQualifier(settings),
    )

    @asynccontextmanager
    async def lifespan(_: FastAPI):
        # One process only (railway.json numReplicas=1), so the worker never double-sends.
        task = asyncio.create_task(worker_loop(deps)) if settings.run_background_worker else None
        yield
        if task:
            task.cancel()

    app = FastAPI(title="Missed-call AI lead qualifier", docs_url=None, redoc_url=None, lifespan=lifespan)
    app.state.settings = settings
    app.state.engine = engine
    app.state.deps = deps
    app.include_router(webhook_router)

    @app.get("/health")
    def health() -> dict:
        with engine.connect() as conn:
            conn.execute(text("SELECT 1"))
        return {"status": "ok"}

    return app


app = create_app()
