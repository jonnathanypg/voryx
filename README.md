# VORYX — Global B2B Lead Intelligence & MCP Engine

**Voryx** is an independent, ultra-lightweight (~300 MB RAM), global (258 countries), bilingual (ES/EN) B2B Lead Aggregator designed to plug directly into **Aikrofy** via **Model Context Protocol (MCP)** and REST API.

## Architecture
- **Frontend (`frontend/`):** Next.js 15 (`output: 'export'`) → **Cloudflare Pages Free** ($0/mo, commercial use allowed, unlimited bandwidth, 0 MB RAM on VPS).
- **Backend + MCP (`backend/`):** Single Python FastAPI process (~250–350 MB RAM on VPS, PM2 port `:5020`).
- **Database:** **Neon PostgreSQL 17 Free (1 GB)** (PostGIS + `pgvector` + `pg_trgm`) — local SQLite fallback for instant dev.
- **ETL (`backend/etl/`):** DuckDB streaming (`memory_limit='512MB'`) running locally or in **GitHub Actions** (0 MB on VPS).
- **AI Router:** OpenAI GPT (`gpt-4o-mini` / `gpt-5-nano`) & Google Gemini (`gemini-2.5-flash`) via API (`instructor` + Pydantic).

## Quick Start (Local)

### 1. Backend
```bash
cd backend
python3 -m venv venv && source venv/bin/activate
pip install -r requirements.txt
cp .env.example .env
python -m etl.seed_demo
uvicorn app.main:app --reload --port 8000
```

### 2. Frontend
```bash
cd frontend
npm install
npm run dev
# Open http://localhost:3000
```

### 3. Connect to Aikrofy (MCP)
Register Voryx in Aikrofy via `POST /api/companies/{company_id}/mcp`:
```json
{
  "name": "voryx_leads",
  "label": "Voryx Global B2B Leads",
  "url": "https://api.voryx.yourdomain.com/mcp",
  "headers": { "X-API-Key": "vrx_..." },
  "is_active": true
}
```
