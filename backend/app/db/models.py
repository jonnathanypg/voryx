import uuid
from datetime import datetime, timezone
from sqlalchemy import (
    Boolean,
    DateTime,
    Float,
    ForeignKey,
    Index,
    Integer,
    JSON,
    String,
    Text,
    UniqueConstraint,
)
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.db.database import Base


def utcnow() -> datetime:
    return datetime.now(timezone.utc)


def new_uuid() -> str:
    return str(uuid.uuid4())


class User(Base):
    __tablename__ = "users"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=new_uuid)
    email: Mapped[str] = mapped_column(String(255), unique=True, index=True, nullable=False)
    full_name: Mapped[str] = mapped_column(String(255), nullable=False)
    hashed_password: Mapped[str] = mapped_column(String(255), nullable=False)
    role: Mapped[str] = mapped_column(String(32), default="owner")  # owner | admin | member
    locale: Mapped[str] = mapped_column(String(8), default="es")  # es | en
    api_key: Mapped[str] = mapped_column(String(128), unique=True, index=True, nullable=False)
    aikrofy_api_url: Mapped[str | None] = mapped_column(String(255), nullable=True)
    aikrofy_api_key: Mapped[str | None] = mapped_column(String(255), nullable=True)
    is_active: Mapped[bool] = mapped_column(Boolean, default=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)


class GoldenCompany(Base):
    """Master deduplicated B2B entity ('Golden Record') — Global & Compliance-ready."""
    __tablename__ = "golden_companies"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=new_uuid)
    cluster_id: Mapped[str | None] = mapped_column(String(64), index=True, nullable=True)

    # Global Identity & Legal Classification (LOPDP / GDPR / LFPDPPP)
    country_code: Mapped[str] = mapped_column(String(4), index=True, nullable=False)  # ISO-2: EC, US, MX, ES...
    registry_id: Mapped[str | None] = mapped_column(String(64), index=True, nullable=True)  # RUC / RFC / EIN / SIREN
    entity_type: Mapped[str] = mapped_column(String(24), default="legal_entity", index=True)  # legal_entity | natural_person
    legal_name: Mapped[str] = mapped_column(String(255), index=True, nullable=False)
    trade_name: Mapped[str | None] = mapped_column(String(255), index=True, nullable=True)

    # Industry & AI Classification (Bilingual ES/EN)
    isic_code: Mapped[str | None] = mapped_column(String(16), index=True, nullable=True)
    industry_en: Mapped[str | None] = mapped_column(String(128), index=True, nullable=True)
    industry_es: Mapped[str | None] = mapped_column(String(128), index=True, nullable=True)
    business_model: Mapped[str | None] = mapped_column(String(16), nullable=True)  # B2B | B2C | B2B2C
    estimated_size: Mapped[str | None] = mapped_column(String(32), nullable=True)  # micro | small | medium | enterprise
    icp_score: Mapped[int] = mapped_column(Integer, default=0, index=True)  # 0-100
    summary_en: Mapped[str | None] = mapped_column(Text, nullable=True)
    summary_es: Mapped[str | None] = mapped_column(Text, nullable=True)

    # Geography & Spatial Indexing
    region: Mapped[str | None] = mapped_column(String(128), index=True, nullable=True)
    city: Mapped[str | None] = mapped_column(String(128), index=True, nullable=True)
    address_normalized: Mapped[str | None] = mapped_column(String(512), nullable=True)
    latitude: Mapped[float | None] = mapped_column(Float, nullable=True)
    longitude: Mapped[float | None] = mapped_column(Float, nullable=True)
    h3_r9: Mapped[str | None] = mapped_column(String(20), index=True, nullable=True)

    # Digital Presence & Contact Channels
    website: Mapped[str | None] = mapped_column(String(512), nullable=True)
    domain_root: Mapped[str | None] = mapped_column(String(255), index=True, nullable=True)
    primary_phone_e164: Mapped[str | None] = mapped_column(String(32), index=True, nullable=True)
    phones_e164: Mapped[list] = mapped_column(JSON, default=list)
    primary_email: Mapped[str | None] = mapped_column(String(255), index=True, nullable=True)
    emails: Mapped[list] = mapped_column(JSON, default=list)  # [{email, mx_valid, is_role, status}]
    whatsapp_links: Mapped[list] = mapped_column(JSON, default=list)
    has_whatsapp: Mapped[bool] = mapped_column(Boolean, default=False, index=True)
    social_profiles: Mapped[dict] = mapped_column(JSON, default=dict)  # {linkedin, instagram, facebook, ...}
    tech_stack: Mapped[list] = mapped_column(JSON, default=list)
    has_active_ads: Mapped[bool] = mapped_column(Boolean, default=False, index=True)

    # Signals, Provenance & Embedding
    rating: Mapped[float | None] = mapped_column(Float, nullable=True)
    reviews_count: Mapped[int | None] = mapped_column(Integer, nullable=True)
    confidence_score: Mapped[float] = mapped_column(Float, default=0.7)
    provenance: Mapped[dict] = mapped_column(JSON, default=dict)  # {source: {fetched_at, ...}}
    embedding_json: Mapped[list | None] = mapped_column(JSON, nullable=True)  # Portable vector; mirrored to pgvector in Postgres
    enriched_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow, onupdate=utcnow)

    contacts: Mapped[list["CompanyContact"]] = relationship(
        back_populates="company", cascade="all, delete-orphan"
    )

    __table_args__ = (
        Index("ix_golden_country_city_icp", "country_code", "city", "icp_score"),
    )


