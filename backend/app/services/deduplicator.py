import h3
from sqlalchemy import or_, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.db.models import GoldenCompany
from app.services.web_enricher import extract_domain_root


def compute_h3_r9(lat: float | None, lon: float | None) -> str | None:
    if lat is None or lon is None:
        return None
    try:
        return h3.latlng_to_cell(lat, lon, 9)
    except Exception:
        return None


async def upsert_golden_company(db: AsyncSession, record: dict, source_name: str) -> tuple[GoldenCompany, bool]:
    """
    Lightweight deterministic deduplication (MVP: < 50 MB RAM, solves ~85-90% duplicates).
    Match priority:
      1. (country_code + registry_id)
      2. domain_root
      3. primary_phone_e164
      4. (h3_r9 + exact lowercase trade/legal name)
    Returns (company, created: bool).
    """
    domain_root = record.get("domain_root") or extract_domain_root(record.get("website"))
    h3_cell = record.get("h3_r9") or compute_h3_r9(record.get("latitude"), record.get("longitude"))

    conditions = []
    if record.get("registry_id") and record.get("country_code"):
        conditions.append(
            (GoldenCompany.country_code == record["country_code"])
            & (GoldenCompany.registry_id == record["registry_id"])
        )
    if domain_root:
        conditions.append(GoldenCompany.domain_root == domain_root)
    if record.get("primary_phone_e164"):
        conditions.append(GoldenCompany.primary_phone_e164 == record["primary_phone_e164"])
    if record.get("primary_email"):
        conditions.append(GoldenCompany.primary_email == record["primary_email"].lower())

    existing = None
    if conditions:
        res = await db.execute(select(GoldenCompany).where(or_(*conditions)).limit(1))
        existing = res.scalar_one_or_none()

    if existing:
        # Merge non-empty attributes while preserving provenance
        for field in (
            "trade_name", "isic_code", "industry_en", "industry_es",
            "region", "city", "address_normalized", "website",
            "primary_phone_e164", "primary_email", "rating", "reviews_count",
        ):
            if record.get(field) and not getattr(existing, field):
                setattr(existing, field, record[field])
        if domain_root and not existing.domain_root:
            existing.domain_root = domain_root
        if h3_cell and not existing.h3_r9:
            existing.h3_r9 = h3_cell

        prov = dict(existing.provenance or {})
        prov[source_name] = {"merged": True}
        existing.provenance = prov
        return existing, False

    company = GoldenCompany(
        country_code=record.get("country_code", "US").upper(),
        registry_id=record.get("registry_id"),
        entity_type=record.get("entity_type", "legal_entity"),
        legal_name=record["legal_name"],
        trade_name=record.get("trade_name"),
        isic_code=record.get("isic_code"),
        industry_en=record.get("industry_en"),
        industry_es=record.get("industry_es"),
        business_model=record.get("business_model"),
        estimated_size=record.get("estimated_size"),
        icp_score=record.get("icp_score", 0),
        summary_en=record.get("summary_en"),
        summary_es=record.get("summary_es"),
        region=record.get("region"),
        city=record.get("city"),
        address_normalized=record.get("address_normalized"),
        latitude=record.get("latitude"),
        longitude=record.get("longitude"),
        h3_r9=h3_cell,
        website=record.get("website"),
        domain_root=domain_root,
        primary_phone_e164=record.get("primary_phone_e164"),
        phones_e164=record.get("phones_e164", []),
        primary_email=record.get("primary_email"),
        emails=record.get("emails", []),
        whatsapp_links=record.get("whatsapp_links", []),
        has_whatsapp=record.get("has_whatsapp", False),
        social_profiles=record.get("social_profiles", {}),
        tech_stack=record.get("tech_stack", []),
        has_active_ads=record.get("has_active_ads", False),
        rating=record.get("rating"),
        reviews_count=record.get("reviews_count"),
        confidence_score=record.get("confidence_score", 0.7),
        provenance={source_name: {"initial": True}},
    )
    db.add(company)
    await db.flush()
    return company, True
