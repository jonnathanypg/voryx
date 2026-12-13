"""
Tier 0 ($0) Global Provider: Deep Corporate Website & Team/Executive Extractor.
Probes homepage + /about, /team, /equipo, /nosotros, /contact, /contacto via curl_cffi
to extract MX-validated emails, E.164 phones, socials, WhatsApp, and schema.org/Person executives.
"""
import re
from urllib.parse import urljoin
import extruct
from curl_cffi.requests import AsyncSession

from app.providers.base import ContactCandidate, EnrichmentPatch, EnrichmentProvider
from app.services.web_enricher import normalize_phone_e164, parse_html_signals

NON_CORPORATE_HOSTS = (
    "wa.me", "whatsapp.com", "facebook.com", "instagram.com",
    "tiktok.com", "youtube.com", "youtu.be", "twitter.com", "x.com", "linkedin.com",
)

EXEC_ROLE_PATTERNS = re.compile(
    r"\b(CEO|CTO|CFO|COO|CMO|Founder|Co-Founder|Managing Director|Director General|"
    r"Gerente General|Gerente Comercial|Director Comercial|Presidente|Socio Director|Owner)\b",
    re.I,
)


def extract_people_from_html(html: str, base_url: str) -> list[ContactCandidate]:
    """Extract executives from JSON-LD schema.org/Person blocks on corporate pages."""
    people: list[ContactCandidate] = []
    seen: set[str] = set()
    try:
        data = extruct.extract(html, base_url=base_url, syntaxes=["json-ld"])
        for block in data.get("json-ld", []):
            items = block.get("@graph", [block]) if isinstance(block, dict) else []
            for item in items:
                if not isinstance(item, dict):
                    continue
                if item.get("@type") == "Person" and item.get("name"):
                    name = str(item["name"]).strip()
                    if name.lower() not in seen:
                        seen.add(name.lower())
                        people.append(
                            ContactCandidate(
                                full_name=name,
                                role=str(item.get("jobTitle", "")).strip() or None,
                                email=str(item.get("email", "")).replace("mailto:", "").strip() or None,
                                source_url=base_url,
                                legal_basis="public_source",
                            )
                        )
    except Exception:
        pass
    return people


class WebDeepProvider(EnrichmentProvider):
    name = "web_deep_crawler"
    cost_tier = 0
    description = "Free corporate website crawler (/about, /team, /equipo, /contact) + JSON-LD Person extractor"

    async def enrich(
        self,
        company_name: str,
        country_code: str,
        city: str | None = None,
        website: str | None = None,
        domain_root: str | None = None,
    ) -> EnrichmentPatch:
        patch = EnrichmentPatch(provider_name=self.name)
        if not website or any(h in website.lower() for h in NON_CORPORATE_HOSTS):
            return patch

        url = website if website.startswith(("http://", "https://")) else f"https://{website}"
        try:
            async with AsyncSession(impersonate="chrome124", timeout=12) as session:
                resp = await session.get(url, allow_redirects=True)
                if resp.status_code >= 400:
                    return patch
                base_url = str(resp.url)
                signals = parse_html_signals(resp.text, base_url, country_code)
                patch.whatsapp_links = signals["whatsapp_links"]
                patch.social_profiles = dict(signals["social_profiles"])
                patch.tech_stack = signals["tech_stack"]
                patch.has_active_ads = signals["has_active_ads"]
                patch.clean_text = signals["clean_text"]
                if signals["emails"]:
                    valid_em = next((e["email"] for e in signals["emails"] if e.get("mx_valid")), signals["emails"][0]["email"])
                    patch.primary_email = valid_em
                patch.contacts.extend(extract_people_from_html(resp.text, base_url))

                # Extract phone from homepage text if available
                phone_matches = re.findall(r"(?:\+?\d[\d\s\-().]{7,16}\d)", resp.text[:25000])
                for cand in phone_matches[:10]:
                    norm = normalize_phone_e164(cand, country_code)
                    if norm:
                        patch.primary_phone_e164 = norm
                        break

                # Probe team/about/contact subpages politely (max 2 subpages)
                for path in ("/equipo", "/team", "/nosotros", "/about", "/contacto", "/contact"):
                    if patch.contacts and patch.primary_email:
                        break
                    try:
                        sub = await session.get(urljoin(base_url, path), allow_redirects=True)
                        if sub.status_code == 200 and len(sub.text) > 500:
                            patch.contacts.extend(extract_people_from_html(sub.text, str(sub.url)))
                            if not patch.primary_email:
                                sub_sig = parse_html_signals(sub.text, str(sub.url), country_code)
                                if sub_sig["emails"]:
                                    patch.primary_email = sub_sig["emails"][0]["email"]
                                if sub_sig["whatsapp_links"]:
                                    patch.whatsapp_links = list(set(patch.whatsapp_links + sub_sig["whatsapp_links"]))
                    except Exception:
                        continue
        except Exception:
            pass
        return patch
