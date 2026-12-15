import uuid
from datetime import date, datetime
from decimal import Decimal
from typing import Any, ClassVar

from sqlalchemy import (
    JSON,
    Boolean,
    Date,
    DateTime,
    ForeignKey,
    Index,
    Integer,
    MetaData,
    Numeric,
    String,
    Text,
    UniqueConstraint,
    Uuid,
    func,
)
from sqlalchemy.orm import DeclarativeBase, Mapped, mapped_column

NAMING = {
    "ix": "ix_%(column_0_label)s",
    "uq": "uq_%(table_name)s_%(column_0_name)s",
    "ck": "ck_%(table_name)s_%(constraint_name)s",
    "fk": "fk_%(table_name)s_%(column_0_name)s_%(referred_table_name)s",
    "pk": "pk_%(table_name)s",
}


class Base(DeclarativeBase):
    metadata = MetaData(naming_convention=NAMING)
    type_annotation_map: ClassVar[dict[Any, Any]] = {dict[str, Any]: JSON, list[Any]: JSON}


def _id() -> Mapped[uuid.UUID]:
    return mapped_column(Uuid, primary_key=True, default=uuid.uuid4)


def _created() -> Mapped[datetime]:
    return mapped_column(DateTime(timezone=True), server_default=func.now())


def _org() -> Mapped[uuid.UUID]:
    return mapped_column(ForeignKey("organizations.id", ondelete="CASCADE"), index=True)


class Organization(Base):
    __tablename__ = "organizations"
    id: Mapped[uuid.UUID] = _id()
    name: Mapped[str] = mapped_column(String(255))
    created_at: Mapped[datetime] = _created()


class User(Base):
    __tablename__ = "users"
    id: Mapped[uuid.UUID] = _id()
    org_id: Mapped[uuid.UUID] = _org()
    email: Mapped[str] = mapped_column(String(320), unique=True)
    password_hash: Mapped[str] = mapped_column(String(100))
    role: Mapped[str] = mapped_column(String(20))
    is_active: Mapped[bool] = mapped_column(Boolean, default=True)
    created_at: Mapped[datetime] = _created()


class Party(Base):
    __tablename__ = "parties"
    id: Mapped[uuid.UUID] = _id()
    org_id: Mapped[uuid.UUID] = _org()
    name: Mapped[str] = mapped_column(String(500))
    kind: Mapped[str] = mapped_column(String(20))
    commercial: Mapped[bool] = mapped_column(Boolean, default=True)
    inn: Mapped[str | None] = mapped_column(String(12))
    ogrn: Mapped[str | None] = mapped_column(String(15))
    created_at: Mapped[datetime] = _created()


class Trademark(Base):
    __tablename__ = "trademarks"
    id: Mapped[uuid.UUID] = _id()
    org_id: Mapped[uuid.UUID] = _org()
    owner_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("parties.id"))
    designation: Mapped[str] = mapped_column(String(500))
    form: Mapped[str] = mapped_column(String(20))
    status: Mapped[str] = mapped_column(String(20), index=True)
    collective: Mapped[bool] = mapped_column(Boolean, default=False)
    classes: Mapped[list[Any]] = mapped_column(JSON)
    application_number: Mapped[str | None] = mapped_column(String(32))
    filing_date: Mapped[date] = mapped_column(Date)
    registration_number: Mapped[str | None] = mapped_column(String(32))
    registration_date: Mapped[date | None] = mapped_column(Date)
    publication_date: Mapped[date | None] = mapped_column(Date)
    expiry_date: Mapped[date | None] = mapped_column(Date)
    renewals: Mapped[int] = mapped_column(Integer, default=0)
    last_use_date: Mapped[date | None] = mapped_column(Date)
    created_at: Mapped[datetime] = _created()


class UseEvidence(Base):
    __tablename__ = "use_evidence"
    id: Mapped[uuid.UUID] = _id()
    trademark_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("trademarks.id", ondelete="CASCADE"), index=True)
    used_on: Mapped[date] = mapped_column(Date)
    nice_class: Mapped[int] = mapped_column(Integer)
    description: Mapped[str] = mapped_column(Text)
    created_at: Mapped[datetime] = _created()


