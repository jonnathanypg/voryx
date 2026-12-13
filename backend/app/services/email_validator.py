import re
from dataclasses import dataclass
import dns.resolver

EMAIL_REGEX = re.compile(r"^[a-zA-Z0-9._%+-]+@[a-zA-Z0-9.-]+\.[a-zA-Z]{2,}$")

DISPOSABLE_DOMAINS = {
    "mailinator.com", "guerrillamail.com", "tempmail.com", "10minutemail.com",
    "yopmail.com", "throwawaymail.com", "sharklasers.com", "trashmail.com",
    "getnada.com", "dispostable.com", "maildrop.cc",
    # Telemetry / CMS / SDK false-positive domains
    "sentry.io", "sentry-next.wixpress.com", "wixpress.com", "wix.com",
    "example.com", "w3.org", "schema.org", "googleapis.com", "cloudflare.com",
}

ROLE_PREFIXES = {
    "info", "ventas", "sales", "contacto", "contact", "hola", "hello",
    "admin", "soporte", "support", "billing", "facturacion", "gerencia",
    "marketing", "press", "hr", "rrhh", "jobs", "legal", "privacy",
}


@dataclass
class EmailValidationResult:
    email: str
    syntax_valid: bool
    is_disposable: bool
    is_role_account: bool
    mx_valid: bool
    null_mx: bool
    status: str  # safe | risky | invalid


def validate_email_sync(email: str, check_dns: bool = True) -> EmailValidationResult:
    """Zero-container email validator: syntax + disposable + RFC 7505 Null-MX + MX lookup."""
    cleaned = email.strip().lower()
    if not EMAIL_REGEX.match(cleaned):
        return EmailValidationResult(cleaned, False, False, False, False, False, "invalid")

    local_part, domain = cleaned.rsplit("@", 1)
    is_disposable = domain in DISPOSABLE_DOMAINS
    is_role = local_part in ROLE_PREFIXES

    if is_disposable:
        return EmailValidationResult(cleaned, True, True, is_role, False, False, "invalid")

    if not check_dns:
        return EmailValidationResult(cleaned, True, False, is_role, True, False, "safe" if is_role else "risky")

    try:
        resolver = dns.resolver.Resolver()
        resolver.lifetime = 3.0
        answers = resolver.resolve(domain, "MX")
        mx_hosts = [str(r.exchange).strip() for r in answers]
        # RFC 7505 Null-MX: single record "." means domain explicitly refuses email
        if len(mx_hosts) == 1 and mx_hosts[0] == ".":
            return EmailValidationResult(cleaned, True, False, is_role, False, True, "invalid")
        if mx_hosts:
            return EmailValidationResult(cleaned, True, False, is_role, True, False, "safe")
    except Exception:
        return EmailValidationResult(cleaned, True, False, is_role, False, False, "invalid")

    return EmailValidationResult(cleaned, True, False, is_role, False, False, "invalid")
