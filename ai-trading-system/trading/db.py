"""Model danych (SQLAlchemy 2). PostgreSQL w produkcji, SQLite w testach."""

from __future__ import annotations

import datetime as dt
from decimal import Decimal

from sqlalchemy import (
    JSON,
    Boolean,
    DateTime,
    ForeignKey,
    Integer,
    Numeric,
    String,
    Text,
    UniqueConstraint,
    create_engine,
    select,
)
from sqlalchemy.orm import DeclarativeBase, Mapped, Session, mapped_column, relationship, sessionmaker

from .config import get_settings


def utcnow() -> dt.datetime:
    return dt.datetime.now(dt.UTC)


MONEY = Numeric(20, 6)


class Base(DeclarativeBase):
    pass


class SystemState(Base):
    """Klucz/wartość: tryb pracy, kill switch, wstrzymanie handlu, heartbeat."""

    __tablename__ = "system_state"
    key: Mapped[str] = mapped_column(String(64), primary_key=True)
    value: Mapped[dict] = mapped_column(JSON)
    updated_at: Mapped[dt.datetime] = mapped_column(DateTime(timezone=True), default=utcnow, onupdate=utcnow)


class AuditEvent(Base):
    """Dziennik audytowy z łańcuchem skrótów SHA-256 (append-only)."""

    __tablename__ = "audit_events"
    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    ts: Mapped[dt.datetime] = mapped_column(DateTime(timezone=True), default=utcnow, index=True)
    actor: Mapped[str] = mapped_column(String(64))  # np. user:admin, agent:risk_manager, system:scheduler
    action: Mapped[str] = mapped_column(String(64), index=True)
    payload: Mapped[dict] = mapped_column(JSON)
    prev_hash: Mapped[str] = mapped_column(String(64))
    hash: Mapped[str] = mapped_column(String(64), unique=True)


