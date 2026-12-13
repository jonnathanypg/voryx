"""
Tier 0 ($0) Global Provider: Public X-Ray Discovery via `ddgs` (Rust TLS impersonation).
Discovers LinkedIn company pages & verified decision makers/employees globally without login or paid APIs.
"""
import asyncio
import re
import unicodedata
from ddgs import DDGS

from app.providers.base import ContactCandidate, EnrichmentPatch, EnrichmentProvider

LEGAL_SUFFIXES_RE = re.compile(
    r"\b(S\.?A\.?S?\.?|C[IÍ]A\.?\s*LTDA\.?|LTDA\.?|LLC|INC\.?|CORP\.?|S\.?L\.?|S\.?A\.?\s*DE\s*C\.?V\.?)\b",
    re.I,
)


def _strip_accents(s: str) -> str:
    return "".join(c for c in unicodedata.normalize("NFD", s) if unicodedata.category(c) != "Mn")


def clean_brand_name(raw_name: str) -> str:
    cleaned = LEGAL_SUFFIXES_RE.sub("", raw_name)
    cleaned = re.sub(r"[^\w\s&'-]", " ", cleaned)
    return " ".join(cleaned.split()).strip()


def parse_ddgs_linkedin_hits(
    hits: list[dict],
    company_name: str,
    domain_root: str | None = None,
    country_code: str | None = None,
) -> tuple[str | None, list[ContactCandidate]]:
    """Filter and extract ONLY verified LinkedIn profiles that actually reference the target company."""
    brand = clean_brand_name(company_name)
    brand_norm = _strip_accents(brand.lower())
    # Significant tokens (>= 3 chars) to confirm relevance and avoid city-name false positives
    stop_words = {"del", "las", "los", "the", "and", "ecuador", "quito", "guayaquil", "duran", "manta", "milagro"}
    brand_tokens = [t for t in brand_norm.split() if len(t) >= 3 and t not in stop_words]
    domain_token = domain_root.split(".")[0].lower() if domain_root else ""

    company_linkedin: str | None = None
    contacts: list[ContactCandidate] = []
    seen_urls: set[str] = set()

    for h in hits:
        href = str(h.get("href") or "").strip()
        title = str(h.get("title") or "").strip()
        body = str(h.get("body") or "").strip()
        if "linkedin.com/" not in href.lower():
            continue

        # Filter out foreign LinkedIn country subdomains (e.g. mx.linkedin.com when searching EC)
        m_sub = re.match(r"https?://([a-z]{2,3})\.linkedin\.com/", href.lower())
        if m_sub and country_code:
            sub = m_sub.group(1)
            if sub != "www" and sub != country_code.lower():
                continue

        haystack_norm = _strip_accents(f"{title} {body} {href}".lower())
        is_relevant = False
        if brand_norm and brand_norm in haystack_norm:
            is_relevant = True
        elif domain_token and len(domain_token) >= 4 and domain_token in haystack_norm:
            is_relevant = True
        elif brand_tokens and sum(1 for t in brand_tokens if t in haystack_norm) >= min(2, len(brand_tokens)):
            is_relevant = True

        if not is_relevant:
            continue

        if "/company/" in href.lower() and not company_linkedin:
            company_linkedin = href.split("?")[0].rstrip("/")
            continue

        if "/in/" in href.lower():
            clean_url = href.split("?")[0].rstrip("/")
            if clean_url.lower() in seen_urls:
                continue
            seen_urls.add(clean_url.lower())

            # Clean concatenated titles (e.g. "... | LinkedInOther Person...")
            first_segment = re.split(r"\s*\|\s*LinkedIn", title, flags=re.I)[0].strip()
            parts = [p.strip() for p in re.split(r"\s[-–—]\s", first_segment) if p.strip()]
            full_name = parts[0] if parts else first_segment
            role = parts[1] if len(parts) >= 2 else None

            if full_name and 2 <= len(full_name) <= 75:
                contacts.append(
                    ContactCandidate(
                        full_name=full_name,
                        role=role,
                        linkedin_url=clean_url,
                        source_url=clean_url,
                        legal_basis="public_source",
                    )
                )

    return company_linkedin, contacts[:8]


def _run_ddgs_queries_sync(company_name: str, country_code: str, city: str | None, domain_root: str | None) -> tuple[str | None, list[ContactCandidate], dict[str, str]]:
    brand = clean_brand_name(company_name)
    if not brand:
        return None, [], {}

    all_hits: list[dict] = []
    socials: dict[str, str] = {}
    ddgs = DDGS()

    queries = [
        f'site:linkedin.com/in "{brand}"',
        f'site:linkedin.com/company "{brand}"',
    ]
    if domain_root:
        queries.append(f'site:linkedin.com "{domain_root}"')

    for q in queries:
        try:
            res = list(ddgs.text(q, backend="lite", max_results=8))
            all_hits.extend(res)
        except Exception:
            continue

    # Also check public social presence (Instagram / Facebook) if needed
    try:
        soc_hits = list(ddgs.text(f'"{brand}" {city or country_code} (instagram OR facebook)', backend="lite", max_results=5))
        brand_norm = _strip_accents(brand.lower())
        for sh in soc_hits:
            href = str(sh.get("href") or "")
            title_norm = _strip_accents(str(sh.get("title") or "").lower())
            if any(tok in title_norm for tok in brand_norm.split() if len(tok) >= 4):
                if "instagram.com/" in href and "instagram" not in socials:
                    socials["instagram"] = href.split("?")[0].rstrip("/")
                elif "facebook.com/" in href and "facebook" not in socials:
                    socials["facebook"] = href.split("?")[0].rstrip("/")
    except Exception:
        pass

    comp_li, contacts = parse_ddgs_linkedin_hits(all_hits, company_name, domain_root, country_code)
    if comp_li:
        socials["linkedin"] = comp_li
    return comp_li, contacts, socials


class XRaySocialProvider(EnrichmentProvider):
    name = "xray_public_social"
    cost_tier = 0
    description = "Global X-Ray multi-engine discovery (`ddgs` TLS impersonation) for LinkedIn executives & public socials"

    async def enrich(
        self,
        company_name: str,
        country_code: str,
        city: str | None = None,
        website: str | None = None,
        domain_root: str | None = None,
    ) -> EnrichmentPatch:
        patch = EnrichmentPatch(provider_name=self.name)
        _, contacts, socials = await asyncio.to_thread(
            _run_ddgs_queries_sync, company_name, country_code, city, domain_root
        )
        patch.social_profiles.update(socials)
        patch.contacts.extend(contacts)
        return patch
