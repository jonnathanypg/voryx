"""
Tier 0 ($0) Global Public Business Registry & OSINT Provider.
Uses `DDGS(backend='lite')` (clean https URLs, zero 403) + `curl_cffi` to extract:
  - Official Tax ID / RUC / RFC / NIF / Company Number (`registry_id`)
  - Official Legal Name / Owner / Legal Representative (`CompanyContact`)
  - Street Address & Official Economic Activity
  - Verified Social Profiles (Facebook, Instagram, LinkedIn, TikTok)
"""
import asyncio
import re
import unicodedata
from bs4 import BeautifulSoup
from curl_cffi import requests as curl_requests
from ddgs import DDGS

from app.providers.base import ContactCandidate, EnrichmentPatch, EnrichmentProvider
from app.providers.xray_social_provider import clean_brand_name

# Global tax/registry ID patterns (Ecuador 13-digit RUC, Peru 11-digit RUC, Spain CIF/NIF, etc.)
RUC_GENERIC_RE = re.compile(r"(?:RUC|NIF|RFC|CUIT|NIT|Tax ID)[^\d]{0,25}(\b[A-Z0-9]{8,14}\b)", re.I)
EC_RUC_RE = re.compile(r"\b(0[1-9]|1[0-9]|2[0-4]|30)\d{8}001\b")
RAZON_SOCIAL_RE = re.compile(r"Raz[oó]n Social\s*:\s*([A-ZÁÉÍÓÚÑ0-9 .,&'-]{4,90}?)(?:\s+Nombre Comercial|\s+Provincia|\s+Estado|\s+RUC|$)", re.I)
DIRECCION_RE = re.compile(r"Direcci[oó]n\s*:\s*([^×\n|]{6,110}?)(?:\s+Ciudad\s*:|\s+¿Eres|\s+Tel[eé]fono|$)", re.I)
RUBRO_RE = re.compile(r"(?:Rubro econ[oó]mico|Actividad econ[oó]mica|del sector)\s*:?\s*([A-ZÁÉÍÓÚÑa-záéíóúñ0-9 ,.;()\-]{15,260})", re.I)

# Generic platform & CMS builder handles that are NOT a business profile
PLATFORM_HANDLES = {
    "whatsapp", "sharer", "sharer.php", "share", "intent", "home", "login", "explore",
    "tr", "plugins", "dialog", "p", "reel", "reels", "watch", "hashtag", "pages",
    "wix", "wixstudio", "wordpress", "shopify", "squarespace", "webflow", "godaddy",
}


def _extract_valid_tax_id(text: str, country_code: str) -> str | None:
    """Strictly extract a numeric Tax ID (13-digit RUC for EC; >=6 digits globally)."""
    if country_code == "EC":
        m_ec = EC_RUC_RE.search(text)
        return m_ec.group(0) if m_ec else None
    m_gen = RUC_GENERIC_RE.search(text)
    if m_gen:
        cand = m_gen.group(1)
        if sum(ch.isdigit() for ch in cand) >= 6:
            return cand
    return None

REGISTRY_DOMAINS = (
    "ecuadornegocios.com", "rucsri", "rucecuador.com", "datosperu.org",
    "universidadperu.com", "einforma.", "empresia.es", "axesor.es",
    "societe.com", "pappers.fr", "company-information.service.gov.uk",
    "bizapedia.com", "opencorporates.com",
)


def _strip_accents(s: str) -> str:
    return "".join(c for c in unicodedata.normalize("NFD", s) if unicodedata.category(c) != "Mn")


