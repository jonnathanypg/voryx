"""
Zero-Token Deterministic + Feature-Weighted B2B ICP Scoring Engine (inspired by Aikrofy).
Computes 0-100 ICP score in <1ms with ZERO LLM tokens.
"""
FREE_EMAIL_DOMAINS = {
    "gmail.com", "hotmail.com", "outlook.com", "yahoo.com", "live.com", "icloud.com", "protonmail.com"
}

B2B_HIGH_VALUE_TECH = {"Odoo", "HubSpot", "Shopify", "Stripe", "WordPress", "WooCommerce", "Webflow"}

# Clean bilingual ES/EN dictionary for Overture Maps snake_case categories
OVERTURE_INDUSTRY_MAP: dict[str, tuple[str, str]] = {
    "b2b_office_and_professional_service": ("Servicios B2B y Oficina", "B2B & Office Services"),
    "b2b_service": ("Servicios B2B", "B2B Services"),
    "professional_service": ("Servicios Profesionales", "Professional Services"),
    "hardware_home_and_garden_store": ("Ferretería y Hogar", "Hardware & Home"),
    "electronics_store": ("Tecnología y Electrónica", "Electronics & Tech"),
    "printing_service": ("Imprenta y Gráfica", "Printing & Graphics"),
    "media_service": ("Medios y Comunicación", "Media & Communications"),
    "fashion_and_apparel_store": ("Moda y Vestimenta", "Fashion & Apparel"),
    "automotive_service": ("Servicios Automotrices", "Automotive Services"),
    "financial_service": ("Servicios Financieros", "Financial Services"),
    "travel_service": ("Turismo y Viajes", "Travel & Tourism"),
    "personal_or_beauty_service": ("Belleza y Cuidado Personal", "Beauty & Personal Care"),
    "wellness_service": ("Bienestar y Salud", "Wellness & Health"),
    "health_care": ("Salud y Farmacia", "Healthcare & Pharmacy"),
    "pharmacy_and_drug_store": ("Farmacia", "Pharmacy"),
    "animal_or_pet_service": ("Veterinaria y Mascotas", "Pet & Veterinary Services"),
    "food_and_drink": ("Alimentos y Bebidas", "Food & Beverage"),
    "food_and_beverage_store": ("Distribuidora de Alimentos", "Food & Beverage Store"),
    "restaurant": ("Restaurante", "Restaurant"),
    "casual_eatery": ("Comida Casual", "Casual Eatery"),
    "cafe": ("Cafetería", "Cafe"),
    "hotel": ("Hotel y Hospedaje", "Hotel & Lodging"),
    "lodging": ("Alojamiento", "Lodging"),
    "manufacturer": ("Manufactura e Industria", "Manufacturing"),
    "technical_service": ("Servicio Técnico", "Technical Service"),
    "supplier_or_distributor": ("Proveedores y Distribución", "Suppliers & Distribution"),
    "corporate_or_business_office": ("Oficina Corporativa", "Corporate Office"),
    "event_or_party_service": ("Eventos y Producción", "Events & Production"),
    "legal_service": ("Servicios Legales", "Legal Services"),
    "home_service": ("Servicios del Hogar", "Home Services"),
    "shopping": ("Comercio y Retail", "Retail & Shopping"),
    "shopping_mall": ("Centro Comercial", "Shopping Mall"),
    "convenience_store": ("Tienda de Conveniencia", "Convenience Store"),
    "toys_and_games_store": ("Juguetería", "Toys & Games"),
    "flowers_and_gifts_store": ("Florería y Regalos", "Flowers & Gifts"),
    "education": ("Educación", "Education"),
    "college_university": ("Educación Superior", "Higher Education"),
    "specialty_school": ("Academia Especializada", "Specialty School"),
    "place_of_learning": ("Centro Educativo", "Learning Center"),
    "gym": ("Gimnasio y Fitness", "Gym & Fitness"),
    "sport_league": ("Deportes y Clubes", "Sports & Clubs"),
    "sport_or_recreation_club": ("Club Recreativo", "Recreation Club"),
    "amusement_park": ("Entretenimiento", "Entertainment"),
    "arts_and_entertainment": ("Arte y Entretenimiento", "Arts & Entertainment"),
    "museum": ("Cultura y Museo", "Culture & Museum"),
    "diagnostics_imaging_or_lab_service": ("Laboratorio, Diagnóstico", "Diagnostics, Lab"),
    "reproductive_perinatal_and_womens_care": ("Clínica, Salud Femenina", "Clinic, Women's Health"),
    "real_estate_service": ("Inmobiliaria, Bienes Raíces", "Real Estate, Property"),
    "b2b_transportation_and_storage_service": ("Transporte B2B, Logística", "B2B Transport, Logistics"),
    "b2b_industrial_and_machine_service": ("Industrial, Maquinaria B2B", "Industrial, B2B Machinery"),
    "b2b_energy_and_utility_service": ("Energía, Servicios B2B", "Energy, B2B Utilities"),
    "agricultural_service": ("Agricultura, Agroindustria", "Agriculture, Agribusiness"),
    "attorney_or_law_firm": ("Abogados, Estudio Jurídico", "Attorneys, Law Firm"),
    "dental_clinic": ("Clínica Dental, Odontología", "Dental Clinic, Dentistry"),
    "specialized_health_care": ("Salud Especializada, Clínica", "Specialized Healthcare, Clinic"),
    "hospital": ("Hospital, Salud", "Hospital, Healthcare"),
    "government_office": ("Entidad Pública, Gobierno", "Government, Public Sector"),
    "social_or_community_service": ("Organización Social, Comunidad", "Social Org, Community"),
    "family_service": ("Servicios Familiares", "Family Services"),
    "historic_site": ("Turismo, Sitio Histórico", "Tourism, Historic Site"),
    "middle_school": ("Colegio, Educación", "Middle School, Education"),
    "preschool": ("Preescolar, Educación", "Preschool, Education"),
    "library": ("Biblioteca, Educación", "Library, Education"),
    "animal_and_pet_store": ("Mascotas, Tienda", "Pet Store, Retail"),
    "animal_attraction": ("Ecoturismo, Naturaleza", "Ecotourism, Nature"),
    "religious_organization": ("Organización Religiosa", "Religious Organization"),
}


