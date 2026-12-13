"""
Global Overture Maps Places Ingestion via DuckDB Streaming (0 MB idle RAM).
Supports any country/city bounding box in 258 countries.
Usage:
  python -m etl.overture_ingest --country EC --city Quito --bbox -78.60,-0.35,-78.40,-0.05 --limit 500
"""
import argparse
import asyncio
import duckdb

from app.config import get_settings
from app.db.database import AsyncSessionLocal, init_db
from app.services.deduplicator import upsert_golden_company
from app.services.scoring_engine import compute_icp_score, detect_channel_signals_from_url, format_industry_bilingual
from app.services.web_enricher import clean_website_url, normalize_phone_e164

OVERTURE_RELEASE = "2026-11-18.0"
OVERTURE_S3_PATH = f"s3://overturemaps-us-west-2/release/{OVERTURE_RELEASE}/theme=places/type=place/*"

# Bilingual ES <-> EN keyword expansion so Spanish searches match Overture's English taxonomy
BILINGUAL_SYNONYMS: dict[str, list[str]] = {
    "tecnologia": ["tecnologia", "tecnología", "technology", "software", "computer", "electronics", "it_service", "tech"],
    "marketing": ["marketing", "publicidad", "advertising", "digital", "agency", "media", "seo"],
    "imprenta": ["imprenta", "printing", "print", "grafic", "gráfic", "design"],
    "clinica": ["clinica", "clínica", "clinic", "dental", "medical", "health", "hospital"],
    "restaurante": ["restaurante", "restaurant", "food", "cafe", "bakery"],
    "logistica": ["logistica", "logística", "logistics", "freight", "cargo", "shipping", "courier"],
    "abogado": ["abogado", "legal", "lawyer", "law_firm", "attorney"],
    "inmobiliaria": ["inmobiliaria", "real_estate", "property", "bienes raices"],
}


def _expand_keywords(keyword: str) -> list[str]:
    base = keyword.strip().lower()
    # Strip Spanish accents for lookup
    normalized = (
        base.replace("á", "a").replace("é", "e").replace("í", "i")
        .replace("ó", "o").replace("ú", "u")
    )
    terms = set(BILINGUAL_SYNONYMS.get(normalized, [base, normalized]))
    terms.add(base)
    return sorted(t for t in terms if t)


def query_overture_bbox(
    xmin: float | None = None,
    ymin: float | None = None,
    xmax: float | None = None,
    ymax: float | None = None,
    min_confidence: float = 0.6,
    limit: int = 500,
    memory_limit: str = "512MB",
    keyword: str | None = None,
    city_filter: str | None = None,
    region_filter: str | None = None,
    country_filter: str | None = None,
) -> list[dict]:
    con = duckdb.connect()
    con.execute(f"SET memory_limit='{memory_limit}';")
    con.execute("INSTALL spatial; LOAD spatial;")
    con.execute("INSTALL httpfs; LOAD httpfs;")
    con.execute("SET s3_region='us-west-2';")

    where_parts = [
        f"confidence >= {min_confidence}",
        "(operating_status IS NULL OR operating_status = 'open')",
        "(websites[1] IS NOT NULL OR phones[1] IS NOT NULL OR emails[1] IS NOT NULL OR socials[1] IS NOT NULL)",
        "coalesce(basic_category, '') NOT IN ('police_station', 'christian_place_of_worship', 'place_of_worship', 'geographic_entities', 'elementary_school', 'public_park', 'cemetery', 'bus_station', 'neighborhood', 'community_and_government')",
    ]

    if xmin is not None and ymin is not None and xmax is not None and ymax is not None:
        where_parts.append(f"bbox.xmin BETWEEN {xmin} AND {xmax}")
        where_parts.append(f"bbox.ymin BETWEEN {ymin} AND {ymax}")

    if country_filter and country_filter.strip():
        safe_cc = country_filter.strip().upper().replace("'", "''")
        where_parts.append(f"upper(coalesce(addresses[1].country, '')) = '{safe_cc}'")

    if region_filter and region_filter.strip():
        safe_reg = region_filter.strip().lower().replace("'", "''")
        where_parts.append(f"lower(coalesce(addresses[1].region, '')) LIKE '%{safe_reg}%'")

    if city_filter and city_filter.strip():
        safe_city = city_filter.strip().lower().replace("'", "''")
        where_parts.append(f"lower(coalesce(addresses[1].locality, '')) LIKE '%{safe_city}%'")

    if keyword and keyword.strip():
        terms = _expand_keywords(keyword)
        or_clauses = []
        for t in terms:
            safe = t.replace("'", "''")
            or_clauses.append(
                f"(lower(coalesce(names.primary, '')) LIKE '%{safe}%' "
                f"OR lower(coalesce(basic_category, '')) LIKE '%{safe}%' "
                f"OR lower(coalesce(taxonomy.primary, '')) LIKE '%{safe}%')"
            )
        where_parts.append("(" + " OR ".join(or_clauses) + ")")

    where_sql = "\n      AND ".join(where_parts)
    sql = f"""
    SELECT
        names.primary AS legal_name,
        coalesce(basic_category, taxonomy.primary) AS category,
        confidence,
        websites[1] AS website,
        socials[1] AS social_url,
        phones[1] AS phone,
        emails[1] AS email,
        addresses[1].freeform AS address,
        addresses[1].locality AS city,
        addresses[1].region AS region,
        addresses[1].country AS country_code,
        ST_Y(geometry) AS latitude,
        ST_X(geometry) AS longitude
    FROM read_parquet('{OVERTURE_S3_PATH}', filename=true, hive_partitioning=1)
    WHERE {where_sql}
    LIMIT {limit}
    """
    rows = con.execute(sql).fetchall()
    cols = [d[0] for d in con.description]
    return [dict(zip(cols, r)) for r in rows]


