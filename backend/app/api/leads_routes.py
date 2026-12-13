import csv
import io
from datetime import datetime, timezone
from fastapi import APIRouter, BackgroundTasks, Depends, HTTPException, Query
from fastapi.responses import StreamingResponse
from pydantic import BaseModel
from sqlalchemy import func, or_, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.db.database import AsyncSessionLocal, get_db
from app.db.models import CompanyContact, CompanyContribution, GoldenCompany, SuppressionOptOut, User, UserLead
from app.services.aikrofy_push import is_suppressed, push_companies_to_aikrofy
from app.services.auth import get_current_user, hash_identifier
from app.services.deduplicator import upsert_golden_company
from app.services.llm_router import classify_company_with_ai
from app.services.web_enricher import enrich_website

router = APIRouter(prefix="/v1/leads", tags=["Leads"])


class LeadCreateRequest(BaseModel):
    country_code: str = "US"
    legal_name: str
    trade_name: str | None = None
    registry_id: str | None = None
    entity_type: str = "legal_entity"
    city: str | None = None
    region: str | None = None
    website: str | None = None
    primary_phone_e164: str | None = None
    primary_email: str | None = None


class PushAikrofyRequest(BaseModel):
    company_ids: list[str]
    funnel_stage: str = "prospect"
    aikrofy_api_url: str | None = None
    aikrofy_api_key: str | None = None


class OptOutRequest(BaseModel):
    identifier: str
    identifier_type: str = "email"  # email | phone | domain | registry_id
    reason: str | None = None


class DiscoverRequest(BaseModel):
    city: str | None = None
    region: str | None = None
    country_code: str | None = None
    keyword: str | None = None
    limit: int = 50


def _serialize_company(c: GoldenCompany) -> dict:
    return {
        "id": c.id,
        "country_code": c.country_code,
        "registry_id": c.registry_id,
        "entity_type": c.entity_type,
        "legal_name": c.legal_name,
        "trade_name": c.trade_name,
        "isic_code": c.isic_code,
        "industry_en": c.industry_en,
        "industry_es": c.industry_es,
        "business_model": c.business_model,
        "estimated_size": c.estimated_size,
        "icp_score": c.icp_score,
        "summary_en": c.summary_en,
        "summary_es": c.summary_es,
        "region": c.region,
        "city": c.city,
        "address_normalized": c.address_normalized,
        "latitude": c.latitude,
        "longitude": c.longitude,
        "website": c.website,
        "domain_root": c.domain_root,
        "primary_phone_e164": c.primary_phone_e164,
        "primary_email": c.primary_email,
        "emails": c.emails,
        "whatsapp_links": c.whatsapp_links,
        "has_whatsapp": c.has_whatsapp,
        "social_profiles": c.social_profiles,
        "tech_stack": c.tech_stack,
        "has_active_ads": c.has_active_ads,
        "rating": c.rating,
        "reviews_count": c.reviews_count,
        "confidence_score": c.confidence_score,
        "enriched_at": c.enriched_at.isoformat() if c.enriched_at else None,
    }


