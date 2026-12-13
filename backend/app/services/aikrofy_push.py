import httpx
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.config import get_settings
from app.db.models import GoldenCompany, SuppressionOptOut
from app.services.auth import hash_identifier

settings = get_settings()


async def is_suppressed(db: AsyncSession, company: GoldenCompany) -> bool:
    """Check LOPDP / GDPR suppression_opt_out table before any export or push."""
    candidates = []
    if company.primary_email:
        candidates.append(hash_identifier(company.primary_email))
    if company.primary_phone_e164:
        candidates.append(hash_identifier(company.primary_phone_e164))
    if company.domain_root:
        candidates.append(hash_identifier(company.domain_root))
    if company.registry_id:
        candidates.append(hash_identifier(company.registry_id))

    if not candidates:
        return False

    res = await db.execute(
        select(SuppressionOptOut.id).where(SuppressionOptOut.identifier_hash.in_(candidates)).limit(1)
    )
    return res.scalar_one_or_none() is not None


async def push_companies_to_aikrofy(
    db: AsyncSession,
    company_ids: list[str],
    aikrofy_api_url: str | None = None,
    aikrofy_api_key: str | None = None,
    funnel_stage: str = "prospect",
) -> dict:
    """Push qualified, non-suppressed B2B leads to Aikrofy CRM via REST API."""
    target_url = (aikrofy_api_url or settings.aikrofy_api_url).rstrip("/")
    api_key = aikrofy_api_key or settings.aikrofy_public_api_key

    result = await db.execute(select(GoldenCompany).where(GoldenCompany.id.in_(company_ids)))
    companies = result.scalars().all()

    pushed = []
    skipped_opt_out = []
    errors = []

    async with httpx.AsyncClient(timeout=15.0) as client:
        for comp in companies:
            if await is_suppressed(db, comp):
                skipped_opt_out.append(comp.id)
                continue

            payload = {
                "name": comp.trade_name or comp.legal_name,
                "email": comp.primary_email,
                "phone": comp.primary_phone_e164,
                "source": "voryx_b2b_intelligence",
                "funnel_stage": funnel_stage,
                "metadata": {
                    "voryx_id": comp.id,
                    "country_code": comp.country_code,
                    "city": comp.city,
                    "isic_code": comp.isic_code,
                    "icp_score": comp.icp_score,
                    "website": comp.website,
                    "has_whatsapp": comp.has_whatsapp,
                    "tech_stack": comp.tech_stack,
                },
            }

            if not api_key:
                # Dry-run mode when Aikrofy API key is not configured yet
                pushed.append({"id": comp.id, "name": payload["name"], "mode": "dry_run"})
                continue

            try:
                resp = await client.post(
                    f"{target_url}/api/customers",
                    headers={"X-API-Key": api_key, "Content-Type": "application/json"},
                    json=payload,
                )
                if resp.status_code < 300:
                    pushed.append({"id": comp.id, "name": payload["name"], "status": resp.status_code})
                else:
                    errors.append({"id": comp.id, "status": resp.status_code, "detail": resp.text[:200]})
            except Exception as exc:
                errors.append({"id": comp.id, "error": str(exc)})

    return {
        "pushed_count": len(pushed),
        "skipped_opt_out_count": len(skipped_opt_out),
        "error_count": len(errors),
        "pushed": pushed,
        "skipped_opt_out": skipped_opt_out,
        "errors": errors,
    }
