"""SQLAlchemy models. SQLite by default; set DATABASE_URL for PostgreSQL/Supabase.

Embeddings are stored as JSON lists and compared with cosine similarity in numpy
(pgvector columns are the planned Assignment 4 migration; the schema is otherwise Postgres-compatible).
"""
from __future__ import annotations

import datetime as dt
from typing import Optional

from sqlalchemy import JSON, DateTime, ForeignKey, Integer, String, Text, Float, Boolean, create_engine, inspect, text
from sqlalchemy.orm import DeclarativeBase, Mapped, mapped_column, relationship, sessionmaker

from .config import settings


def utcnow() -> dt.datetime:
    return dt.datetime.now(dt.timezone.utc).replace(tzinfo=None)


class Base(DeclarativeBase):
    pass


class Source(Base):
    __tablename__ = "sources"
    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    user_id: Mapped[str] = mapped_column(String(64), index=True)
    kind: Mapped[str] = mapped_column(String(32))  # cv | repo | certificate | text
    name: Mapped[str] = mapped_column(String(255))
    sha256: Mapped[str] = mapped_column(String(64))
    text: Mapped[str] = mapped_column(Text)
    created_at: Mapped[dt.datetime] = mapped_column(DateTime, default=utcnow)


class Entry(Base):
    __tablename__ = "entries"
    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    user_id: Mapped[str] = mapped_column(String(64), index=True)
    kind: Mapped[str] = mapped_column(String(32))  # project | work | education | certificate | award | other
    section: Mapped[Optional[str]] = mapped_column(String(80), nullable=True)  # the CV's own heading, for kind=other
    title: Mapped[str] = mapped_column(String(255))
    role: Mapped[Optional[str]] = mapped_column(String(255), nullable=True)
    organisation: Mapped[Optional[str]] = mapped_column(String(255), nullable=True)
    start: Mapped[Optional[str]] = mapped_column(String(10), nullable=True)  # YYYY-MM or YYYY
    end: Mapped[Optional[str]] = mapped_column(String(10), nullable=True)
    url: Mapped[Optional[str]] = mapped_column(String(500), nullable=True)
    description: Mapped[str] = mapped_column(Text, default="")
    tech_stack: Mapped[list] = mapped_column(JSON, default=list)
    impact: Mapped[list] = mapped_column(JSON, default=list)
    missing: Mapped[list] = mapped_column(JSON, default=list)  # fields the user must still fill in
    embedding: Mapped[Optional[list]] = mapped_column(JSON, nullable=True)
    status: Mapped[str] = mapped_column(String(16), default="pending")  # pending | confirmed
    created_at: Mapped[dt.datetime] = mapped_column(DateTime, default=utcnow)
    updated_at: Mapped[dt.datetime] = mapped_column(DateTime, default=utcnow, onupdate=utcnow)
    evidence: Mapped[list["EvidenceLink"]] = relationship(back_populates="entry", cascade="all, delete-orphan")


class EvidenceLink(Base):
    """Provenance of an entry or one of its fields."""
    __tablename__ = "evidence_links"
    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    entry_id: Mapped[int] = mapped_column(ForeignKey("entries.id"))
    source_id: Mapped[int] = mapped_column(ForeignKey("sources.id"))
    field: Mapped[str] = mapped_column(String(64), default="*")
    value: Mapped[Optional[str]] = mapped_column(Text, nullable=True)
    span: Mapped[Optional[str]] = mapped_column(Text, nullable=True)
    method: Mapped[str] = mapped_column(String(32), default="llm")
    model: Mapped[Optional[str]] = mapped_column(String(64), nullable=True)
    entry: Mapped[Entry] = relationship(back_populates="evidence")


class Conflict(Base):
    __tablename__ = "conflicts"
    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    user_id: Mapped[str] = mapped_column(String(64), index=True)
    entry_id: Mapped[int] = mapped_column(Integer)  # existing entry
    other_entry_id: Mapped[int] = mapped_column(Integer)  # incoming (pending) entry
    field: Mapped[str] = mapped_column(String(64))
    value_a: Mapped[Optional[str]] = mapped_column(Text, nullable=True)
    value_b: Mapped[Optional[str]] = mapped_column(Text, nullable=True)
    resolution: Mapped[Optional[str]] = mapped_column(String(16), nullable=True)  # a | b | both


class ArtefactVersion(Base):
    __tablename__ = "artefact_versions"
    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    user_id: Mapped[str] = mapped_column(String(64), index=True)
    kind: Mapped[str] = mapped_column(String(32))  # cv | readme
    target: Mapped[Optional[str]] = mapped_column(Text, nullable=True)  # job description or section name
    content: Mapped[dict] = mapped_column(JSON)
    state: Mapped[str] = mapped_column(String(16), default="DRAFT")
    created_at: Mapped[dt.datetime] = mapped_column(DateTime, default=utcnow)


class User(Base):
    """Login account. The id (a string) is what every other table stores as user_id."""
    __tablename__ = "users"
    id: Mapped[str] = mapped_column(String(64), primary_key=True)
    email: Mapped[str] = mapped_column(String(255), unique=True, index=True)
    name: Mapped[str] = mapped_column(String(255), default="")
    password_hash: Mapped[str] = mapped_column(String(255))
    # Contact details printed on the CV (email, phone, city, links). Never sent to a model.
    profile: Mapped[Optional[dict]] = mapped_column(JSON, nullable=True)
    created_at: Mapped[dt.datetime] = mapped_column(DateTime, default=utcnow)


