from functools import lru_cache
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(
        env_file=".env",
        env_file_encoding="utf-8",
        extra="ignore",
    )

    app_name: str = "Voryx"
    app_env: str = "development"
    debug: bool = True

    # Default to async SQLite for zero-config local dev; use Neon postgresql+asyncpg in prod
    database_url: str = "sqlite+aiosqlite:///./voryx_local.db"

    jwt_secret_key: str = "voryx-dev-secret-change-in-prod"
    jwt_algorithm: str = "HS256"
    jwt_expire_minutes: int = 60 * 24 * 7  # 7 days
    cookie_domain: str = ""
    cors_origins: str = "http://localhost:3000,http://127.0.0.1:3000"

    # LLM API Router (OpenAI GPT + Google Gemini)
    default_llm_provider: str = "openai"  # "openai" | "gemini"
    openai_api_key: str = ""
    openai_model: str = "gpt-4o-mini"
    openai_embedding_model: str = "text-embedding-3-small"
    gemini_api_key: str = ""
    gemini_model: str = "gemini-2.5-flash"

    # Aikrofy Integration
    aikrofy_api_url: str = "https://api.aikrofy.com"
    aikrofy_public_api_key: str = ""

    # DuckDB Memory Cap
    duckdb_memory_limit: str = "512MB"

    # Optional Paid / Freemium BYOK Waterfall Providers (auto-enabled only if key is set)
    serper_api_key: str = ""  # serper.dev: 2,500 free Google SERP searches on signup
    hunter_api_key: str = ""

    # Hostinger SMTP (Automated transactional emails from voryx@weblifetech.com)
    smtp_host: str = "smtp.hostinger.com"
    smtp_port: int = 465
    smtp_user: str = "voryx@weblifetech.com"
    smtp_password: str = ""
    smtp_from_email: str = "voryx@weblifetech.com"
    smtp_from_name: str = "Voryx"
    frontend_url: str = "http://localhost:3000"

    @property
    def cors_origins_list(self) -> list[str]:
        return [o.strip() for o in self.cors_origins.split(",") if o.strip()]

    @property
    def is_postgres(self) -> bool:
        return self.database_url.startswith("postgresql")


@lru_cache
def get_settings() -> Settings:
    return Settings()
