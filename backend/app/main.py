from contextlib import asynccontextmanager
from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware

from app.api.auth_routes import router as auth_router
from app.api.leads_routes import router as leads_router
from app.config import get_settings
from app.db.database import init_db
from app.mcp_server.server import router as mcp_router

settings = get_settings()


@asynccontextmanager
async def lifespan(app: FastAPI):
    await init_db()
    yield


app = FastAPI(
    title="Voryx B2B Lead Intelligence API",
    version="1.0.0",
    description="Ultra-lightweight Global B2B Lead Aggregator & MCP Server (Plug & Play with Aikrofy)",
    lifespan=lifespan,
)

app.add_middleware(
    CORSMiddleware,
    allow_origins=settings.cors_origins_list,
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

app.include_router(auth_router)
app.include_router(leads_router)
app.include_router(mcp_router)


@app.get("/health")
async def health():
    return {"status": "ok", "service": "voryx", "version": "1.0.0"}
