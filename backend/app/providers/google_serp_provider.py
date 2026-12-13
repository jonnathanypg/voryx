"""
Tier 1 (Freemium Google Search API) Provider: Serper.dev Google SERP (2,500 FREE Google searches).
Auto-enabled when SERPER_API_KEY is added to .env. Queries real Google Index for LinkedIn executives.
"""
import httpx

from app.config import get_settings
from app.providers.base import EnrichmentPatch, EnrichmentProvider
from app.providers.xray_social_provider import clean_brand_name, parse_ddgs_linkedin_hits


class GoogleSerperProvider(EnrichmentProvider):
    name = "google_serper_api"
    cost_tier = 1
    description = "Google SERP X-Ray via Serper.dev (2,500 free Google searches, auto-enabled if SERPER_API_KEY set)"

    @property
    def enabled(self) -> bool:
        return bool(get_settings().serper_api_key)

    async def enrich(
        self,
        company_name: str,
        country_code: str,
        city: str | None = None,
        website: str | None = None,
        domain_root: str | None = None,
    ) -> EnrichmentPatch:
        patch = EnrichmentPatch(provider_name=self.name)
        api_key = get_settings().serper_api_key
        brand = clean_brand_name(company_name)
        if not api_key or not brand:
            return patch

        try:
            async with httpx.AsyncClient(timeout=12.0) as client:
                r = await client.post(
                    "https://google.serper.dev/search",
                    headers={"X-API-KEY": api_key, "Content-Type": "application/json"},
                    json={"q": f'site:linkedin.com/in "{brand}"', "gl": country_code.lower(), "num": 10},
                )
                if r.status_code == 200:
                    organic = r.json().get("organic", [])
                    normalized_hits = [
                        {"href": item.get("link"), "title": item.get("title"), "body": item.get("snippet")}
                        for item in organic
                    ]
                    comp_li, contacts = parse_ddgs_linkedin_hits(normalized_hits, company_name, domain_root)
                    if comp_li:
                        patch.social_profiles["linkedin"] = comp_li
                    patch.contacts.extend(contacts)
        except Exception:
            pass
        return patch