class OfficeAction(Base):
    __tablename__ = "office_actions"
    id: Mapped[uuid.UUID] = _id()
    trademark_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("trademarks.id", ondelete="CASCADE"), index=True)
    kind: Mapped[str] = mapped_column(String(40))
    sent_on: Mapped[date] = mapped_column(Date)
    copies_requested_on: Mapped[date | None] = mapped_column(Date)
    copies_sent_on: Mapped[date | None] = mapped_column(Date)
    extension_months: Mapped[int] = mapped_column(Integer, default=0)
    response_due: Mapped[date] = mapped_column(Date)
    responded_on: Mapped[date | None] = mapped_column(Date)
    created_at: Mapped[datetime] = _created()


class Patent(Base):
    __tablename__ = "patents"
    id: Mapped[uuid.UUID] = _id()
    org_id: Mapped[uuid.UUID] = _org()
    owner_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("parties.id"))
    title: Mapped[str] = mapped_column(String(1000))
    kind: Mapped[str] = mapped_column(String(20))
    application_number: Mapped[str | None] = mapped_column(String(32))
    patent_number: Mapped[str | None] = mapped_column(String(32))
    filing_date: Mapped[date] = mapped_column(Date)
    grant_date: Mapped[date | None] = mapped_column(Date)
    design_renewals: Mapped[int] = mapped_column(Integer, default=0)
    extension_months: Mapped[int] = mapped_column(Integer, default=0)
    paid_through_year: Mapped[int] = mapped_column(Integer, default=5)
    open_license_published_on: Mapped[date | None] = mapped_column(Date)
    created_at: Mapped[datetime] = _created()


class PatentPayment(Base):
    __tablename__ = "patent_payments"
    id: Mapped[uuid.UUID] = _id()
    patent_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("patents.id", ondelete="CASCADE"), index=True)
    first_year: Mapped[int] = mapped_column(Integer)
    last_year: Mapped[int] = mapped_column(Integer)
    amount: Mapped[int] = mapped_column(Integer)
    paid_on: Mapped[date] = mapped_column(Date)
    grace: Mapped[bool] = mapped_column(Boolean, default=False)
    restoration: Mapped[bool] = mapped_column(Boolean, default=False)
    created_at: Mapped[datetime] = _created()
    __table_args__ = (UniqueConstraint("patent_id", "first_year"),)


class License(Base):
    __tablename__ = "licenses"
    id: Mapped[uuid.UUID] = _id()
    org_id: Mapped[uuid.UUID] = _org()
    licensor_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("parties.id"))
    licensee_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("parties.id"))
    status: Mapped[str] = mapped_column(String(20))
    terms: Mapped[dict[str, Any]] = mapped_column(JSON)
    findings: Mapped[list[Any]] = mapped_column(JSON)
    effective_end: Mapped[date] = mapped_column(Date)
    registration_number: Mapped[str | None] = mapped_column(String(64))
    registered_on: Mapped[date | None] = mapped_column(Date)
    created_at: Mapped[datetime] = _created()


class LicenseObject(Base):
    __tablename__ = "license_objects"
    id: Mapped[uuid.UUID] = _id()
    license_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("licenses.id", ondelete="CASCADE"), index=True)
    trademark_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("trademarks.id"))
    patent_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("patents.id"))


class Deadline(Base):
    __tablename__ = "deadlines"
    id: Mapped[uuid.UUID] = _id()
    org_id: Mapped[uuid.UUID] = _org()
    key: Mapped[str] = mapped_column(String(200))
    kind: Mapped[str] = mapped_column(String(40))
    subject_type: Mapped[str] = mapped_column(String(20))
    subject_id: Mapped[uuid.UUID] = mapped_column(Uuid, index=True)
    title: Mapped[str] = mapped_column(String(500))
    nominal_due: Mapped[date] = mapped_column(Date)
    due_on: Mapped[date] = mapped_column(Date, index=True)
    basis: Mapped[list[Any]] = mapped_column(JSON)
    status: Mapped[str] = mapped_column(String(20), index=True)
    completed_on: Mapped[date | None] = mapped_column(Date)
    created_at: Mapped[datetime] = _created()
    __table_args__ = (UniqueConstraint("org_id", "key"),)