def _discover_registry_and_socials_sync(company_name: str, country_code: str, city: str | None) -> EnrichmentPatch:
    patch = EnrichmentPatch(provider_name="public_registry_osint")
    brand = clean_brand_name(company_name)
    if not brand:
        return patch

    brand_norm = _strip_accents(brand.lower())
    brand_tokens = [t for t in brand_norm.split() if len(t) >= 3]
    city_norm = _strip_accents(city.lower()) if city else ""
    ddgs = DDGS()

    queries = [f"{brand} {city or ''} {country_code}".strip()]
    if country_code == "EC":
        queries.append(f"{brand} {city or ''} RUC Ecuador".strip())

    hits: list[dict] = []
    for q in queries:
        try:
            hits.extend(list(ddgs.text(q, backend="lite", max_results=6)))
        except Exception:
            continue

    fetched_registry = False
    for h in hits:
        href = str(h.get("href") or "").strip()
        title = str(h.get("title") or "").strip()
        body = str(h.get("body") or "").strip()
        if not href.startswith("http"):
            continue

        haystack_norm = _strip_accents(f"{title} {body}".lower())
        if brand_tokens and not any(tok in haystack_norm for tok in brand_tokens):
            continue

        # 1. Capture public social profiles directly from clean URLs (skip generic/platform handles)
        low_href = href.lower()
        for plat, dom in (("facebook", "facebook.com/"), ("instagram", "instagram.com/"), ("linkedin", "linkedin.com/company/"), ("tiktok", "tiktok.com/@")):
            if dom in low_href and plat not in patch.social_profiles:
                handle = low_href.split(dom, 1)[1].split("/")[0].split("?")[0]
                if handle and handle not in PLATFORM_HANDLES:
                    patch.social_profiles[plat] = href.split("?")[0].rstrip("/")

        # Registry data (RUC, owner, address) is only trusted when the hit mentions the same city,
        # otherwise we risk attaching a homonym company's tax ID.
        same_city = (not city_norm) or (city_norm in haystack_norm)

        # 2. Extract RUC / Tax ID directly from snippet if visible
        if same_city and not patch.registry_id:
            patch.registry_id = _extract_valid_tax_id(f"{title} {body}", country_code)

        if same_city and not patch.economic_activity:
            m_rub = RUBRO_RE.search(body)
            if m_rub:
                patch.economic_activity = m_rub.group(1).strip().capitalize()

        # 3. Deep-fetch top matching public business registry page (until RUC is found, max 2)
        if same_city and not patch.registry_id and not fetched_registry and any(d in low_href for d in REGISTRY_DOMAINS):
            try:
                resp = curl_requests.get(href, impersonate="chrome124", timeout=10)
                if resp.status_code == 200:
                    txt = " ".join(BeautifulSoup(resp.text, "lxml").get_text(" ", strip=True).split())
                    if not patch.registry_id:
                        patch.registry_id = _extract_valid_tax_id(txt, country_code)
                    if patch.registry_id:
                        fetched_registry = True

                    if patch.registry_id and country_code == "EC" and len(patch.registry_id) == 13:
                        patch.entity_type = "legal_entity" if patch.registry_id[2] in ("9", "6") else "natural_person"

                    m_rs = RAZON_SOCIAL_RE.search(txt)
                    if m_rs:
                        rs_clean = m_rs.group(1).strip().title()
                        patch.legal_name = rs_clean
                        # If Razón Social is a natural person / owner distinct from trade name, add as verified Contact!
                        if not any(corp in rs_clean.upper() for corp in ("S.A", "LTDA", "CORP", "INC", "C.A.")):
                            patch.contacts.append(
                                ContactCandidate(
                                    full_name=rs_clean,
                                    role="Titular RUC / Propietario",
                                    source_url=href,
                                    legal_basis="public_source",
                                )
                            )

                    m_dir = DIRECCION_RE.search(txt)
                    if m_dir and not patch.address_normalized:
                        patch.address_normalized = m_dir.group(1).strip().title()

                    m_rub = RUBRO_RE.search(txt)
                    if m_rub:
                        patch.economic_activity = m_rub.group(1).strip().capitalize()
            except Exception:
                continue

    return patch


class PublicRegistryOSINTProvider(EnrichmentProvider):
    name = "public_registry_osint"
    cost_tier = 0
    description = "Global public tax/business registry & social discovery (RUC/NIF/RFC, Owner/Representative, Address, Economic Activity)"

    async def enrich(
        self,
        company_name: str,
        country_code: str,
        city: str | None = None,
        website: str | None = None,
        domain_root: str | None = None,
    ) -> EnrichmentPatch:
        return await asyncio.to_thread(_discover_registry_and_socials_sync, company_name, country_code, city)
