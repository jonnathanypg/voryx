import re
from urllib.parse import urljoin, urlparse
import extruct
import phonenumbers
import trafilatura
from bs4 import BeautifulSoup
from curl_cffi.requests import AsyncSession

from app.services.email_validator import validate_email_sync

EMAIL_PATTERN = re.compile(r"[a-zA-Z0-9._%+-]+@[a-zA-Z0-9.-]+\.[a-zA-Z]{2,}")
WHATSAPP_PATTERN = re.compile(r"https?://(?:wa\.me|api\.whatsapp\.com/send)[^\s\"'<>]+", re.I)

SOCIAL_PATTERNS = {
    "linkedin": re.compile(r"https?://(?:www\.)?linkedin\.com/(?:company|in)/[^\s\"'<>]+", re.I),
    "instagram": re.compile(r"https?://(?:www\.)?instagram\.com/[a-zA-Z0-9_.]+/?", re.I),
    "facebook": re.compile(r"https?://(?:www\.)?facebook\.com/[a-zA-Z0-9_.]+/?", re.I),
    "x": re.compile(r"https?://(?:www\.)?(?:twitter|x)\.com/[a-zA-Z0-9_]+/?", re.I),
    "tiktok": re.compile(r"https?://(?:www\.)?tiktok\.com/@[a-zA-Z0-9_.]+/?", re.I),
    "youtube": re.compile(r"https?://(?:www\.)?youtube\.com/(?:@|channel/|c/)[^\s\"'<>]+", re.I),
}

TECH_SIGNATURES = {
    "Shopify": ("cdn.shopify.com", "shopify-section"),
    "WordPress": ("wp-content/", "wp-includes/"),
    "WooCommerce": ("woocommerce", "wc-block"),
    "Webflow": ("webflow.js", "w-webflow-badge"),
    "HubSpot": ("js.hs-scripts.com", "hs-analytics"),
    "Meta Pixel": ("connect.facebook.net/en_US/fbevents.js", "fbq("),
    "Google Ads": ("googletagmanager.com/gtag", "googleadservices.com"),
    "Stripe": ("js.stripe.com",),
    "Odoo": ("/web/static/", "odoo"),
}


JUNK_WEBSITE_DOMAINS = {
    "google.com", "google.com.ec", "google.es", "google.com.mx", "google.com.co",
    "gmail.com", "hotmail.com", "outlook.com", "yahoo.com", "live.com",
    "example.com", "localhost", "bit.ly", "goo.gl",
}


def extract_domain_root(url: str | None) -> str | None:
    if not url:
        return None
    if not url.startswith(("http://", "https://")):
        url = f"https://{url}"
    host = urlparse(url).netloc.lower()
    if host.startswith("www."):
        host = host[4:]
    if not host or host in JUNK_WEBSITE_DOMAINS:
        return None
    return host


def clean_website_url(url: str | None) -> str | None:
    """Return None if the URL is a known placeholder/junk domain (e.g. google.com.ec)."""
    if not url:
        return None
    return url if extract_domain_root(url) is not None else None


def normalize_phone_e164(raw_phone: str, default_region: str = "US") -> str | None:
    try:
        parsed = phonenumbers.parse(raw_phone, default_region)
        if phonenumbers.is_valid_number(parsed):
            return phonenumbers.format_number(parsed, phonenumbers.PhoneNumberFormat.E164)
    except Exception:
        return None
    return None


def parse_html_signals(html: str, base_url: str, country_code: str = "US") -> dict:
    """Deterministic extraction of emails, phones, WhatsApp, socials, JSON-LD, tech stack & clean text."""
    emails_raw = set(EMAIL_PATTERN.findall(html))
    # Filter obvious image/asset false positives
    emails_clean = {
        e.lower() for e in emails_raw
        if not e.lower().endswith((".png", ".jpg", ".jpeg", ".svg", ".webp", ".gif", ".css", ".js"))
    }

    whatsapp_links = sorted(set(WHATSAPP_PATTERN.findall(html)))
    socials: dict[str, str] = {}
    cms_handles = {
        "wix", "wixstudio", "wordpress", "shopify", "squarespace", "webflow",
        "godaddy", "whatsapp", "sharer", "share", "intent", "home", "p", "reel",
    }
    for platform, pattern in SOCIAL_PATTERNS.items():
        for match in pattern.finditer(html):
            url_cand = match.group(0).rstrip("/")
            tail = url_cand.rsplit("/", 1)[-1].lower()
            if tail and tail not in cms_handles and "wix" not in tail:
                socials[platform] = url_cand
                break

    # Tech stack & ad pixels detection
    html_lower = html.lower()
    tech_stack = [
        tech for tech, markers in TECH_SIGNATURES.items()
        if any(m.lower() in html_lower for m in markers)
    ]
    has_active_ads = any(t in tech_stack for t in ("Meta Pixel", "Google Ads"))

    # Structured JSON-LD (schema.org/Organization & LocalBusiness)
    json_ld_data = {}
    try:
        extracted = extruct.extract(html, base_url=base_url, syntaxes=["json-ld"])
        for item in extracted.get("json-ld", []):
            if isinstance(item, dict) and item.get("@type") in ("Organization", "LocalBusiness", "Corporation"):
                json_ld_data = item
                if item.get("email"):
                    emails_clean.add(str(item["email"]).replace("mailto:", "").lower())
                break
    except Exception:
        pass

    # Clean text for LLM classification (saves 80%+ tokens vs raw HTML)
    clean_text = trafilatura.extract(html, include_comments=False, include_tables=False) or ""
    if not clean_text:
        soup = BeautifulSoup(html, "lxml")
        clean_text = " ".join(soup.get_text(" ", strip=True).split())[:3000]

    # Validate emails (MX check + filter Sentry/Wix telemetry & disposable domains)
    validated_emails = []
    for em in sorted(emails_clean)[:10]:
        res = validate_email_sync(em, check_dns=True)
        if res.is_disposable or res.status == "invalid":
            continue
        validated_emails.append({
            "email": res.email,
            "mx_valid": res.mx_valid,
            "is_role": res.is_role_account,
            "status": res.status,
        })

    return {
        "domain_root": extract_domain_root(base_url),
        "emails": validated_emails,
        "whatsapp_links": whatsapp_links,
        "has_whatsapp": len(whatsapp_links) > 0,
        "social_profiles": socials,
        "tech_stack": tech_stack,
        "has_active_ads": has_active_ads,
        "json_ld": json_ld_data,
        "clean_text": clean_text[:4000],
    }


async def enrich_website(url: str, country_code: str = "US") -> dict:
    """Fetch homepage (+ /contact or /contacto if needed) using curl_cffi TLS impersonation."""
    if not url.startswith(("http://", "https://")):
        url = f"https://{url}"

    async with AsyncSession(impersonate="chrome124", timeout=15) as session:
        resp = await session.get(url, allow_redirects=True)
        resp.raise_for_status()
        signals = parse_html_signals(resp.text, str(resp.url), country_code=country_code)

        # If no emails found on homepage, probe /contact or /contacto politely
        if not signals["emails"]:
            for path in ("/contact", "/contacto", "/about", "/nosotros"):
                try:
                    sub = await session.get(urljoin(str(resp.url), path), allow_redirects=True)
                    if sub.status_code == 200 and len(sub.text) > 500:
                        sub_signals = parse_html_signals(sub.text, str(sub.url), country_code=country_code)
                        if sub_signals["emails"]:
                            signals["emails"] = sub_signals["emails"]
                            break
                except Exception:
                    continue
        return signals