class LLMCacheEntry(Base):
    """Response cache: the same prompt to the same task never costs a second API call."""
    __tablename__ = "llm_cache"
    key: Mapped[str] = mapped_column(String(64), primary_key=True)  # sha256(task, schema, system, prompt)
    task: Mapped[str] = mapped_column(String(64), index=True)
    provider: Mapped[str] = mapped_column(String(32))
    model: Mapped[str] = mapped_column(String(64))
    response: Mapped[dict] = mapped_column(JSON)  # the validated JSON object
    hits: Mapped[int] = mapped_column(Integer, default=0)
    created_at: Mapped[dt.datetime] = mapped_column(DateTime, default=utcnow)


class UsageLog(Base):
    __tablename__ = "usage_log"
    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    user_id: Mapped[Optional[str]] = mapped_column(String(64), index=True, nullable=True)
    task: Mapped[str] = mapped_column(String(64))
    provider: Mapped[str] = mapped_column(String(32))
    model: Mapped[str] = mapped_column(String(64))
    latency_s: Mapped[float] = mapped_column(Float)
    tokens_in: Mapped[int] = mapped_column(Integer, default=0)
    tokens_out: Mapped[int] = mapped_column(Integer, default=0)
    cost_usd: Mapped[float] = mapped_column(Float, default=0.0)
    ok: Mapped[bool] = mapped_column(Boolean, default=True)
    fallback_used: Mapped[bool] = mapped_column(Boolean, default=False)
    cached: Mapped[bool] = mapped_column(Boolean, default=False)
    error_code: Mapped[Optional[str]] = mapped_column(String(64), nullable=True)
    prompt_version: Mapped[Optional[str]] = mapped_column(String(48), index=True, nullable=True)  # "task@<hash of system prompt>"
    created_at: Mapped[dt.datetime] = mapped_column(DateTime, default=utcnow)


class ApprovalRequest(Base):
    __tablename__ = "approval_requests"
    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    user_id: Mapped[str] = mapped_column(String(64), index=True)
    action: Mapped[str] = mapped_column(String(64))  # push_readme
    target: Mapped[str] = mapped_column(String(255))  # owner/repo:path
    diff: Mapped[str] = mapped_column(Text)
    diff_hash: Mapped[str] = mapped_column(String(64))
    new_content: Mapped[str] = mapped_column(Text)
    status: Mapped[str] = mapped_column(String(16), default="pending")  # pending | approved | rejected | executed
    created_at: Mapped[dt.datetime] = mapped_column(DateTime, default=utcnow)


class UserToken(Base):
    """OAuth/API tokens, stored encrypted (see app/security.py). Never logged, never sent to an LLM."""
    __tablename__ = "user_tokens"
    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    user_id: Mapped[str] = mapped_column(String(64), index=True)
    provider: Mapped[str] = mapped_column(String(32))
    token_enc: Mapped[str] = mapped_column(Text)
    scope_note: Mapped[str] = mapped_column(String(255), default="")
    created_at: Mapped[dt.datetime] = mapped_column(DateTime, default=utcnow)


class AuditEvent(Base):
    """Append-only: the application never updates or deletes rows of this table."""
    __tablename__ = "audit_events"
    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    user_id: Mapped[str] = mapped_column(String(64), index=True)
    actor: Mapped[str] = mapped_column(String(32))  # user | system | agent
    action: Mapped[str] = mapped_column(String(64))
    detail: Mapped[dict] = mapped_column(JSON, default=dict)
    created_at: Mapped[dt.datetime] = mapped_column(DateTime, default=utcnow)


_engine = None
_Session = None


def get_engine():
    global _engine, _Session
    if _engine is None:
        args = {"check_same_thread": False} if settings.database_url.startswith("sqlite") else {}
        if settings.database_url.startswith("sqlite"):
            args["timeout"] = 15  # wait for a competing writer instead of failing at once
        _engine = create_engine(settings.database_url, connect_args=args, pool_pre_ping=True)
        _Session = sessionmaker(bind=_engine, expire_on_commit=False)
        Base.metadata.create_all(_engine)
        _add_missing_columns(_engine)
    return _engine


def _add_missing_columns(engine):
    """Tiny forward-only migration so an existing vault.db keeps working after new columns are added."""
    insp = inspect(engine)
    with engine.begin() as conn:
        for table in Base.metadata.sorted_tables:
            if not insp.has_table(table.name):
                continue
            have = {c["name"] for c in insp.get_columns(table.name)}
            for col in table.columns:
                if col.name not in have:
                    ddl = col.type.compile(dialect=engine.dialect)
                    conn.execute(text(f'ALTER TABLE {table.name} ADD COLUMN {col.name} {ddl}'))


def reset_engine(url: str | None = None):
    """Used by tests and evaluation scripts to point at a fresh database."""
    global _engine, _Session
    if url:
        settings.database_url = url
    _engine = None
    _Session = None


def session():
    get_engine()
    return _Session()


def audit(db, user_id: str, actor: str, action: str, **detail):
    db.add(AuditEvent(user_id=user_id, actor=actor, action=action, detail=detail))
