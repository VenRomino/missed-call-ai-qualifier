"""Multi-tenant schema. One row in `clients` per tradie; everything else hangs off client_id.

All timestamps are naive UTC.
"""

from datetime import datetime, timezone

from sqlalchemy import (
    Boolean,
    DateTime,
    ForeignKey,
    Index,
    Integer,
    String,
    Text,
    UniqueConstraint,
)
from sqlalchemy.orm import DeclarativeBase, Mapped, mapped_column

from app import rules


def utcnow() -> datetime:
    return datetime.now(timezone.utc).replace(tzinfo=None)


class Base(DeclarativeBase):
    pass


class Client(Base):
    __tablename__ = "clients"

    id: Mapped[int] = mapped_column(primary_key=True)
    business_sms_name: Mapped[str] = mapped_column(String(rules.BUSINESS_NAME_MAX_CHARS))
    trade_type: Mapped[str] = mapped_column(String(40))
    twilio_number: Mapped[str] = mapped_column(String(16), unique=True, index=True)
    tradie_mobile: Mapped[str] = mapped_column(String(16))
    monthly_outbound_cap: Mapped[int] = mapped_column(Integer, default=rules.DEFAULT_MONTHLY_OUTBOUND_CAP)
    soft_alert_threshold: Mapped[int] = mapped_column(Integer, default=rules.DEFAULT_SOFT_ALERT_THRESHOLD)
    # "YYYY-MM" of the last month the soft alert went out, so it fires once a month.
    soft_alert_sent_for: Mapped[str | None] = mapped_column(String(7), nullable=True)
    is_active: Mapped[bool] = mapped_column(Boolean, default=True)
    pilot_ends_at: Mapped[datetime | None] = mapped_column(DateTime, nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime, default=utcnow)


class Conversation(Base):
    __tablename__ = "conversations"
    __table_args__ = (Index("ix_conversations_client_caller", "client_id", "caller_number"),)

    id: Mapped[int] = mapped_column(primary_key=True)
    client_id: Mapped[int] = mapped_column(ForeignKey("clients.id"))
    caller_number: Mapped[str] = mapped_column(String(32))
    # active | completed | timed_out | expired | opted_out
    status: Mapped[str] = mapped_column(String(16), default="active", index=True)
    ai_turns_used: Mapped[int] = mapped_column(Integer, default=0)
    job_summary: Mapped[str | None] = mapped_column(String(120), nullable=True)
    suburb: Mapped[str | None] = mapped_column(String(60), nullable=True)
    urgency: Mapped[str | None] = mapped_column(String(16), nullable=True)
    has_photo: Mapped[bool] = mapped_column(Boolean, default=False)
    last_call_at: Mapped[datetime | None] = mapped_column(DateTime, nullable=True)
    last_message_at: Mapped[datetime | None] = mapped_column(DateTime, nullable=True)
    partial_alert_sent: Mapped[bool] = mapped_column(Boolean, default=False)
    created_at: Mapped[datetime] = mapped_column(DateTime, default=utcnow)


class Message(Base):
    __tablename__ = "messages"

    id: Mapped[int] = mapped_column(primary_key=True)
    conversation_id: Mapped[int | None] = mapped_column(ForeignKey("conversations.id"), nullable=True)
    client_id: Mapped[int] = mapped_column(ForeignKey("clients.id"), index=True)
    direction: Mapped[str] = mapped_column(String(8))         # inbound | outbound
    # The other party: who received an outbound SMS, or who sent an inbound one.
    recipient_role: Mapped[str] = mapped_column(String(8))    # caller | tradie
    body: Mapped[str] = mapped_column(Text)
    segments: Mapped[int] = mapped_column(Integer, default=1)
    twilio_sid: Mapped[str | None] = mapped_column(String(64), nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime, default=utcnow, index=True)


class OptOut(Base):
    __tablename__ = "opt_outs"
    __table_args__ = (UniqueConstraint("client_id", "caller_number", name="uq_opt_outs_client_caller"),)

    id: Mapped[int] = mapped_column(primary_key=True)
    client_id: Mapped[int] = mapped_column(ForeignKey("clients.id"))
    caller_number: Mapped[str] = mapped_column(String(32))
    keyword: Mapped[str] = mapped_column(String(32))
    created_at: Mapped[datetime] = mapped_column(DateTime, default=utcnow)


class Event(Base):
    """Audit log for things that send no SMS: self-loops, untextable calls, dedupe hits.

    Also the raw data for pilot metrics such as caller reply rate.
    """

    __tablename__ = "events"

    id: Mapped[int] = mapped_column(primary_key=True)
    client_id: Mapped[int | None] = mapped_column(ForeignKey("clients.id"), nullable=True)
    kind: Mapped[str] = mapped_column(String(40), index=True)
    caller_number: Mapped[str | None] = mapped_column(String(32), nullable=True)
    detail: Mapped[str | None] = mapped_column(Text, nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime, default=utcnow)