def format_industry_bilingual(raw_category: str | None) -> tuple[str | None, str | None]:
    """Return clean comma-separated multi-tags (industry_es, industry_en)."""
    if not raw_category or not raw_category.strip():
        return None, None
    key = raw_category.strip().lower().replace(" ", "_")
    if key in OVERTURE_INDUSTRY_MAP:
        es, en = OVERTURE_INDUSTRY_MAP[key]
        return es.replace(" y ", ", "), en.replace(" & ", ", ")
    pretty = raw_category.strip().replace("_", " ").replace(" And ", ", ").replace(" and ", ", ").replace(" y ", ", ").replace(" & ", ", ")
    tags = [t.strip().title() for t in pretty.split(",") if t.strip()]
    joined = ", ".join(dict.fromkeys(tags))
    return joined, joined


def detect_channel_signals_from_url(url: str | None) -> dict:
    """Detect WhatsApp and social channels directly from a website/social URL."""
    has_wa = False
    wa_links: list[str] = []
    socials: dict[str, str] = {}
    if not url:
        return {"has_whatsapp": False, "whatsapp_links": [], "social_profiles": {}}

    low = url.lower()
    if "wa.me/" in low or "api.whatsapp.com" in low or "whatsapp.com/send" in low:
        has_wa = True
        wa_links.append(url)
    elif "instagram.com/" in low:
        socials["instagram"] = url
    elif "facebook.com/" in low:
        socials["facebook"] = url
    elif "tiktok.com/" in low:
        socials["tiktok"] = url
    elif "youtube.com/" in low or "youtu.be/" in low:
        socials["youtube"] = url
    elif "linkedin.com/" in low:
        socials["linkedin"] = url

    return {"has_whatsapp": has_wa, "whatsapp_links": wa_links, "social_profiles": socials}


def compute_icp_score(
    *,
    website: str | None = None,
    primary_email: str | None = None,
    primary_phone_e164: str | None = None,
    has_whatsapp: bool = False,
    has_active_ads: bool = False,
    tech_stack: list[str] | None = None,
    social_profiles: dict | None = None,
    confidence_score: float = 0.7,
    entity_type: str = "legal_entity",
) -> int:
    """
    Zero-token B2B ICP Scoring (0-100):
      - Legal entity: +10
      - Corporate website (not just social): +15 (social link: +8)
      - Corporate email: +15 (free email: +8)
      - Valid E.164 phone: +12
      - WhatsApp detected: +15
      - Active Ads (Meta Pixel / Google Ads): +15
      - Tech stack detected: +10
      - High data confidence (>= 0.80): +8
    """
    score = 0
    if entity_type == "legal_entity":
        score += 10

    if website:
        low = website.lower()
        is_social_only = any(s in low for s in ("facebook.com", "instagram.com", "tiktok.com", "youtube.com", "wa.me", "whatsapp.com"))
        score += 8 if is_social_only else 15

    if primary_email and "@" in primary_email:
        domain = primary_email.rsplit("@", 1)[1].lower()
        score += 8 if domain in FREE_EMAIL_DOMAINS else 15

    if primary_phone_e164:
        score += 12

    if has_whatsapp:
        score += 15

    if has_active_ads:
        score += 15

    if tech_stack:
        if any(t in B2B_HIGH_VALUE_TECH for t in tech_stack):
            score += 10
        else:
            score += 5
    elif social_profiles:
        score += 5

    if confidence_score >= 0.80:
        score += 8
    elif confidence_score >= 0.65:
        score += 4

    return min(100, max(0, score))