class CompanyContact(Base):
    """Decision makers linked to a GoldenCompany — subject to LOPDP/GDPR controls."""
    __tablename__ = "company_contacts"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=new_uuid)
    company_id: Mapped[str] = mapped_column(
        String(36), ForeignKey("golden_companies.id", ondelete="CASCADE"), index=True
    )
    full_name: Mapped[str] = mapped_column(String(255), nullable=False)
    role: Mapped[str | None] = mapped_column(String(128), nullable=True)
    email: Mapped[str | None] = mapped_column(String(255), index=True, nullable=True)
    phone_e164: Mapped[str | None] = mapped_column(String(32), nullable=True)
    linkedin_url: Mapped[str | None] = mapped_column(String(512), nullable=True)
    legal_basis: Mapped[str] = mapped_column(String(64), default="public_source")
    source_url: Mapped[str | None] = mapped_column(String(512), nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)

    company: Mapped["GoldenCompany"] = relationship(back_populates="contacts")


class SuppressionOptOut(Base):
    """Mandatory LOPDP / GDPR / CAN-SPAM opt-out table. Checked on every search/export/push."""
    __tablename__ = "suppression_opt_out"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=new_uuid)
    identifier_hash: Mapped[str] = mapped_column(String(64), unique=True, index=True, nullable=False)
    identifier_type: Mapped[str] = mapped_column(String(32), nullable=False)  # email | phone | domain | registry_id
    reason: Mapped[str | None] = mapped_column(String(255), nullable=True)
    requested_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)


class EnrichmentJob(Base):
    """Lightweight PostgreSQL-backed async job queue (eliminates Redis + Celery in MVP)."""
    __tablename__ = "enrichment_jobs"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=new_uuid)
    job_type: Mapped[str] = mapped_column(String(32), nullable=False)  # web_enrich | ai_classify | maps_delta
    status: Mapped[str] = mapped_column(String(24), default="pending", index=True)  # pending | running | done | failed
    payload: Mapped[dict] = mapped_column(JSON, default=dict)
    result: Mapped[dict | None] = mapped_column(JSON, nullable=True)
    error_message: Mapped[str | None] = mapped_column(Text, nullable=True)
    attempts: Mapped[int] = mapped_column(Integer, default=0)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow, onupdate=utcnow)


class UserLead(Base):
    """Private per-user workspace link to the shared Master Matrix (golden_companies)."""
    __tablename__ = "user_leads"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=new_uuid)
    user_id: Mapped[str] = mapped_column(String(36), ForeignKey("users.id", ondelete="CASCADE"), index=True)
    company_id: Mapped[str] = mapped_column(String(36), ForeignKey("golden_companies.id", ondelete="CASCADE"), index=True)
    status: Mapped[str] = mapped_column(String(24), default="new")  # new | contacted | qualified | archived
    private_notes: Mapped[str | None] = mapped_column(Text, nullable=True)
    saved_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)
    pushed_to_aikrofy_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)

    __table_args__ = (
        UniqueConstraint("user_id", "company_id", name="uq_user_lead_company"),
    )


class CompanyContribution(Base):
    """Audit trail of crowdsourced factual updates contributed to the Master Matrix."""
    __tablename__ = "company_contributions"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=new_uuid)
    user_id: Mapped[str] = mapped_column(String(36), ForeignKey("users.id", ondelete="CASCADE"), index=True)
    company_id: Mapped[str] = mapped_column(String(36), ForeignKey("golden_companies.id", ondelete="CASCADE"), index=True)
    field_name: Mapped[str] = mapped_column(String(64), nullable=False)
    new_value: Mapped[str] = mapped_column(String(512), nullable=False)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)