async def ingest_to_db(rows: list[dict], fallback_country: str, fallback_city: str) -> dict:
    await init_db()
    created, merged = 0, 0
    async with AsyncSessionLocal() as db:
        for row in rows:
            if not row.get("legal_name"):
                continue
            cc = (row.get("country_code") or fallback_country).upper()
            phone_e164 = normalize_phone_e164(row["phone"], cc) if row.get("phone") else None
            clean_web = clean_website_url(row.get("website"))
            clean_soc = clean_website_url(row.get("social_url"))
            website_or_social = clean_web or clean_soc
            # Guarantee at least 1 real contact channel before saving
            if not any((website_or_social, phone_e164, row.get("email"))):
                continue
            url_signals = detect_channel_signals_from_url(row.get("website"))
            soc_signals = detect_channel_signals_from_url(row.get("social_url"))
            has_wa = url_signals["has_whatsapp"] or soc_signals["has_whatsapp"]
            wa_links = list(set(url_signals["whatsapp_links"] + soc_signals["whatsapp_links"]))
            socials = {**url_signals["social_profiles"], **soc_signals["social_profiles"]}
            conf = float(row.get("confidence") or 0.7)
            base_icp = compute_icp_score(
                website=website_or_social,
                primary_email=row.get("email"),
                primary_phone_e164=phone_e164,
                has_whatsapp=has_wa,
                social_profiles=socials,
                confidence_score=conf,
                entity_type="legal_entity",
            )
            ind_es, ind_en = format_industry_bilingual(row.get("category"))
            record = {
                "country_code": cc,
                "entity_type": "legal_entity",
                "legal_name": row["legal_name"],
                "trade_name": row["legal_name"],
                "industry_en": ind_en,
                "industry_es": ind_es,
                "icp_score": base_icp,
                "city": row.get("city") or fallback_city,
                "region": row.get("region"),
                "address_normalized": row.get("address"),
                "latitude": row.get("latitude"),
                "longitude": row.get("longitude"),
                "website": website_or_social,
                "primary_phone_e164": phone_e164,
                "phones_e164": [phone_e164] if phone_e164 else [],
                "primary_email": row.get("email"),
                "has_whatsapp": has_wa,
                "whatsapp_links": wa_links,
                "social_profiles": socials,
                "confidence_score": conf,
            }
            _, is_new = await upsert_golden_company(db, record, "overture_maps")
            if is_new:
                created += 1
            else:
                merged += 1
        await db.commit()
    return {"created": created, "merged": merged, "total_processed": len(rows)}


def main():
    parser = argparse.ArgumentParser(description="Voryx Global Overture Maps DuckDB Ingestor")
    parser.add_argument("--country", required=True, help="ISO-2 country code (e.g. EC, US, MX, ES)")
    parser.add_argument("--city", required=True, help="Target city name")
    parser.add_argument("--bbox", required=True, help="xmin,ymin,xmax,ymax")
    parser.add_argument("--min-confidence", type=float, default=0.6)
    parser.add_argument("--limit", type=int, default=500)
    args = parser.parse_args()

    xmin, ymin, xmax, ymax = [float(x.strip()) for x in args.bbox.split(",")]
    settings = get_settings()
    rows = query_overture_bbox(xmin, ymin, xmax, ymax, args.min_confidence, args.limit, settings.duckdb_memory_limit)
    stats = asyncio.run(ingest_to_db(rows, args.country, args.city))
    print(f"[Voryx ETL] Overture Maps ({args.country}/{args.city}): {stats}")


if __name__ == "__main__":
    main()
