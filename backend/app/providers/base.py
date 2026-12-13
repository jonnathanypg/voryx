from abc import ABC, abstractmethod
from dataclasses import dataclass, field


@dataclass
class ContactCandidate:
    full_name: str
    role: str | None = None
    email: str | None = None
    phone_e164: str | None = None
    linkedin_url: str | None = None
    source_url: str | None = None
    legal_basis: str = "public_source"


@dataclass
class EnrichmentPatch:
    provider_name: str
    registry_id: str | None = None
    legal_name: str | None = None
    entity_type: str | None = None
    address_normalized: str | None = None
    economic_activity: str | None = None
    website: str | None = None
    primary_email: str | None = None
    primary_phone_e164: str | None = None
    whatsapp_links: list[str] = field(default_factory=list)
    social_profiles: dict[str, str] = field(default_factory=dict)
    tech_stack: list[str] = field(default_factory=list)
    has_active_ads: bool = False
    clean_text: str = ""
    contacts: list[ContactCandidate] = field(default_factory=list)


class EnrichmentProvider(ABC):
    """
    Modular Waterfall Provider Interface (Global, Cost-Ordered).
    Add any free OSINT scraper or paid BYOK API by subclassing this class.
    """
    name: str
    cost_tier: int = 0  # 0 = Free ($0), 1 = Micro-cost, 2 = Paid BYOK API
    description: str = ""

    @property
    def enabled(self) -> bool:
        return True

    @abstractmethod
    async def enrich(
        self,
        company_name: str,
        country_code: str,
        city: str | None = None,
        website: str | None = None,
        domain_root: str | None = None,
    ) -> EnrichmentPatch:
        raise NotImplementedError
