"""
Seed realistic global B2B leads (US, EC, MX, ES) for instant local testing & UI preview.
Usage: python -m etl.seed_demo
"""
import asyncio
from app.db.database import AsyncSessionLocal, init_db
from app.services.deduplicator import upsert_golden_company

DEMO_COMPANIES = [
    {
        "country_code": "EC", "registry_id": "1792345678001", "entity_type": "legal_entity",
        "legal_name": "Andes Health Dental S.A.", "trade_name": "Clínica Dental Andes",
        "isic_code": "8620", "industry_en": "Dental Clinics", "industry_es": "Clínicas Dentales",
        "business_model": "B2C", "estimated_size": "small", "icp_score": 92,
        "summary_en": "Multi-specialty dental clinic in Quito with active Meta Ads and WhatsApp booking.",
        "summary_es": "Clínica dental multiespecialidad en Quito con anuncios activos en Meta y agenda por WhatsApp.",
        "region": "Pichincha", "city": "Quito", "latitude": -0.1807, "longitude": -78.4678,
        "website": "https://clinicadentalandes.ec", "primary_phone_e164": "+593991234567",
        "primary_email": "citas@clinicadentalandes.ec", "has_whatsapp": True,
        "whatsapp_links": ["https://wa.me/593991234567"], "has_active_ads": True,
        "tech_stack": ["WordPress", "Meta Pixel", "Google Ads"], "rating": 4.8, "reviews_count": 142,
    },
    {
        "country_code": "US", "registry_id": "US-FL-8839201", "entity_type": "legal_entity",
        "legal_name": "Biscayne Freight & Logistics LLC", "trade_name": "Biscayne Logistics",
        "isic_code": "5229", "industry_en": "Freight & Logistics", "industry_es": "Logística y Carga",
        "business_model": "B2B", "estimated_size": "medium", "icp_score": 88,
        "summary_en": "International freight forwarder based in Miami serving LATAM trade lanes.",
        "summary_es": "Operador logístico internacional en Miami enfocado en rutas comerciales LATAM.",
        "region": "Florida", "city": "Miami", "latitude": 25.7617, "longitude": -80.1918,
        "website": "https://biscaynelogistics.com", "primary_phone_e164": "+13055550192",
        "primary_email": "sales@biscaynelogistics.com", "has_whatsapp": True,
        "whatsapp_links": ["https://wa.me/13055550192"], "has_active_ads": True,
        "tech_stack": ["HubSpot", "Google Ads", "Webflow"], "rating": 4.6, "reviews_count": 89,
    },
    {
        "country_code": "MX", "registry_id": "MX-CDMX-440192", "entity_type": "legal_entity",
        "legal_name": "Soluciones Industriales Azteca S.A. de C.V.", "trade_name": "Azteca Industrial",
        "isic_code": "2819", "industry_en": "Industrial Machinery", "industry_es": "Maquinaria Industrial",
        "business_model": "B2B", "estimated_size": "medium", "icp_score": 85,
        "summary_en": "B2B distributor of automation machinery and ERP-integrated spare parts in Mexico City.",
        "summary_es": "Distribuidor B2B de maquinaria de automatización y repuestos en Ciudad de México.",
        "region": "CDMX", "city": "Ciudad de México", "latitude": 19.4326, "longitude": -99.1332,
        "website": "https://aztecaindustrial.mx", "primary_phone_e164": "+525512345678",
        "primary_email": "ventas@aztecaindustrial.mx", "has_whatsapp": True,
        "whatsapp_links": ["https://wa.me/525512345678"], "has_active_ads": False,
        "tech_stack": ["Odoo", "Shopify"], "rating": 4.7, "reviews_count": 64,
    },
    {
        "country_code": "ES", "registry_id": "ES-B87654321", "entity_type": "legal_entity",
        "legal_name": "Iberia Solar Engineering S.L.", "trade_name": "Iberia Solar",
        "isic_code": "3510", "industry_en": "Renewable Energy", "industry_es": "Energía Renovable",
        "business_model": "B2B", "estimated_size": "small", "icp_score": 90,
        "summary_en": "Commercial solar EPC firm in Madrid targeting industrial rooftops.",
        "summary_es": "Ingeniería fotovoltaica comercial en Madrid enfocada en naves industriales.",
        "region": "Madrid", "city": "Madrid", "latitude": 40.4168, "longitude": -3.7038,
        "website": "https://iberiasolar.es", "primary_phone_e164": "+34911234567",
        "primary_email": "info@iberiasolar.es", "has_whatsapp": False,
        "whatsapp_links": [], "has_active_ads": True,
        "tech_stack": ["WordPress", "Stripe", "Meta Pixel"], "rating": 4.9, "reviews_count": 115,
    },
]


async def seed() -> None:
    await init_db()
    async with AsyncSessionLocal() as db:
        for item in DEMO_COMPANIES:
            await upsert_golden_company(db, item, "demo_seed")
        await db.commit()
    print(f"[Voryx Seed] Inserted/merged {len(DEMO_COMPANIES)} global demo companies.")


if __name__ == "__main__":
    asyncio.run(seed())
