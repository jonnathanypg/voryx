"""
Tier 2 (Paid BYOK Fallback) Provider: Hunter.io Domain Search.
Automatically disabled ($0) unless HUNTER_API_KEY is configured in .env.
Only runs in the Waterfall when free Tier 0 providers didn't find verified contacts/emails.
"""
import httpx

from app.config import get_settings
from app.providers.base import ContactCandidate, EnrichmentPatch, EnrichmentProvider


class HunterBYOKProvider(EnrichmentProvider):
    name = "hunter_byok_api"
    cost_tier = 2
    description = "Optional Paid BYOK fallback (Hunter.io) — auto-enabled only if HUNTER_API_KEY is set"

    @property
    def enabled(self) -> bool:
        return bool(get_settings().hunter_api_key)

    async def enrich(
        self,
        company_name: str,
        country_code: str,
        city: str | None = None,
        website: str | None = None,
        domain_root: str | None = None,
    ) -> EnrichmentPatch:
        patch = EnrichmentPatch(provider_name=self.name)
        api_key = get_settings().hunter_api_key
        if not api_key or not domain_root:
            return patch

        try:
            async with httpx.AsyncClient(timeout=12.0) as client:
                r = await client.get(
                    "https://api.hunter.io/v2/domain-search",
                    params={"domain": domain_root, "api_key": api_key, "limit": 5},
                )
                if r.status_code == 200:
                    emails = r.json().get("data", {}).get("emails", [])
                    for item in emails:
                        em = item.get("value")
                        if em and not patch.primary_email:
                            patch.primary_email = em.lower()
                        fname = f"{item.get('first_name') or ''} {item.get('last_name') or ''}".strip()
                        if fname:
                            patch.contacts.append(
                                ContactCandidate(
                                    full_name=fname,
                                    role=item.get("position"),
                                    email=em.lower() if em else None,
                                    linkedin_url=item.get("linkedin"),
                                    source_url=f"https://hunter.io/search/{domain_root}",
                                    legal_basis="public_source",
                                )
                            )
        except Exception:
            pass
        return patch