@router.get("/search")
async def search_leads(
    q: str | None = Query(None, description="Keyword / semantic query"),
    country_code: str | None = Query(None),
    region: str | None = Query(None),
    city: str | None = Query(None),
    min_icp: int = Query(0, ge=0, le=100),
    has_whatsapp: bool | None = Query(None),
    has_active_ads: bool | None = Query(None),
    entity_type: str | None = Query(None),
    limit: int = Query(150, ge=1, le=500),
    offset: int = Query(0, ge=0),
    user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    # Normal users see their own unlocked leads; SuperAdmin sees the entire Global Master Matrix
    is_superadmin = user.role == "superadmin"
    if is_superadmin:
        stmt = select(GoldenCompany).where(GoldenCompany.icp_score >= min_icp)
    else:
        stmt = (
            select(GoldenCompany)
            .join(UserLead, UserLead.company_id == GoldenCompany.id)
            .where(UserLead.user_id == user.id, GoldenCompany.icp_score >= min_icp)
        )

    if country_code:
        stmt = stmt.where(GoldenCompany.country_code == country_code.upper())
    if region:
        stmt = stmt.where(GoldenCompany.region.ilike(f"%{region}%"))
    if city:
        stmt = stmt.where(GoldenCompany.city.ilike(f"%{city}%"))
    if has_whatsapp is not None:
        stmt = stmt.where(GoldenCompany.has_whatsapp == has_whatsapp)
    if has_active_ads is not None:
        stmt = stmt.where(GoldenCompany.has_active_ads == has_active_ads)
    if entity_type:
        stmt = stmt.where(GoldenCompany.entity_type == entity_type)
    if q:
        from etl.overture_ingest import _expand_keywords
        terms = _expand_keywords(q)
        term_clauses = []
        for t in terms:
            like_q = f"%{t}%"
            term_clauses.append(
                or_(
                    GoldenCompany.legal_name.ilike(like_q),
                    GoldenCompany.trade_name.ilike(like_q),
                    GoldenCompany.industry_en.ilike(like_q),
                    GoldenCompany.industry_es.ilike(like_q),
                    GoldenCompany.summary_en.ilike(like_q),
                    GoldenCompany.summary_es.ilike(like_q),
                    GoldenCompany.city.ilike(like_q),
                )
            )
        stmt = stmt.where(or_(*term_clauses))

    count_stmt = select(func.count()).select_from(stmt.subquery())
    total_matching = (await db.execute(count_stmt)).scalar() or 0

    stmt = stmt.order_by(GoldenCompany.icp_score.desc(), GoldenCompany.updated_at.desc()).offset(offset).limit(limit)
    res = await db.execute(stmt)
    companies = res.scalars().all()

    # Fetch which of these companies are already saved in the user's private workspace
    saved_res = await db.execute(
        select(UserLead.company_id).where(
            UserLead.user_id == user.id,
            UserLead.company_id.in_([c.id for c in companies]) if companies else False,
        )
    )
    saved_ids = set(saved_res.scalars().all())

    # LOPDP / GDPR Opt-out filter
    visible = []
    for c in companies:
        if not await is_suppressed(db, c):
            row = _serialize_company(c)
            row["saved_by_me"] = c.id in saved_ids
            visible.append(row)

    return {"total": total_matching, "limit": limit, "offset": offset, "items": visible}


@router.get("/stats")
async def leads_stats(user: User = Depends(get_current_user), db: AsyncSession = Depends(get_db)):
    if user.role == "superadmin":
        base_filter = []
        total = (await db.execute(select(func.count(GoldenCompany.id)))).scalar() or 0
        with_email = (await db.execute(select(func.count(GoldenCompany.id)).where(GoldenCompany.primary_email.isnot(None)))).scalar() or 0
        with_phone = (await db.execute(select(func.count(GoldenCompany.id)).where(GoldenCompany.primary_phone_e164.isnot(None)))).scalar() or 0
        with_wa = (await db.execute(select(func.count(GoldenCompany.id)).where(GoldenCompany.has_whatsapp == True))).scalar() or 0
        with_web = (await db.execute(select(func.count(GoldenCompany.id)).where(GoldenCompany.website.isnot(None)))).scalar() or 0
    else:
        j = select(func.count(GoldenCompany.id)).join(UserLead, UserLead.company_id == GoldenCompany.id).where(UserLead.user_id == user.id)
        total = (await db.execute(j)).scalar() or 0
        with_email = (await db.execute(j.where(GoldenCompany.primary_email.isnot(None)))).scalar() or 0
        with_phone = (await db.execute(j.where(GoldenCompany.primary_phone_e164.isnot(None)))).scalar() or 0
        with_wa = (await db.execute(j.where(GoldenCompany.has_whatsapp == True))).scalar() or 0
        with_web = (await db.execute(j.where(GoldenCompany.website.isnot(None)))).scalar() or 0
    return {
        "total_companies": total,
        "with_email": with_email,
        "with_phone": with_phone,
        "with_whatsapp": with_wa,
        "with_website": with_web,
    }


@router.post("")
async def create_lead(
    payload: LeadCreateRequest,
    user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    comp, created = await upsert_golden_company(db, payload.model_dump(), "manual_api")
    await db.commit()
    await db.refresh(comp)
    return {"created": created, "company": _serialize_company(comp)}


async def _run_enrichment_task(company_id: str, provider: str | None = None) -> None:
    async with AsyncSessionLocal() as db:
        res = await db.execute(select(GoldenCompany).where(GoldenCompany.id == company_id))
        comp = res.scalar_one_or_none()
        if not comp or not comp.website:
            return
        try:
            signals = await enrich_website(comp.website, comp.country_code)
            comp.domain_root = signals["domain_root"] or comp.domain_root
            comp.emails = signals["emails"]
            if signals["emails"] and not comp.primary_email:
                comp.primary_email = signals["emails"][0]["email"]
            comp.whatsapp_links = signals["whatsapp_links"]
            comp.has_whatsapp = signals["has_whatsapp"]
            comp.social_profiles = signals["social_profiles"]
            comp.tech_stack = signals["tech_stack"]
            comp.has_active_ads = signals["has_active_ads"]

            ai_cls = await classify_company_with_ai(
                company_name=comp.trade_name or comp.legal_name,
                country_code=comp.country_code,
                clean_text=signals["clean_text"],
                tech_stack=signals["tech_stack"],
                provider=provider,
            )
            comp.isic_code = ai_cls.isic_code
            comp.industry_en = ai_cls.industry_en
            comp.industry_es = ai_cls.industry_es
            comp.business_model = ai_cls.business_model
            comp.estimated_size = ai_cls.estimated_size
            comp.icp_score = ai_cls.icp_score
            comp.summary_en = ai_cls.summary_en
            comp.summary_es = ai_cls.summary_es
            comp.enriched_at = datetime.now(timezone.utc)
            await db.commit()
        except Exception:
            await db.rollback()


@router.post("/{company_id}/enrich")
async def trigger_enrich(
    company_id: str,
    user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    """
    Generate commercial context/observations for ANY company (with or without website).
    If it has a website, also extracts emails (MX), WhatsApp links & clean text.
    """
    from app.services.scoring_engine import compute_icp_score
    from app.config import get_settings

    res = await db.execute(select(GoldenCompany).where(GoldenCompany.id == company_id))
    comp = res.scalar_one_or_none()
    if not comp:
        raise HTTPException(status_code=404, detail="Company not found")

    NON_CORPORATE_HOSTS = (
        "wa.me", "whatsapp.com", "facebook.com", "instagram.com",
        "tiktok.com", "youtube.com", "youtu.be", "twitter.com", "x.com",
    )
    is_corporate_web = bool(comp.website) and not any(h in comp.website.lower() for h in NON_CORPORATE_HOSTS)

    clean_text = ""
    if is_corporate_web:
        try:
            signals = await enrich_website(comp.website, comp.country_code)
            comp.domain_root = signals["domain_root"] or comp.domain_root
            if signals["emails"]:
                comp.emails = signals["emails"]
                if not comp.primary_email:
                    comp.primary_email = signals["emails"][0]["email"]
            if signals["whatsapp_links"]:
                comp.whatsapp_links = list(set((comp.whatsapp_links or []) + signals["whatsapp_links"]))
                comp.has_whatsapp = True
            if signals["social_profiles"]:
                merged_soc = dict(comp.social_profiles or {})
                merged_soc.update(signals["social_profiles"])
                comp.social_profiles = merged_soc
            comp.tech_stack = signals["tech_stack"]
            comp.has_active_ads = signals["has_active_ads"]
            clean_text = signals.get("clean_text") or ""
        except Exception:
            clean_text = ""

    cfg = get_settings()
    if cfg.openai_api_key or cfg.gemini_api_key:
        try:
            ai_cls = await classify_company_with_ai(
                company_name=comp.trade_name or comp.legal_name,
                country_code=comp.country_code,
                clean_text=clean_text or f"Industry: {comp.industry_en or 'Business'}. City: {comp.city or comp.country_code}.",
                tech_stack=comp.tech_stack,
            )
            comp.isic_code = ai_cls.isic_code
            comp.industry_en = ai_cls.industry_en
            comp.industry_es = ai_cls.industry_es
            comp.business_model = ai_cls.business_model
            comp.estimated_size = ai_cls.estimated_size
            comp.summary_en = ai_cls.summary_en
            comp.summary_es = ai_cls.summary_es
        except Exception:
            pass

    if not comp.summary_es or not comp.summary_en:
        ind_en = (comp.industry_en or "commercial business").replace("_", " ")
        ind_es = (comp.industry_es or ind_en).replace("_", " ")
        loc = f"{comp.city}, {comp.country_code}" if comp.city else comp.country_code
        ch_es, ch_en = [], []
        if is_corporate_web:
            ch_es.append("sitio web corporativo")
            ch_en.append("corporate website")
        if comp.has_whatsapp:
            ch_es.append("WhatsApp directo")
            ch_en.append("direct WhatsApp")
        if comp.primary_email:
            ch_es.append("correo")
            ch_en.append("email")
        if comp.primary_phone_e164:
            ch_es.append("teléfono")
            ch_en.append("phone")
        comp.summary_es = f"Negocio de {ind_es} en {loc}. Canales activos: {', '.join(ch_es) or 'registro público'}."
        comp.summary_en = f"{ind_en.capitalize()} business in {loc}. Active channels: {', '.join(ch_en) or 'public registry'}."

    comp.icp_score = compute_icp_score(
        website=comp.website,
        primary_email=comp.primary_email,
        primary_phone_e164=comp.primary_phone_e164,
        has_whatsapp=comp.has_whatsapp,
        has_active_ads=comp.has_active_ads,
        tech_stack=comp.tech_stack,
        social_profiles=comp.social_profiles,
        confidence_score=comp.confidence_score or 0.7,
        entity_type=comp.entity_type,
    )
    comp.enriched_at = datetime.now(timezone.utc)
    await db.commit()
    await db.refresh(comp)
    return {"status": "enriched", "company": _serialize_company(comp)}


@router.post("/{company_id}/refine-contact")
async def refine_contact(
    company_id: str,
    user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    """
    Second-pass contact refinement: probes company website (/contact, /contacto)
    and public web search (DuckDuckGo HTML) to find missing phone or MX-validated email.
    """
    import re
    import httpx
    from app.services.email_validator import validate_email_sync
    from app.services.scoring_engine import compute_icp_score
    from app.services.web_enricher import EMAIL_PATTERN, normalize_phone_e164

    res = await db.execute(select(GoldenCompany).where(GoldenCompany.id == company_id))
    comp = res.scalar_one_or_none()
    if not comp:
        raise HTTPException(status_code=404, detail="Company not found")

    found_email = comp.primary_email
    found_phone = comp.primary_phone_e164

    # 1. Probe website if available
    if comp.website and (not found_email or not found_phone):
        try:
            signals = await enrich_website(comp.website, comp.country_code)
            if not found_email and signals["emails"]:
                valid_em = next((e["email"] for e in signals["emails"] if e.get("mx_valid")), signals["emails"][0]["email"])
                found_email = valid_em
            if signals["whatsapp_links"]:
                comp.whatsapp_links = list(set((comp.whatsapp_links or []) + signals["whatsapp_links"]))
                comp.has_whatsapp = True
        except Exception:
            pass

    # 2. Public web search fallback via `ddgs` (Rust TLS impersonation, $0, avoids HTTP 403)
    if not found_email or not found_phone:
        import asyncio
        from ddgs import DDGS
        query = f'"{comp.trade_name or comp.legal_name}" {comp.city or comp.country_code} contacto telefono email'
        try:
            hits = await asyncio.to_thread(lambda: list(DDGS().text(query, max_results=8)))
            text_blob = " ".join(f"{h.get('title', '')} {h.get('body', '')}" for h in hits)
            if not found_email:
                for em in EMAIL_PATTERN.findall(text_blob):
                    em_low = em.lower()
                    if not em_low.endswith((".png", ".jpg", ".svg", ".css", ".js")):
                        if validate_email_sync(em_low, check_dns=True).mx_valid:
                            found_email = em_low
                            break
            if not found_phone:
                phone_candidates = re.findall(r"(?:\+?\d[\d\s\-().]{7,16}\d)", text_blob)
                for cand in phone_candidates[:15]:
                    norm = normalize_phone_e164(cand, comp.country_code)
                    if norm:
                        found_phone = norm
                        break
        except Exception:
            pass

    comp.primary_email = found_email
    comp.primary_phone_e164 = found_phone
    comp.icp_score = compute_icp_score(
        website=comp.website,
        primary_email=comp.primary_email,
        primary_phone_e164=comp.primary_phone_e164,
        has_whatsapp=comp.has_whatsapp,
        has_active_ads=comp.has_active_ads,
        tech_stack=comp.tech_stack,
        social_profiles=comp.social_profiles,
        confidence_score=comp.confidence_score or 0.7,
        entity_type=comp.entity_type,
    )
    await db.commit()
    await db.refresh(comp)
    return {
        "status": "refined",
        "found_email": bool(comp.primary_email),
        "found_phone": bool(comp.primary_phone_e164),
        "company": _serialize_company(comp),
    }


@router.post("/push-aikrofy")
async def push_to_aikrofy(
    payload: PushAikrofyRequest,
    user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    result = await push_companies_to_aikrofy(
        db=db,
        company_ids=payload.company_ids,
        aikrofy_api_url=payload.aikrofy_api_url or user.aikrofy_api_url,
        aikrofy_api_key=payload.aikrofy_api_key or user.aikrofy_api_key,
        funnel_stage=payload.funnel_stage,
    )
    return result


@router.get("/export/csv")
async def export_csv(
    country_code: str | None = Query(None),
    min_icp: int = Query(0),
    user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    # Normal users see their own unlocked leads; SuperAdmin sees the entire Global Master Matrix
    is_superadmin = user.role == "superadmin"
    if is_superadmin:
        stmt = select(GoldenCompany).where(GoldenCompany.icp_score >= min_icp)
    else:
        stmt = (
            select(GoldenCompany)
            .join(UserLead, UserLead.company_id == GoldenCompany.id)
            .where(UserLead.user_id == user.id, GoldenCompany.icp_score >= min_icp)
        )
    if country_code:
        stmt = stmt.where(GoldenCompany.country_code == country_code.upper())
    res = await db.execute(stmt.order_by(GoldenCompany.icp_score.desc()).limit(2000))
    companies = res.scalars().all()

    buf = io.StringIO()
    writer = csv.writer(buf)
    writer.writerow([
        "id", "country_code", "city", "legal_name", "trade_name", "entity_type",
        "isic_code", "industry_en", "industry_es", "icp_score", "website",
        "primary_email", "primary_phone_e164", "has_whatsapp", "has_active_ads",
    ])
    for c in companies:
        if await is_suppressed(db, c):
            continue
        writer.writerow([
            c.id, c.country_code, c.city, c.legal_name, c.trade_name, c.entity_type,
            c.isic_code, c.industry_en, c.industry_es, c.icp_score, c.website,
            c.primary_email, c.primary_phone_e164, c.has_whatsapp, c.has_active_ads,
        ])
    buf.seek(0)
    return StreamingResponse(
        iter([buf.getvalue()]),
        media_type="text/csv",
        headers={"Content-Disposition": "attachment; filename=voryx_leads.csv"},
    )


@router.post("/discover")
async def discover_live_overture(
    payload: DiscoverRequest,
    user: User = Depends(get_current_user),
):
    """
    On-demand live B2B lead discovery from Overture Maps S3 (258 countries) via DuckDB.
    Geocodes city+country via Nominatim (free) and upserts real businesses into Neon.
    """
    import asyncio
    import httpx
    from etl.overture_ingest import ingest_to_db, query_overture_bbox
    from app.config import get_settings

    city_val = (payload.city or "").strip() or None
    region_val = (payload.region or "").strip() or None
    country_val = (payload.country_code or "").strip().upper() or None
    keyword_val = (payload.keyword or "").strip() or None

    if not any((city_val, region_val, country_val, keyword_val)):
        raise HTTPException(status_code=400, detail="Provide at least one filter: industry, country, state/province, or city.")
    if city_val and not (country_val or region_val):
        raise HTTPException(status_code=400, detail="When searching by city, also specify a country or state/province for accuracy.")

    settings = get_settings()
    xmin = ymin = xmax = ymax = None

    # Geocode only when a geographic filter is provided (pure industry search runs globally!)
    if city_val or region_val or country_val:
        async with httpx.AsyncClient(timeout=10.0, headers={"User-Agent": "VoryxB2B/1.0"}) as client:
            geo_params: dict[str, str] = {"format": "json", "limit": "1"}
            if country_val:
                geo_params["countrycodes"] = country_val.lower()
            if city_val:
                geo_params["city"] = city_val
            if region_val:
                geo_params["state"] = region_val
            if not city_val and not region_val and country_val:
                geo_params["country"] = country_val

            geo = await client.get("https://nominatim.openstreetmap.org/search", params=geo_params)
            geo.raise_for_status()
            results = geo.json()
            if not results:
                raise HTTPException(status_code=404, detail=f"Could not geocode {city_val or region_val or country_val}")
            bb = results[0]["boundingbox"]  # [south, north, west, east]
            ymin, ymax, xmin, xmax = float(bb[0]), float(bb[1]), float(bb[2]), float(bb[3])

    rows = await asyncio.to_thread(
        query_overture_bbox,
        xmin, ymin, xmax, ymax,
        0.70 if not (city_val or region_val or country_val) else 0.55,
        min(payload.limit, 200),
        settings.duckdb_memory_limit,
        keyword_val,
        city_val,
        region_val,
        country_val if (not city_val and not region_val) else None,
    )
    stats = await ingest_to_db(rows, country_val or "US", city_val or region_val or country_val or "Global")

    # Auto-unlock matching Master Matrix leads into this user's private workspace (no duplication!)
    async with AsyncSessionLocal() as db:
        match_stmt = select(GoldenCompany.id)
        if country_val:
            match_stmt = match_stmt.where(GoldenCompany.country_code == country_val)
        if region_val:
            match_stmt = match_stmt.where(GoldenCompany.region.ilike(f"%{region_val}%"))
        if city_val:
            match_stmt = match_stmt.where(GoldenCompany.city.ilike(f"%{city_val}%"))
        if keyword_val:
            from etl.overture_ingest import _expand_keywords
            terms = _expand_keywords(keyword_val)
            match_stmt = match_stmt.where(
                or_(*[
                    or_(
                        GoldenCompany.legal_name.ilike(f"%{t}%"),
                        GoldenCompany.industry_en.ilike(f"%{t}%"),
                        GoldenCompany.industry_es.ilike(f"%{t}%"),
                    )
                    for t in terms
                ])
            )
        comp_ids = (await db.execute(match_stmt.limit(min(payload.limit, 200)))).scalars().all()
        existing_ids = set(
            (await db.execute(select(UserLead.company_id).where(UserLead.user_id == user.id, UserLead.company_id.in_(comp_ids) if comp_ids else False))).scalars().all()
        )
        unlocked = 0
        for cid in comp_ids:
            if cid not in existing_ids:
                db.add(UserLead(user_id=user.id, company_id=cid, status="new"))
                unlocked += 1
        await db.commit()

    return {
        "status": "ok",
        "city": city_val or region_val or country_val or "Global",
        "country_code": country_val or "GLOBAL",
        "unlocked_for_user": unlocked,
        **stats,
    }


@router.get("/admin/overview")
async def superadmin_overview(
    user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    """SuperAdmin-only Master Matrix & User Activity overview."""
    if user.role != "superadmin":
        raise HTTPException(status_code=403, detail="SuperAdmin access required")

    total_matrix = (await db.execute(select(func.count(GoldenCompany.id)))).scalar() or 0
    total_users = (await db.execute(select(func.count(User.id)))).scalar() or 0
    total_unlocks = (await db.execute(select(func.count(UserLead.id)))).scalar() or 0
    total_contribs = (await db.execute(select(func.count(CompanyContribution.id)))).scalar() or 0

    users_res = await db.execute(select(User).order_by(User.created_at.desc()))
    users_list = []
    for u in users_res.scalars().all():
        u_leads = (await db.execute(select(func.count(UserLead.id)).where(UserLead.user_id == u.id))).scalar() or 0
        u_contribs = (await db.execute(select(func.count(CompanyContribution.id)).where(CompanyContribution.user_id == u.id))).scalar() or 0
        users_list.append({
            "id": u.id,
            "email": u.email,
            "full_name": u.full_name,
            "role": u.role,
            "leads_unlocked": u_leads,
            "contributions": u_contribs,
            "created_at": u.created_at.isoformat() if u.created_at else None,
        })

    return {
        "total_matrix_companies": total_matrix,
        "total_users": total_users,
        "total_unlocked_links": total_unlocks,
        "total_contributions": total_contribs,
        "users": users_list,
    }


@router.post("/rescore-all")
async def rescore_all_leads(
    user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    """Zero-token instant re-score & WhatsApp/social URL signal detection across all leads."""
    from app.services.scoring_engine import compute_icp_score, detect_channel_signals_from_url

    res = await db.execute(select(GoldenCompany))
    companies = res.scalars().all()
    updated = 0
    for c in companies:
        sig = detect_channel_signals_from_url(c.website)
        if sig["has_whatsapp"] and not c.has_whatsapp:
            c.has_whatsapp = True
            c.whatsapp_links = list(set((c.whatsapp_links or []) + sig["whatsapp_links"]))
        if sig["social_profiles"]:
            merged_soc = dict(c.social_profiles or {})
            merged_soc.update(sig["social_profiles"])
            c.social_profiles = merged_soc
        c.icp_score = compute_icp_score(
            website=c.website,
            primary_email=c.primary_email,
            primary_phone_e164=c.primary_phone_e164,
            has_whatsapp=c.has_whatsapp,
            has_active_ads=c.has_active_ads,
            tech_stack=c.tech_stack,
            social_profiles=c.social_profiles,
            confidence_score=c.confidence_score or 0.7,
            entity_type=c.entity_type,
        )
        updated += 1
    await db.commit()
    return {"status": "ok", "rescored": updated}


class UpdateMyLeadRequest(BaseModel):
    status: str | None = None  # new | contacted | qualified | archived
    private_notes: str | None = None
    # Optional crowdsourced factual contributions to the Master Matrix
    primary_email: str | None = None
    primary_phone_e164: str | None = None
    website: str | None = None


@router.get("/my-leads")
async def list_my_leads(
    user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    """List the current user's private saved leads joined with the Master Matrix."""
    stmt = (
        select(UserLead, GoldenCompany)
        .join(GoldenCompany, UserLead.company_id == GoldenCompany.id)
        .where(UserLead.user_id == user.id)
        .order_by(UserLead.saved_at.desc())
    )
    res = await db.execute(stmt)
    items = []
    for ul, comp in res.all():
        if await is_suppressed(db, comp):
            continue
        data = _serialize_company(comp)
        data.update({
            "saved_by_me": True,
            "user_status": ul.status,
            "private_notes": ul.private_notes or "",
            "saved_at": ul.saved_at.isoformat() if ul.saved_at else None,
            "pushed_to_aikrofy_at": ul.pushed_to_aikrofy_at.isoformat() if ul.pushed_to_aikrofy_at else None,
        })
        items.append(data)
    return {"total": len(items), "items": items}


@router.post("/my-leads/{company_id}")
async def save_to_my_leads(
    company_id: str,
    user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    """Save/unlock a company from the Master Matrix into the user's private workspace (free in beta)."""
    comp = (await db.execute(select(GoldenCompany).where(GoldenCompany.id == company_id))).scalar_one_or_none()
    if not comp:
        raise HTTPException(status_code=404, detail="Company not found")

    existing = (
        await db.execute(
            select(UserLead).where(UserLead.user_id == user.id, UserLead.company_id == company_id)
        )
    ).scalar_one_or_none()
    if not existing:
        db.add(UserLead(user_id=user.id, company_id=company_id, status="new"))
        await db.commit()
    return {"status": "saved", "company_id": company_id}


@router.put("/my-leads/{company_id}")
async def update_my_lead(
    company_id: str,
    payload: UpdateMyLeadRequest,
    user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    """
    Update private status/notes in user_leads.
    If factual fields (email, phone, website) are provided, validate & promote them to the Master Matrix!
    """
    from app.services.email_validator import validate_email_sync
    from app.services.scoring_engine import compute_icp_score
    from app.services.web_enricher import clean_website_url, normalize_phone_e164

    ul = (
        await db.execute(
            select(UserLead).where(UserLead.user_id == user.id, UserLead.company_id == company_id)
        )
    ).scalar_one_or_none()
    if not ul:
        raise HTTPException(status_code=404, detail="Lead not in your workspace")

    if payload.status in ("new", "contacted", "qualified", "archived"):
        ul.status = payload.status
    if payload.private_notes is not None:
        ul.private_notes = payload.private_notes

    # Promote validated factual contributions to the Master Matrix
    comp = (await db.execute(select(GoldenCompany).where(GoldenCompany.id == company_id))).scalar_one_or_none()
    contributed = []
    if comp:
        if payload.primary_email is not None and payload.primary_email.strip():
            em = payload.primary_email.strip().lower()
            if validate_email_sync(em, check_dns=True).mx_valid:
                comp.primary_email = em
                db.add(CompanyContribution(user_id=user.id, company_id=company_id, field_name="primary_email", new_value=em))
                contributed.append("email")
        if payload.primary_phone_e164 is not None and payload.primary_phone_e164.strip():
            norm_phone = normalize_phone_e164(payload.primary_phone_e164, comp.country_code)
            if norm_phone:
                comp.primary_phone_e164 = norm_phone
                db.add(CompanyContribution(user_id=user.id, company_id=company_id, field_name="primary_phone_e164", new_value=norm_phone))
                contributed.append("phone")
        if payload.website is not None and payload.website.strip():
            clean_web = clean_website_url(payload.website.strip())
            if clean_web:
                comp.website = clean_web
                db.add(CompanyContribution(user_id=user.id, company_id=company_id, field_name="website", new_value=clean_web))
                contributed.append("website")
        if contributed:
            comp.icp_score = compute_icp_score(
                website=comp.website,
                primary_email=comp.primary_email,
                primary_phone_e164=comp.primary_phone_e164,
                has_whatsapp=comp.has_whatsapp,
                has_active_ads=comp.has_active_ads,
                tech_stack=comp.tech_stack,
                social_profiles=comp.social_profiles,
                confidence_score=comp.confidence_score or 0.7,
                entity_type=comp.entity_type,
            )

    await db.commit()
    return {"status": "updated", "contributed_to_matrix": contributed}


@router.delete("/my-leads/{company_id}")
async def remove_from_my_leads(
    company_id: str,
    user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    ul = (
        await db.execute(
            select(UserLead).where(UserLead.user_id == user.id, UserLead.company_id == company_id)
        )
    ).scalar_one_or_none()
    if ul:
        await db.delete(ul)
        await db.commit()
    return {"status": "removed"}


class UpdateIndustryRequest(BaseModel):
    tags: list[str]
    locale: str = "es"


@router.put("/{company_id}/industry")
async def update_company_industry(
    company_id: str,
    payload: UpdateIndustryRequest,
    user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    """Allow users to add/remove industry segmentation tags directly in the Master Matrix."""
    clean_tags = [t.strip()[:60] for t in payload.tags if t.strip()]
    joined = ", ".join(dict.fromkeys(clean_tags)) or None
    comp = (await db.execute(select(GoldenCompany).where(GoldenCompany.id == company_id))).scalar_one_or_none()
    if not comp:
        raise HTTPException(status_code=404, detail="Company not found")
    if payload.locale == "en":
        comp.industry_en = joined
        if not comp.industry_es:
            comp.industry_es = joined
    else:
        comp.industry_es = joined
        if not comp.industry_en:
            comp.industry_en = joined
    db.add(CompanyContribution(user_id=user.id, company_id=company_id, field_name="industry", new_value=joined or ""))
    await db.commit()
    return {"status": "updated", "industry_es": comp.industry_es, "industry_en": comp.industry_en}


@router.get("/providers")
async def list_waterfall_providers(user: User = Depends(get_current_user)):
    """List all registered Waterfall Enrichment Providers (Free Tier 0 & Paid BYOK)."""
    from app.providers.waterfall import get_registered_providers

    return {
        "providers": [
            {
                "name": p.name,
                "cost_tier": p.cost_tier,
                "enabled": p.enabled,
                "description": p.description,
            }
            for p in get_registered_providers()
        ]
    }


@router.post("/{company_id}/waterfall-enrich")
async def run_waterfall_endpoint(
    company_id: str,
    user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    """Run Global Cost-Ordered Waterfall (Web Deep + X-Ray LinkedIn Decision Makers + Paid BYOK if enabled)."""
    from app.providers.waterfall import run_waterfall_for_company

    comp = (await db.execute(select(GoldenCompany).where(GoldenCompany.id == company_id))).scalar_one_or_none()
    if not comp:
        raise HTTPException(status_code=404, detail="Company not found")

    result = await run_waterfall_for_company(db, comp)
    await db.refresh(comp)
    return {
        "status": "ok",
        "company": _serialize_company(comp),
        **result,
    }


@router.get("/{company_id}/contacts")
async def get_company_contacts(
    company_id: str,
    user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    """Return discovered decision makers & team contacts for a company."""
    res = await db.execute(select(CompanyContact).where(CompanyContact.company_id == company_id))
    return {
        "contacts": [
            {
                "id": ct.id,
                "full_name": ct.full_name,
                "role": ct.role,
                "email": ct.email,
                "phone_e164": ct.phone_e164,
                "linkedin_url": ct.linkedin_url,
                "source_url": ct.source_url,
            }
            for ct in res.scalars().all()
        ]
    }


@router.post("/opt-out")
async def register_opt_out(
    payload: OptOutRequest,
    db: AsyncSession = Depends(get_db),
):
    """Public LOPDP / GDPR opt-out endpoint."""
    hashed = hash_identifier(payload.identifier)
    exists = await db.execute(select(SuppressionOptOut).where(SuppressionOptOut.identifier_hash == hashed))
    if not exists.scalar_one_or_none():
        db.add(
            SuppressionOptOut(
                identifier_hash=hashed,
                identifier_type=payload.identifier_type,
                reason=payload.reason,
            )
        )
        await db.commit()
    return {"status": "suppressed", "identifier_type": payload.identifier_type}