class WatchFeedEntry(Base):
    __tablename__ = "watch_feed_entries"
    id: Mapped[uuid.UUID] = _id()
    org_id: Mapped[uuid.UUID] = _org()
    source: Mapped[str] = mapped_column(String(20))
    reference: Mapped[str] = mapped_column(String(200))
    designation: Mapped[str] = mapped_column(String(500))
    classes: Mapped[list[Any]] = mapped_column(JSON)
    applicant: Mapped[str | None] = mapped_column(String(500))
    published_on: Mapped[date] = mapped_column(Date)
    processed: Mapped[bool] = mapped_column(Boolean, default=False, index=True)
    created_at: Mapped[datetime] = _created()
    __table_args__ = (UniqueConstraint("org_id", "source", "reference"),)


class Alert(Base):
    __tablename__ = "alerts"
    id: Mapped[uuid.UUID] = _id()
    org_id: Mapped[uuid.UUID] = _org()
    trademark_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("trademarks.id", ondelete="CASCADE"))
    entry_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("watch_feed_entries.id", ondelete="CASCADE"))
    score: Mapped[dict[str, Any]] = mapped_column(JSON)
    severity: Mapped[str] = mapped_column(String(10))
    status: Mapped[str] = mapped_column(String(20), index=True)
    note: Mapped[str | None] = mapped_column(Text)
    case_id: Mapped[uuid.UUID | None] = mapped_column(Uuid)
    created_at: Mapped[datetime] = _created()
    __table_args__ = (UniqueConstraint("trademark_id", "entry_id"),)


class EnforcementCase(Base):
    __tablename__ = "enforcement_cases"
    id: Mapped[uuid.UUID] = _id()
    org_id: Mapped[uuid.UUID] = _org()
    trademark_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("trademarks.id"))
    infringer_name: Mapped[str] = mapped_column(String(500))
    infringer_kind: Mapped[str] = mapped_column(String(20))
    forum: Mapped[str] = mapped_column(String(20))
    remedies: Mapped[list[Any]] = mapped_column(JSON)
    stage: Mapped[str] = mapped_column(String(20), index=True)
    claim_sent_on: Mapped[date | None] = mapped_column(Date)
    claim_answer_days: Mapped[int | None] = mapped_column(Integer)
    claim_refused: Mapped[bool] = mapped_column(Boolean, default=False)
    compensation_claimed: Mapped[Decimal | None] = mapped_column(Numeric(14, 2))
    created_at: Mapped[datetime] = _created()


class Evidence(Base):
    __tablename__ = "evidence"
    id: Mapped[uuid.UUID] = _id()
    case_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("enforcement_cases.id", ondelete="CASCADE"), index=True)
    filename: Mapped[str] = mapped_column(String(255))
    content_type: Mapped[str] = mapped_column(String(100))
    sha256: Mapped[str] = mapped_column(String(64))
    size: Mapped[int] = mapped_column(Integer)
    description: Mapped[str | None] = mapped_column(Text)
    captured_on: Mapped[date] = mapped_column(Date)
    uploaded_by: Mapped[uuid.UUID] = mapped_column(Uuid)
    created_at: Mapped[datetime] = _created()
    __table_args__ = (UniqueConstraint("case_id", "sha256"),)


class Takedown(Base):
    __tablename__ = "takedowns"
    id: Mapped[uuid.UUID] = _id()
    case_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("enforcement_cases.id", ondelete="CASCADE"), index=True)
    platform: Mapped[str] = mapped_column(String(200))
    url: Mapped[str] = mapped_column(String(2000))
    status: Mapped[str] = mapped_column(String(20))
    sent_on: Mapped[date] = mapped_column(Date)
    resolved_on: Mapped[date | None] = mapped_column(Date)
    created_at: Mapped[datetime] = _created()


class AuditEvent(Base):
    __tablename__ = "audit_events"
    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    org_id: Mapped[uuid.UUID] = _org()
    actor_id: Mapped[uuid.UUID | None] = mapped_column(Uuid)
    event_type: Mapped[str] = mapped_column(String(80))
    entity_id: Mapped[uuid.UUID | None] = mapped_column(Uuid)
    payload: Mapped[dict[str, Any]] = mapped_column(JSON)
    created_at: Mapped[datetime] = _created()
    __table_args__ = (Index("ix_audit_events_org_created", "org_id", "created_at"),)