class Proposal(Base):
    """Propozycja inwestycyjna przygotowana przez zespół agentów."""

    __tablename__ = "proposals"
    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    created_at: Mapped[dt.datetime] = mapped_column(DateTime(timezone=True), default=utcnow, index=True)
    symbol: Mapped[str] = mapped_column(String(32), index=True)
    action: Mapped[str] = mapped_column(String(8))  # BUY | SELL | HOLD
    quantity: Mapped[Decimal] = mapped_column(MONEY, default=0)
    limit_price: Mapped[Decimal | None] = mapped_column(MONEY, nullable=True)
    stop_loss: Mapped[Decimal | None] = mapped_column(MONEY, nullable=True)
    take_profit: Mapped[Decimal | None] = mapped_column(MONEY, nullable=True)
    currency: Mapped[str] = mapped_column(String(3), default="USD")
    confidence: Mapped[float] = mapped_column(default=0.0)
    rationale: Mapped[str] = mapped_column(Text, default="")
    opinions: Mapped[dict] = mapped_column(JSON, default=dict)  # opinie agentów
    risk_decision: Mapped[dict] = mapped_column(JSON, default=dict)
    status: Mapped[str] = mapped_column(String(24), default="PENDING", index=True)
    # PENDING_APPROVAL | APPROVED | REJECTED | BLOCKED_BY_RISK | EXECUTED | EXPIRED | NO_ACTION
    mode: Mapped[str] = mapped_column(String(16))
    decided_by: Mapped[str | None] = mapped_column(String(64), nullable=True)
    decided_at: Mapped[dt.datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    expires_at: Mapped[dt.datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    llm_cost_usd: Mapped[float] = mapped_column(default=0.0)
    orders: Mapped[list[Order]] = relationship(back_populates="proposal")


class Order(Base):
    __tablename__ = "orders"
    __table_args__ = (UniqueConstraint("client_order_id"),)
    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    client_order_id: Mapped[str] = mapped_column(String(64))  # klucz idempotencji
    broker_order_id: Mapped[str | None] = mapped_column(String(64), nullable=True)
    proposal_id: Mapped[int | None] = mapped_column(ForeignKey("proposals.id"), nullable=True)
    proposal: Mapped[Proposal | None] = relationship(back_populates="orders")
    created_at: Mapped[dt.datetime] = mapped_column(DateTime(timezone=True), default=utcnow, index=True)
    updated_at: Mapped[dt.datetime] = mapped_column(DateTime(timezone=True), default=utcnow, onupdate=utcnow)
    broker: Mapped[str] = mapped_column(String(16))
    is_live: Mapped[bool] = mapped_column(Boolean, default=False)
    symbol: Mapped[str] = mapped_column(String(32), index=True)
    side: Mapped[str] = mapped_column(String(4))
    order_type: Mapped[str] = mapped_column(String(16))
    quantity: Mapped[Decimal] = mapped_column(MONEY)
    limit_price: Mapped[Decimal | None] = mapped_column(MONEY, nullable=True)
    stop_price: Mapped[Decimal | None] = mapped_column(MONEY, nullable=True)
    currency: Mapped[str] = mapped_column(String(3))
    status: Mapped[str] = mapped_column(String(24), index=True)
    # NEW | SUBMITTING | SUBMITTED | PARTIALLY_FILLED | FILLED | CANCELED | REJECTED | UNKNOWN
    filled_qty: Mapped[Decimal] = mapped_column(MONEY, default=0)
    avg_fill_price: Mapped[Decimal | None] = mapped_column(MONEY, nullable=True)
    commission: Mapped[Decimal] = mapped_column(MONEY, default=0)
    fx_cost: Mapped[Decimal] = mapped_column(MONEY, default=0)
    submit_attempts: Mapped[int] = mapped_column(Integer, default=0)
    error: Mapped[str | None] = mapped_column(Text, nullable=True)
    parent_client_order_id: Mapped[str | None] = mapped_column(String(64), nullable=True)


class EquitySnapshot(Base):
    __tablename__ = "equity_snapshots"
    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    ts: Mapped[dt.datetime] = mapped_column(DateTime(timezone=True), default=utcnow, index=True)
    is_live: Mapped[bool] = mapped_column(Boolean, default=False)
    equity: Mapped[Decimal] = mapped_column(MONEY)
    cash: Mapped[Decimal] = mapped_column(MONEY)
    invested: Mapped[Decimal] = mapped_column(MONEY)
    currency: Mapped[str] = mapped_column(String(3))
    fx_to_pln: Mapped[Decimal | None] = mapped_column(MONEY, nullable=True)
    benchmark: Mapped[dict] = mapped_column(JSON, default=dict)


class RiskLimitOverride(Base):
    """Aktywne limity ustawione w panelu (zawsze ≤ sufitów z pliku YAML)."""

    __tablename__ = "risk_limit_overrides"
    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    created_at: Mapped[dt.datetime] = mapped_column(DateTime(timezone=True), default=utcnow)
    effective_at: Mapped[dt.datetime] = mapped_column(DateTime(timezone=True), default=utcnow)
    values: Mapped[dict] = mapped_column(JSON)
    changed_by: Mapped[str] = mapped_column(String(64))


class LLMUsage(Base):
    __tablename__ = "llm_usage"
    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    ts: Mapped[dt.datetime] = mapped_column(DateTime(timezone=True), default=utcnow, index=True)
    agent: Mapped[str] = mapped_column(String(48))
    model: Mapped[str] = mapped_column(String(48))
    input_tokens: Mapped[int] = mapped_column(Integer, default=0)
    output_tokens: Mapped[int] = mapped_column(Integer, default=0)
    cache_read_tokens: Mapped[int] = mapped_column(Integer, default=0)
    cost_usd: Mapped[float] = mapped_column(default=0.0)


class PaperPosition(Base):
    """Stan wewnętrznego symulatora brokera (paper)."""

    __tablename__ = "paper_positions"
    symbol: Mapped[str] = mapped_column(String(32), primary_key=True)
    quantity: Mapped[Decimal] = mapped_column(MONEY)
    avg_price: Mapped[Decimal] = mapped_column(MONEY)
    currency: Mapped[str] = mapped_column(String(3))
    sector: Mapped[str] = mapped_column(String(48), default="")


class JobRun(Base):
    __tablename__ = "job_runs"
    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    job: Mapped[str] = mapped_column(String(48), index=True)
    started_at: Mapped[dt.datetime] = mapped_column(DateTime(timezone=True), default=utcnow)
    finished_at: Mapped[dt.datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    status: Mapped[str] = mapped_column(String(16), default="RUNNING")
    detail: Mapped[str] = mapped_column(Text, default="")


_engine = None
_Session: sessionmaker[Session] | None = None


def init_engine(url: str | None = None):
    global _engine, _Session
    st = get_settings()
    url = url or st.database_url
    if "{db_password}" in url:
        # Hasło bazy z magazynu sekretów (/run/secrets/postgres_password), nie ze zmiennej środowiskowej.
        from urllib.parse import quote

        pw = st.secret("POSTGRES_PASSWORD")
        if not pw:
            raise RuntimeError("Brak sekretu postgres_password")
        url = url.replace("{db_password}", quote(pw, safe=""))
    kwargs = {"connect_args": {"check_same_thread": False}} if url.startswith("sqlite") else {"pool_pre_ping": True}
    _engine = create_engine(url, future=True, **kwargs)
    _Session = sessionmaker(_engine, expire_on_commit=False)
    Base.metadata.create_all(_engine)
    return _engine


def session() -> Session:
    if _Session is None:
        init_engine()
    assert _Session is not None
    return _Session()


def get_state(s: Session, key: str, default: dict | None = None) -> dict:
    row = s.get(SystemState, key)
    return dict(row.value) if row else dict(default or {})


def set_state(s: Session, key: str, value: dict) -> None:
    row = s.get(SystemState, key)
    if row:
        row.value = value
    else:
        s.add(SystemState(key=key, value=value))


__all__ = [
    "AuditEvent", "Base", "EquitySnapshot", "JobRun", "LLMUsage", "Order", "PaperPosition",
    "Proposal", "RiskLimitOverride", "SystemState", "get_state", "init_engine", "select",
    "session", "set_state", "utcnow",
]
