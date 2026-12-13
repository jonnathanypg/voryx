"""
Voryx MCP Server — Plug & Play with Aikrofy (POST /api/companies/{id}/mcp).
Exposes read-only B2B lead intelligence & Aikrofy CRM push tools to Krof / CSO / CMO.
"""
from fastapi import APIRouter, Depends
from pydantic import BaseModel
from sqlalchemy import or_, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.db.database import get_db
from app.db.models import GoldenCompany, User
from app.services.aikrofy_push import is_suppressed, push_companies_to_aikrofy
from app.services.auth import get_current_user

router = APIRouter(prefix="/mcp", tags=["MCP"])

MCP_TOOLS_CATALOG = [
    {
        "name": "search_b2b_leads",
        "description": "Search global B2B leads by natural query, country, city, minimum ICP score, and WhatsApp availability.",
        "inputSchema": {
            "type": "object",
            "properties": {
                "query": {"type": "string"},
                "country_code": {"type": "string", "description": "ISO-2 country code (e.g. EC, US, MX, ES)"},
                "city": {"type": "string"},
                "min_icp": {"type": "integer", "default": 70},
                "has_whatsapp": {"type": "boolean"},
                "limit": {"type": "integer", "default": 20},
            },
        },
    },
    {
        "name": "get_company_intelligence",
        "description": "Get full firmographic intelligence, tech stack, ad signals, and verified contacts for a company by domain or ID.",
        "inputSchema": {
            "type": "object",
            "properties": {
                "domain_or_id": {"type": "string"},
            },
            "required": ["domain_or_id"],
        },
    },
    {
        "name": "push_leads_to_aikrofy_crm",
        "description": "Push selected qualified B2B leads from Voryx directly into Aikrofy CRM (respects LOPDP/GDPR opt-out).",
        "inputSchema": {
            "type": "object",
            "properties": {
                "company_ids": {"type": "array", "items": {"type": "string"}},
                "funnel_stage": {"type": "string", "default": "prospect"},
            },
            "required": ["company_ids"],
        },
    },
]


class MCPCallRequest(BaseModel):
    jsonrpc: str = "2.0"
    id: str | int | None = 1
    method: str
    params: dict = {}


@router.get("/tools")
async def list_mcp_tools(user: User = Depends(get_current_user)):
    return {"tools": MCP_TOOLS_CATALOG}


@router.post("")
async def mcp_jsonrpc_endpoint(
    payload: MCPCallRequest,
    user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    """JSON-RPC 2.0 MCP endpoint compatible with Aikrofy MCPService & Claude/Cursor."""
    if payload.method == "tools/list":
        return {"jsonrpc": "2.0", "id": payload.id, "result": {"tools": MCP_TOOLS_CATALOG}}

    if payload.method == "tools/call":
        tool_name = payload.params.get("name")
        args = payload.params.get("arguments", {})

        if tool_name == "search_b2b_leads":
            stmt = select(GoldenCompany).where(GoldenCompany.icp_score >= int(args.get("min_icp", 0)))
            if args.get("country_code"):
                stmt = stmt.where(GoldenCompany.country_code == str(args["country_code"]).upper())
            if args.get("city"):
                stmt = stmt.where(GoldenCompany.city.ilike(f"%{args['city']}%"))
            if args.get("has_whatsapp") is not None:
                stmt = stmt.where(GoldenCompany.has_whatsapp == bool(args["has_whatsapp"]))
            if args.get("query"):
                q = f"%{args['query']}%"
                stmt = stmt.where(
                    or_(
                        GoldenCompany.legal_name.ilike(q),
                        GoldenCompany.industry_en.ilike(q),
                        GoldenCompany.industry_es.ilike(q),
                        GoldenCompany.summary_en.ilike(q),
                        GoldenCompany.summary_es.ilike(q),
                    )
                )
            res = await db.execute(stmt.order_by(GoldenCompany.icp_score.desc()).limit(int(args.get("limit", 20))))
            items = []
            for c in res.scalars().all():
                if not await is_suppressed(db, c):
                    items.append({
                        "id": c.id,
                        "name": c.trade_name or c.legal_name,
                        "country": c.country_code,
                        "city": c.city,
                        "industry": c.industry_en or c.industry_es,
                        "icp_score": c.icp_score,
                        "website": c.website,
                        "email": c.primary_email,
                        "phone": c.primary_phone_e164,
                        "has_whatsapp": c.has_whatsapp,
                        "tech_stack": c.tech_stack,
                    })
            return {"jsonrpc": "2.0", "id": payload.id, "result": {"content": [{"type": "text", "text": str(items)}], "data": items}}

        if tool_name == "get_company_intelligence":
            key = str(args.get("domain_or_id", "")).strip().lower()
            res = await db.execute(
                select(GoldenCompany).where(or_(GoldenCompany.id == key, GoldenCompany.domain_root == key)).limit(1)
            )
            c = res.scalar_one_or_none()
            if not c or await is_suppressed(db, c):
                return {"jsonrpc": "2.0", "id": payload.id, "result": {"content": [{"type": "text", "text": "Not found"}]}}
            data = {
                "id": c.id, "legal_name": c.legal_name, "country": c.country_code, "city": c.city,
                "icp_score": c.icp_score, "website": c.website, "email": c.primary_email,
                "phone": c.primary_phone_e164, "whatsapp_links": c.whatsapp_links,
                "social_profiles": c.social_profiles, "tech_stack": c.tech_stack,
                "has_active_ads": c.has_active_ads, "summary_en": c.summary_en, "summary_es": c.summary_es,
            }
            return {"jsonrpc": "2.0", "id": payload.id, "result": {"content": [{"type": "text", "text": str(data)}], "data": data}}

        if tool_name == "push_leads_to_aikrofy_crm":
            push_res = await push_companies_to_aikrofy(
                db=db,
                company_ids=args.get("company_ids", []),
                aikrofy_api_url=user.aikrofy_api_url,
                aikrofy_api_key=user.aikrofy_api_key,
                funnel_stage=args.get("funnel_stage", "prospect"),
            )
            return {"jsonrpc": "2.0", "id": payload.id, "result": {"content": [{"type": "text", "text": str(push_res)}], "data": push_res}}

    return {"jsonrpc": "2.0", "id": payload.id, "error": {"code": -32601, "message": "Method not found"}}
