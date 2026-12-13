"""
Cost-Ordered Global Waterfall Enrichment Orchestrator.
Runs Tier 0 ($0) providers first -> only invokes Tier 2 (Paid BYOK) if critical fields are still missing.
"""
from datetime import datetime, timezone
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.db.models import CompanyContact, GoldenCompany
from app.providers.base import EnrichmentProvider
from app.providers.google_serp_provider import GoogleSerperProvider
from app.providers.paid_byok_provider import HunterBYOKProvider
from app.providers.public_registry_osint_provider import PublicRegistryOSINTProvider
from app.providers.web_deep_provider import WebDeepProvider
from app.providers.xray_social_provider import XRaySocialProvider
from app.services.scoring_engine import compute_icp_score


def get_registered_providers() -> list[EnrichmentProvider]:
    """Central registry of all Waterfall providers, sorted by cost_tier ascending."""
    providers: list[EnrichmentProvider] = [
        PublicRegistryOSINTProvider(),
        WebDeepProvider(),
        XRaySocialProvider(),
        GoogleSerperProvider(),
        HunterBYOKProvider(),
    ]
    return sorted(providers, key=lambda p: p.cost_tier)


async def run_waterfall_for_company(db: AsyncSession, comp: GoldenCompany) -> dict:
    """Execute cost-ordered Waterfall enrichment on a GoldenCompany and persist verified contacts."""
    providers = get_registered_providers()
    executed: list[str] = []
    new_contacts_count = 0

    existing_contacts = (
        await db.execute(select(CompanyContact).where(CompanyContact.company_id == comp.id))
    ).scalars().all()
    seen_contact_keys = {
        (c.linkedin_url or c.email or c.full_name).lower() for c in existing_contacts
    }

    for provider in providers:
        if not provider.enabled:
            continue
        # Skip Paid Tier 2 if we already have email + phone + at least 1 decision-maker contact
        if provider.cost_tier >= 2 and comp.primary_email and comp.primary_phone_e164 and len(seen_contact_keys) > 0:
            continue

        patch = await provider.enrich(
            company_name=comp.trade_name or comp.legal_name,
            country_code=comp.country_code,
            city=comp.city,
            website=comp.website,
            domain_root=comp.domain_root,
        )
        executed.append(provider.name)

        if patch.registry_id and not comp.registry_id:
            comp.registry_id = patch.registry_id
        # Ecuador RUC: 3rd digit 9 (private company) or 6 (public) = legal entity; 0-5 = natural person (LOPDP)
        rid = comp.registry_id or ""
        if comp.country_code == "EC" and len(rid) == 13 and rid.isdigit():
            comp.entity_type = "legal_entity" if rid[2] in ("9", "6") else "natural_person"
        elif patch.entity_type:
            comp.entity_type = patch.entity_type
        if patch.address_normalized and not comp.address_normalized:
            comp.address_normalized = patch.address_normalized
        if patch.economic_activity:
            comp.summary_es = f"Actividad oficial: {patch.economic_activity}"
            if not comp.summary_en:
                comp.summary_en = f"Official activity: {patch.economic_activity}"
        if patch.primary_email and not comp.primary_email:
            comp.primary_email = patch.primary_email
        if patch.primary_phone_e164 and not comp.primary_phone_e164:
            comp.primary_phone_e164 = patch.primary_phone_e164
        if patch.whatsapp_links:
            comp.whatsapp_links = list(set((comp.whatsapp_links or []) + patch.whatsapp_links))
            comp.has_whatsapp = True
        if patch.social_profiles:
            merged_soc = dict(comp.social_profiles or {})
            merged_soc.update(patch.social_profiles)
            comp.social_profiles = merged_soc
        if patch.tech_stack:
            comp.tech_stack = list(set((comp.tech_stack or []) + patch.tech_stack))
        if patch.has_active_ads:
            comp.has_active_ads = True

        for cand in patch.contacts:
            key = (cand.linkedin_url or cand.email or cand.full_name).lower()
            if key in seen_contact_keys:
                continue
            seen_contact_keys.add(key)
            db.add(
                CompanyContact(
                    company_id=comp.id,
                    full_name=cand.full_name,
                    role=cand.role,
                    email=cand.email,
                    phone_e164=cand.phone_e164,
                    linkedin_url=cand.linkedin_url,
                    legal_basis=cand.legal_basis,
                    source_url=cand.source_url,
                )
            )
            new_contacts_count += 1

        prov = dict(comp.provenance or {})
        prov[provider.name] = {"ran_at": datetime.now(timezone.utc).isoformat()}
        comp.provenance = prov

    comp.icp_score = compute_icp_score(
        website=comp.website,
        primary_email=comp.primary_email,
        primary_phone_e164=comp.primary_phone_e164,
        has_whatsapp=comp.has_whatsapp,
        has_active_ads=comp.has_active_ads,
        tech_stack=comp.tech_stack,
        social_profiles=comp.social_profiles,
        confidence_score=comp.confidence_score or 0.7,
        entity_type=comp.entity_type,
    )
    comp.enriched_at = datetime.now(timezone.utc)
    await db.commit()

    all_contacts = (
        await db.execute(select(CompanyContact).where(CompanyContact.company_id == comp.id))
    ).scalars().all()

    return {
        "providers_executed": executed,
        "new_contacts_found": new_contacts_count,
        "contacts": [
            {
                "id": ct.id,
                "full_name": ct.full_name,
                "role": ct.role,
                "email": ct.email,
                "phone_e164": ct.phone_e164,
                "linkedin_url": ct.linkedin_url,
                "source_url": ct.source_url,
            }
            for ct in all_contacts
        ],
    }
